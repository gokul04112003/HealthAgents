"""Grounded hospital knowledge retrieval (RAG) over approved Markdown documents."""

from collections import Counter
import math
from pathlib import Path
import re
from typing import Any

from sqlalchemy.orm import Session

from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.tools.common import error_response, success_response
from backend.app.tools.doctor_tools import search_departments

_WORD_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "me", "my", "of", "on",
    "or", "our", "the", "to", "what", "when", "where", "which", "who", "with",
}

_SYNONYMS = {
    "appointments": "appointment",
    "cancel": "cancellation",
    "cancelling": "cancellation",
    "canceling": "cancellation",
    "reschedule": "rescheduling",
    "rescheduled": "rescheduling",
    "book": "booking",
    "visit": "visiting",
    "timings": "hours",
    "timing": "hours",
    "time": "hours",
    "doc": "documents",
    "document": "documents",
    "id": "documents",
    "proof": "documents",
    "papers": "documents",
    "service": "services",
    "facility": "facilities",
    "dept": "departments",
    "department": "departments",
    "fee": "fees",
    "charge": "fees",
    "cost": "fees",
    "pay": "payment",
    "rule": "policy",
    "rules": "policy",
    "policies": "policy",
}


def _tokenize(text_val: str) -> list[str]:
    tokens = []
    for raw in _WORD_RE.findall(text_val.lower()):
        if raw in _STOPWORDS:
            continue
        tokens.append(_SYNONYMS.get(raw, raw))
    return tokens


def _resolve_knowledge_dir(knowledge_dir: Path | None = None) -> Path:
    if knowledge_dir is not None:
        return knowledge_dir
    raw = Path(get_settings().hospital_knowledge_dir)
    return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()


def load_knowledge_chunks(knowledge_dir: Path | None = None) -> list[dict[str, str]]:
    """Load and split approved Markdown documents in knowledge/ by heading sections."""
    target_dir = _resolve_knowledge_dir(knowledge_dir)
    if not target_dir.is_dir():
        return []

    chunks: list[dict[str, str]] = []
    for file_path in sorted(target_dir.glob("*.md")):
        content = file_path.read_text(encoding="utf-8")
        current_section = "Overview"
        buffer: list[str] = []

        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                if buffer:
                    body = "\n".join(buffer).strip()
                    if body:
                        chunks.append(
                            {
                                "source": file_path.name,
                                "section": current_section,
                                "content": body,
                            }
                        )
                    buffer = []
                current_section = stripped.lstrip("#").strip()
            else:
                buffer.append(line)

        if buffer:
            body = "\n".join(buffer).strip()
            if body:
                chunks.append(
                    {
                        "source": file_path.name,
                        "section": current_section,
                        "content": body,
                    }
                )
    return chunks


def _rank_chunks(query: str, chunks: list[dict[str, str]], top_k: int = 3) -> list[dict[str, Any]]:
    query_tokens = _tokenize(query)
    if not query_tokens or not chunks:
        return []

    doc_tokens_list = [_tokenize(f"{c['section']} {c['content']}") for c in chunks]
    num_docs = len(doc_tokens_list)
    df: Counter[str] = Counter()
    for tokens in doc_tokens_list:
        df.update(set(tokens))

    scored: list[tuple[float, dict[str, Any]]] = []
    q_counts = Counter(query_tokens)
    for chunk, d_tokens in zip(chunks, doc_tokens_list):
        if not d_tokens:
            continue
        d_counts = Counter(d_tokens)
        section_tokens = set(_tokenize(chunk["section"]))
        score = 0.0
        for tok, q_tf in q_counts.items():
            tf = d_counts.get(tok, 0)
            if tf == 0:
                continue
            idf = math.log((num_docs + 1) / (df[tok] + 1)) + 1.0
            section_boost = 2.8 if tok in section_tokens else 1.0
            score += q_tf * (1.0 + math.log(tf)) * idf * section_boost
        if score > 0:
            scored.append(
                (
                    round(score, 4),
                    {
                        "source": chunk["source"],
                        "section": chunk["section"],
                        "content": chunk["content"],
                        "score": round(score, 4),
                    },
                )
            )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:top_k]]


def hospital_faq_search(
    query: str,
    *,
    top_k: int = 3,
    knowledge_dir: Path | None = None,
) -> dict[str, Any]:
    """Search approved hospital FAQ and policy sections."""
    if not query or not query.strip():
        return error_response("hospital_faq_search", "MISSING_PARAMETER", "query is required.")

    chunks = [
        c for c in load_knowledge_chunks(knowledge_dir)
        if "faq" in c["source"].lower() or "polic" in c["source"].lower()
    ]
    if not chunks:
        chunks = load_knowledge_chunks(knowledge_dir)

    matches = _rank_chunks(query, chunks, top_k=top_k)
    return success_response(
        "hospital_faq_search",
        matches,
        count=len(matches),
        message=f"Found {len(matches)} relevant FAQ section(s).",
    )


def hospital_document_search(
    query: str,
    *,
    top_k: int = 4,
    knowledge_dir: Path | None = None,
) -> dict[str, Any]:
    """Search all approved hospital policy, overview, and service documents."""
    if not query or not query.strip():
        return error_response("hospital_document_search", "MISSING_PARAMETER", "query is required.")

    chunks = load_knowledge_chunks(knowledge_dir)
    matches = _rank_chunks(query, chunks, top_k=top_k)
    return success_response(
        "hospital_document_search",
        matches,
        count=len(matches),
        message=f"Found {len(matches)} relevant document section(s).",
    )


def answer_hospital_query(
    session: Session,
    *,
    query: str,
    knowledge_dir: Path | None = None,
) -> dict[str, Any]:
    """Answer general hospital queries combining live DB departments with approved docs."""
    if not query or not query.strip():
        return error_response("answer_hospital_query", "MISSING_PARAMETER", "query is required.")

    q_lower = query.lower()
    dept_data: list[dict[str, Any]] = []
    if any(kw in q_lower for kw in ("department", "departments", "service", "services", "specialt", "clinic")):
        dept_res = search_departments(session)
        if dept_res["ok"]:
            dept_data = dept_res["data"]

    doc_res = hospital_document_search(query, top_k=3, knowledge_dir=knowledge_dir)
    matches = doc_res["data"] if doc_res["ok"] else []

    return success_response(
        "answer_hospital_query",
        {
            "query": query.strip(),
            "departments": dept_data,
            "knowledge_matches": matches,
        },
        count=len(matches) + len(dept_data),
        message="Retrieved grounded hospital information.",
    )

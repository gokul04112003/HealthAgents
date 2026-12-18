"""LangGraph StateGraph assembly for the multi-agent Hospital Management system."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from backend.app.agents.llm import ResilientHospitalLLM
from backend.app.agents.nodes import GraphDependencies, make_nodes
from backend.app.agents.state import HospitalAgentState
from backend.app.database.connection import get_session_factory
from backend.app.tools.common import hospital_now


def _route_from_supervisor(state: HospitalAgentState) -> str:
    return state.get("route", "clarify")


def build_hospital_graph(
    *,
    session_factory: Callable[[], Session] | None = None,
    llm: ResilientHospitalLLM | None = None,
    now_provider: Callable[[], datetime] | None = None,
    with_checkpointer: bool = True,
) -> Any:
    """Compile the LangGraph multi-agent workflow with conditional routing and memory."""
    deps = GraphDependencies(
        session_factory=session_factory or get_session_factory(),
        llm=llm or ResilientHospitalLLM(),
        now_provider=now_provider or hospital_now,
    )
    nodes = make_nodes(deps)

    builder = StateGraph(HospitalAgentState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "doctor": "doctor",
            "availability": "availability",
            "patient": "patient",
            "appointment": "appointment",
            "hospital_info": "hospital_info",
            "analytics": "analytics",
            "clarify": "clarify",
        },
    )

    for specialist in (
        "doctor",
        "availability",
        "patient",
        "appointment",
        "hospital_info",
        "analytics",
        "clarify",
    ):
        builder.add_edge(specialist, END)

    checkpointer = MemorySaver() if with_checkpointer else None
    return builder.compile(checkpointer=checkpointer)

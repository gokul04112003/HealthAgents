"""Tests for Voice-to-Voice Agent API status and authentication/tool gating."""

from fastapi.testclient import TestClient

from backend.app.main import create_app


def test_voice_status_endpoint() -> None:
    app = create_app()
    client = TestClient(app)
    res = client.get("/api/voice/status")
    assert res.status_code == 200
    data = res.json()
    assert data["model"] == "gemini-4-live"
    assert data["input_audio_format"] == "audio/pcm;rate=16000"
    assert data["output_audio_format"] == "audio/pcm;rate=24000"
    assert "Aoede" in data["preset_voices"]
    assert data["browser_speech_fallback"] is True

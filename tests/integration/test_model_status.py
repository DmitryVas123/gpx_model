"""Local model health (Phase 13.6): clearer Ollama errors and a status check.
urlopen is patched; nothing leaves the test."""

import io
import json
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.cli import EXIT_OK, EXIT_UNAVAILABLE, main
from alpha.explain import RewriteError
from alpha.llm import OllamaRewriter, ollama_status


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def server(installed: list[str], running: list[dict[str, Any]]) -> Any:
    def urlopen(request: Any, timeout: float) -> FakeResponse:
        path = request.full_url.split("11434")[1]
        assert request.full_url.startswith("http://127.0.0.1:11434/")
        body = {
            "/api/version": {"version": "0.40.21"},
            "/api/tags": {"models": [{"name": n} for n in installed]},
            "/api/ps": {"models": running},
        }[path]
        return FakeResponse(json.dumps(body).encode())

    return urlopen


def test_status_reads_version_models_and_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("urllib.request.urlopen", server(["llama3.1:8b"], []))
    s = ollama_status("llama3.1:8b")
    assert (s.reachable, s.version, s.model_installed, s.model_loaded) == (
        True,
        "0.40.21",
        True,
        False,
    )
    assert s.on_gpu is None and s.problem is None

    running = [{"name": "llama3.1:8b", "size_vram": 5_000_000}]
    monkeypatch.setattr("urllib.request.urlopen", server(["llama3.1:8b"], running))
    assert ollama_status("llama3.1:8b").on_gpu is True
    cpu = [{"name": "llama3.1:8b", "size_vram": 0}]
    monkeypatch.setattr("urllib.request.urlopen", server(["llama3.1:8b"], cpu))
    assert ollama_status("llama3.1:8b").on_gpu is False

    monkeypatch.setattr("urllib.request.urlopen", server(["other:1b"], []))
    s = ollama_status("llama3.1:8b")
    assert not s.model_installed and "ollama pull llama3.1:8b" in (s.problem or "")

    def refused(request: Any, timeout: float) -> FakeResponse:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", refused)
    s = ollama_status()
    assert not s.reachable and "start Ollama" in (s.problem or "")
    with pytest.raises(ValueError, match="local"):
        ollama_status(base_url="http://example.com:11434")


def http_error(text: str) -> Any:
    def urlopen(request: Any, timeout: float) -> FakeResponse:
        raise urllib.error.HTTPError(
            request.full_url, 500, "error", Message(), io.BytesIO(text.encode())
        )

    return urlopen


def test_gpu_failure_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    # The GPU fails and the CPU fails too: say what to do.
    monkeypatch.setattr(
        "urllib.request.urlopen", http_error('{"error":"ggml_cuda_init failed"}')
    )
    with pytest.raises(RewriteError, match="even on the CPU; restart Ollama"):
        OllamaRewriter()("sys", "user")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        http_error('{"error":"llama runner process has terminated: exit status 2"}'),
    )
    with pytest.raises(RewriteError, match="model process stopped; restart Ollama"):
        OllamaRewriter()("sys", "user")


def test_cli_and_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    running = [{"name": "llama3.1:8b", "size_vram": 0}]
    monkeypatch.setattr("urllib.request.urlopen", server(["llama3.1:8b"], running))
    out = io.StringIO()
    assert main(["--data-dir", str(tmp_path), "model-status"], out=out) == EXIT_OK
    assert "loaded on the CPU only" in out.getvalue()
    assert "restart Ollama" in out.getvalue()
    out = io.StringIO()
    code = main(["--data-dir", str(tmp_path), "model-status", "--model", "x"], out=out)
    assert code == EXIT_UNAVAILABLE and "ollama pull x" in out.getvalue()

    with TestClient(create_app(tmp_path)) as client:
        body = client.get("/llm/status").json()
        assert body["reachable"] and body["on_gpu"] is False

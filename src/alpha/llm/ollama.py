"""Local language model through Ollama (Phase 8, ADR-020).

Talks only to an Ollama server on this computer (a loopback address), so
reports never leave the machine and nothing is paid for. Asks for JSON in
the shape ``alpha.explain`` validates. Low temperature and a fixed seed
keep answers repeatable.
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from alpha.explain import RewriteError

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "llama3.1:8b"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
TIMEOUT_S = 180.0
# How long Ollama keeps the model loaded after a request. Loading takes
# several seconds; keeping it avoids that delay for the next explanation
# and frees the GPU memory again afterwards.
KEEP_ALIVE = "15m"
MAX_ANSWER_BYTES = 256 * 1024

# Structured output: Ollama constrains the answer to this JSON schema.
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "statements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "facts": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "facts"],
            },
        }
    },
    "required": ["statements"],
}


class _GpuError(Exception):
    """Ollama's GPU backend failed (driver or CUDA problem)."""


# Signs of a failing GPU backend in Ollama's error text. On this owner's
# machine a CUDA error appears after long uptime; restarting Ollama (or the
# computer) clears it (Phase 13.6).
_GPU_SIGNS = ("cuda", "cublas", "gpu", "vram", "ggml_cuda")
RESTART_HINT = (
    "restart Ollama (quit it from the tray and start it again); if that does "
    "not help, restart the computer"
)


def _gpu_failure(detail: str) -> bool:
    lower = detail.lower()
    return any(sign in lower for sign in _GPU_SIGNS)


class OllamaRewriter:
    """``(system, user) -> JSON text`` for ``alpha.explain.explain``."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_URL,
        timeout_s: float = TIMEOUT_S,
        cpu_only: bool = False,
        keep_alive: str = KEEP_ALIVE,
    ) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "http" or parts.hostname not in LOOPBACK:
            raise ValueError(
                "only a local Ollama server is allowed (http://127.0.0.1:...); "
                "reports must not leave this computer"
            )
        self.model = model
        self.url = base_url.rstrip("/") + "/api/chat"
        self.timeout_s = timeout_s
        self.cpu_only = cpu_only
        self.keep_alive = keep_alive
        self.notes: list[str] = []  # e.g. that the GPU failed and the CPU was used

    def __call__(self, system: str, user: str) -> str:
        try:
            return self._chat(system, user, cpu=self.cpu_only)
        except _GpuError as exc:
            # A GPU/driver problem in Ollama, not in the request: the same
            # model runs on the CPU, only slower. Only this request falls
            # back; the next one tries the GPU again, so a passing hiccup
            # does not slow down every later explanation.
            self.notes.append(
                f"Ollama's GPU backend failed ({exc}); this request ran on the CPU "
                f"(slower). To use the GPU again, {RESTART_HINT}."
            )
            return self._chat(system, user, cpu=True)  # fails with RESTART_HINT

    def _chat(self, system: str, user: str, *, cpu: bool) -> str:
        options: dict[str, float | int] = {"temperature": 0.2, "seed": 7}
        if cpu:
            options["num_gpu"] = 0
        body = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "stream": False,
                "keep_alive": self.keep_alive,
                "format": ANSWER_SCHEMA,
                "options": options,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self.url, data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                raw = response.read(MAX_ANSWER_BYTES + 1)
        except urllib.error.HTTPError as exc:
            detail = exc.read(300).decode("utf-8", "replace")
            if exc.code == 404:
                raise RewriteError(
                    f"model '{self.model}' is not installed (ollama pull {self.model})"
                ) from None
            if _gpu_failure(detail):
                if not cpu:
                    raise _GpuError("CUDA error") from None
                raise RewriteError(
                    f"Ollama failed even on the CPU; {RESTART_HINT}"
                ) from None
            if "runner process has terminated" in detail:
                raise RewriteError(
                    f"Ollama's model process stopped; {RESTART_HINT}"
                ) from None
            raise RewriteError(f"Ollama returned HTTP {exc.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RewriteError(
                f"no local Ollama server at {self.url} ({reason}); start Ollama"
            ) from None
        if len(raw) > MAX_ANSWER_BYTES:
            raise RewriteError("the model's answer is unexpectedly long")
        try:
            content = json.loads(raw)["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise RewriteError(f"unexpected answer from Ollama: {exc}") from None
        if not isinstance(content, str) or not content.strip():
            raise RewriteError("the model answered nothing")
        return content


# --- status (Phase 13.6): asked only on request, like the explanations ----------


@dataclass(frozen=True)
class OllamaStatus:
    reachable: bool
    version: str | None
    model: str
    model_installed: bool
    model_loaded: bool  # in memory now (it unloads after KEEP_ALIVE)
    on_gpu: bool | None  # loaded with part of it in GPU memory; None: not loaded
    problem: str | None  # what to do, when something is not ready


def _get(base_url: str, path: str, timeout_s: float) -> Any:
    request = urllib.request.Request(base_url.rstrip("/") + path)
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return json.loads(response.read(MAX_ANSWER_BYTES))


def ollama_status(
    model: str = DEFAULT_MODEL, base_url: str = DEFAULT_URL, timeout_s: float = 5.0
) -> OllamaStatus:
    """Is the local server running, is the model installed and loaded, and is
    it on the GPU? Reads Ollama's version, model list, and running models;
    sends nothing about tracks."""
    parts = urlsplit(base_url)
    if parts.scheme != "http" or parts.hostname not in LOOPBACK:
        raise ValueError("only a local Ollama server is allowed")
    try:
        version = _get(base_url, "/api/version", timeout_s).get("version")
        tags = _get(base_url, "/api/tags", timeout_s).get("models", [])
        running = _get(base_url, "/api/ps", timeout_s).get("models", [])
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        return OllamaStatus(
            False,
            None,
            model,
            False,
            False,
            None,
            f"no local Ollama server at {base_url} ({reason}); start Ollama",
        )

    def named(entry: Any) -> bool:
        return isinstance(entry, dict) and entry.get("name") in (
            model,
            f"{model}:latest",
        )

    installed = any(named(m) for m in tags)
    loaded = next((m for m in running if named(m)), None)
    on_gpu = None if loaded is None else bool(loaded.get("size_vram", 0))
    problem = None
    if not installed:
        problem = f"model '{model}' is not installed (ollama pull {model})"
    return OllamaStatus(
        True,
        str(version) if version else None,
        model,
        installed,
        loaded is not None,
        on_gpu,
        problem,
    )

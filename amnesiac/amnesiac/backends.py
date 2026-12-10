"""Model backends. Each call is a fresh, self-contained request.

OllamaBackend talks only to your own machine unless you explicitly allow otherwise.
It sends NO conversation history: just the one prompt it was handed.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


class BackendError(RuntimeError):
    """The model call failed. Message never contains prompt or answer text."""


class Backend:
    name = "backend"
    host = "unknown"

    def generate(self, prompt: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    @property
    def is_local(self) -> bool:
        return self.host in ("in-process", "localhost", "127.0.0.1", "::1")


class CallableBackend(Backend):
    """Wrap any function(prompt) -> str. Used for tests and for custom model clients."""

    def __init__(self, fn, name: str = "callable", host: str = "in-process"):
        self._fn, self.name, self.host = fn, name, host

    def generate(self, prompt: str) -> str:
        return self._fn(prompt)


class OllamaBackend(Backend):
    """Local model via Ollama's /api/generate. Stateless: no `context` is ever sent."""

    def __init__(self, model: str, base_url: str = "http://127.0.0.1:11434",
                 allow_remote: bool = False, timeout: float = 120.0):
        parsed = urllib.parse.urlparse(base_url)
        hostname = (parsed.hostname or "").lower()
        if hostname not in _LOCAL_HOSTS and not allow_remote:
            raise ValueError(
                "Refusing to send records to a non-local host. "
                "Pass allow_remote=True only if you accept that the host sees every record.")
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout
        self.name = f"ollama:{model}"
        self.host = hostname

    def generate(self, prompt: str) -> str:
        body = json.dumps({
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }).encode()
        req = urllib.request.Request(self.base_url + "/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())["response"]
        except Exception as e:  # network, HTTP, or JSON problems
            raise BackendError(f"model call failed ({type(e).__name__})") from None

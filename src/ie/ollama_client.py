"""Minimal HTTP client for local Ollama chat API."""

from __future__ import annotations

from typing import Protocol

import requests


class LLMClient(Protocol):
    """Protocol for chat-based JSON extraction clients."""

    def ensure_available(self) -> None: ...

    def chat_json(self, system_prompt: str, user_prompt: str) -> str: ...


class OllamaClient:
    """Talks directly to a local Ollama server via REST API (`/api/chat`)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: int = 180,
        num_ctx: int = 4096,
        num_predict: int = 1536,
        keep_alive: str = "10m",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.keep_alive = keep_alive

    def ensure_available(self) -> None:
        """Fail fast with an actionable message if Ollama is unreachable or model is missing."""
        tags_url = f"{self.base_url}/api/tags"
        try:
            resp = requests.get(tags_url, timeout=min(10, self.timeout))
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Cannot reach Ollama server at {self.base_url}: {exc}. "
                "Start Ollama (`ollama serve`) and verify OLLAMA_BASE_URL in .env."
            ) from exc

        try:
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
        except ValueError as exc:
            raise RuntimeError(
                f"Unexpected non-JSON response from Ollama at {tags_url}."
            ) from exc

        target = self.model
        matched = any(
            name == target or (":" not in target and name.startswith(f"{target}:"))
            for name in models
        )
        if not matched:
            available = ", ".join(models) if models else "<none>"
            raise RuntimeError(
                f"Ollama model '{target}' not found at {self.base_url}. "
                f"Available models: {available}. "
                f"Run `ollama pull {target}` or update OLLAMA_MODEL in .env."
            )

    def chat_json(self, system_prompt: str, user_prompt: str) -> str:
        """Send a deterministic JSON-mode chat request to Ollama."""
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": 0,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            resp = requests.post(url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Ollama request failed for model '{self.model}' at {self.base_url}: {exc}"
            ) from exc

        body = resp.json()
        message = body.get("message") or {}
        content = message.get("content", "")
        if not isinstance(content, str):
            return ""
        return content

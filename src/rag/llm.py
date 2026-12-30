from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol

import ollama


class LLM(Protocol):
    model: str

    def chat(self, messages: list[dict], think: bool | None = None) -> str: ...
    def stream(self, messages: list[dict]) -> Iterator[str]: ...


class OllamaLLM:
    def __init__(self, host: str, model: str, temperature: float = 0.1, num_ctx: int = 8192):
        self.client = ollama.Client(host=host)
        self.model = model
        self.options = {"temperature": temperature, "num_ctx": num_ctx}

    def chat(self, messages, think=None):
        resp = self.client.chat(
            model=self.model, messages=messages, options=self.options, think=think
        )
        return resp["message"]["content"]

    def stream(self, messages):
        for part in self.client.chat(
            model=self.model, messages=messages, options=self.options, stream=True
        ):
            yield part["message"]["content"]


def check_ollama(host: str, models: list[str]) -> list[str]:
    """Return a list of problems (empty if healthy)."""
    try:
        listed = ollama.Client(host=host).list()
    except Exception as e:  # noqa: BLE001
        return [f"Ollama unreachable at {host}: {e}"]
    names = {m.model for m in listed.models}
    problems = []
    for m in models:
        if not any(n == m or n.split(":")[0] == m.split(":")[0] and ":" not in m for n in names):
            problems.append(f"Model '{m}' not pulled. Run: ollama pull {m}")
    return problems

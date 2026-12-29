from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from .llm import LLM
from .store import Hit

NO_ANSWER = "I don't know based on the provided documents."

SYSTEM_PROMPT = (
    "You answer questions using ONLY the numbered context blocks provided. "
    "Cite the blocks you use like [1], [2], using only block numbers that appear in the context. "
    "Answer completely: include every relevant number, percentage and dollar figure from the "
    "context, and for 'why' or 'how' questions give the reasoning together with its supporting "
    "numbers. Do not add anything the context does not say. "
    f"If the context does not contain the answer, reply exactly: {NO_ANSWER}"
)


@dataclass
class Answer:
    text: str
    sources: list[dict] = field(default_factory=list)


def build_sources(hits: list[Hit]) -> list[dict]:
    return [
        {"n": i, "source": h.metadata.get("source"), "page": h.metadata.get("page"),
         "score": round(h.score, 4), "snippet": h.text[:200]}
        for i, h in enumerate(hits, start=1)
    ]


def build_messages(question: str, hits: list[Hit]) -> list[dict]:
    blocks = []
    for i, h in enumerate(hits, start=1):
        page = f", page {h.metadata['page']}" if h.metadata.get("page") else ""
        blocks.append(f"[{i}] ({h.metadata.get('source')}{page})\n{h.text}")
    user = "Context:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def answer(question: str, hits: list[Hit], llm: LLM) -> Answer:
    if not hits:
        return Answer(NO_ANSWER, [])
    return Answer(llm.chat(build_messages(question, hits)), build_sources(hits))


def answer_stream(question: str, hits: list[Hit], llm: LLM) -> Iterator[str]:
    if not hits:
        yield NO_ANSWER
        return
    yield from llm.stream(build_messages(question, hits))

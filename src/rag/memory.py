"""Conversation memory: turn a follow-up into a question that makes sense on its own."""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel

from .llm import LLM

log = logging.getLogger(__name__)

# Enough for the last three exchanges, and small enough to stay within num_ctx.
MAX_MESSAGES = 6
MAX_CHARS = 1000

REWRITE_PROMPT = (
    "Rewrite the user's last question as one standalone search question, using the conversation "
    "to fill in what it refers to. If it already stands alone, return it unchanged. "
    "Do not answer it. Reply with the question only."
)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str


def standalone_question(question: str, history: list[Message], llm: LLM) -> str:
    """Return `question` rewritten using `history`, or unchanged if that isn't possible."""
    if not history:
        return question
    lines = [f"{m.role.title()}: {m.content[:MAX_CHARS]}" for m in history[-MAX_MESSAGES:]]
    user = "Conversation:\n" + "\n".join(lines) + f"\n\nLast question: {question}"
    messages = [{"role": "system", "content": REWRITE_PROMPT}, {"role": "user", "content": user}]
    try:
        # Silent reasoning would add a long wait to what is a small task.
        rewritten = llm.chat(messages, think=False).strip()
    except Exception:  # memory is a convenience: still answer the question as typed
        log.warning("Could not rewrite the question", exc_info=True)
        return question
    return rewritten or question

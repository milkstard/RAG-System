from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .loaders import Document

SEPARATORS = ["\n\n", "\n", ". ", " "]


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict


def split_text(text: str, size: int, overlap: int) -> list[str]:
    if overlap >= size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            for sep in SEPARATORS:
                idx = window.rfind(sep)
                if idx > size // 2:
                    end = start + idx + len(sep)
                    break
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_documents(docs: list[Document], size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    counters: dict[tuple, int] = {}
    for doc in docs:
        key = (doc.metadata.get("source"), doc.metadata.get("page"))
        for piece in split_text(doc.text, size, overlap):
            idx = counters.get(key, 0)
            counters[key] = idx + 1
            raw = f"{key[0]}|{key[1]}|{idx}"
            cid = hashlib.sha256(raw.encode()).hexdigest()
            meta = {k: v for k, v in doc.metadata.items() if v is not None}
            meta["chunk_index"] = idx
            chunks.append(Chunk(cid, piece, meta))
    return chunks

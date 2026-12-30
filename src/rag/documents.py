"""Show the passage behind a citation: pick the quoted sentence and find it in the document."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf

from .loaders import load_file
from .store import Hit, VectorStore

PAGE_ZOOM = 2  # sharp enough on a high-density screen
MAX_QUOTE = 300

_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"“(]?[A-Z0-9])")
_WORD = re.compile(r"\d[\d,.]*\d|\d|[^\W\d_]{3,}")
_STOPWORDS = frozenset(
    ["the", "and", "for", "that", "with", "this", "was", "were", "are", "from", "have", "has", "had", "not", "but", "its", "their", "than", "then", "which", "what", "when", "how", "does", "did", "you", "your", "they", "them", "there", "can", "will", "would"]
)


def _terms(text: str) -> set[str]:
    words = (w.replace(",", "") for w in _WORD.findall(text.lower()))
    return {w for w in words if w not in _STOPWORDS}


def _sentences(text: str) -> list[str]:
    parts = _SENTENCE_END.split(" ".join(text.split()))
    return [p[:MAX_QUOTE].rsplit(" ", 1)[0] if len(p) > MAX_QUOTE else p for p in parts if p]


def best_sentence(passage: str, claim: str) -> str:
    """The sentence of `passage` that shares the most words with `claim`; numbers count triple."""
    wanted = _terms(claim)

    def score(sentence: str) -> int:
        return sum(3 if t[0].isdigit() else 1 for t in _terms(sentence) & wanted)

    sentences = _sentences(passage)
    # A chunk can start or end mid-sentence; don't quote the fragment if there's anything else.
    whole = [s for s in sentences if not s[0].islower() and len(s.split()) >= 3]
    return max(whole or sentences, key=score, default="")


def add_quotes(sources: list[dict], hits: list[Hit], question: str, answer: str) -> list[dict]:
    """Add to each source the sentence to show for it, and whether the answer cites it.

    The sentence is the closest word match to what the answer says, not something the model reports.
    """
    claims: dict[int, list[str]] = {}
    for sentence in _SENTENCE_END.split(answer):
        for group in _CITATION.findall(sentence):
            for n in group.split(","):
                claims.setdefault(int(n), []).append(_CITATION.sub("", sentence))
    return [
        {**s, "quote": best_sentence(h.text, " ".join(claims.get(s["n"], [question]))),
         "cited": s["n"] in claims}
        for s, h in zip(sources, hits)
    ]


def _original(source: str, content_hash: str, docs_dir: Path) -> Path | None:
    """The file `source` was ingested from, if it's still in `docs_dir` and unchanged."""
    if Path(source).name != source:  # a URL, or anything that could leave docs_dir
        return None
    path = docs_dir / source
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != content_hash:
        return None
    return path


def _join(chunks: list[str]) -> str:
    """Put chunks back together, dropping the text each one repeats from the one before."""
    text = ""
    for chunk in chunks:
        limit = min(len(text), len(chunk))
        repeated = next((n for n in range(limit, 10, -1) if text.endswith(chunk[:n])), 0)
        text += chunk[repeated:] if repeated else ("\n\n" if text else "") + chunk
    return text


def _squash(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def find_marks(page: pymupdf.Page, quote: str) -> list[list[float]]:
    """Boxes around the lines of `quote`, as [left, top, width, height] in % of the page."""
    words = page.get_text("words")
    squashed = [_squash(w[4]) for w in words]
    needle = _squash(quote)
    start = "".join(squashed).find(needle) if needle else -1
    if start < 0:
        return []
    lines: dict[tuple[int, int], pymupdf.Rect] = {}
    position = 0
    for word, text in zip(words, squashed):
        if text and position < start + len(needle) and position + len(text) > start:
            key = (word[5], word[6])  # block and line number
            box = pymupdf.Rect(word[:4]) * page.rotation_matrix
            lines[key] = lines[key] | box if key in lines else box
        position += len(text)
    w, h = page.rect.width, page.rect.height
    return [
        [round(r.x0 / w * 100, 2), round(r.y0 / h * 100, 2),
         round(r.width / w * 100, 2), round(r.height / h * 100, 2)]
        for r in lines.values()
    ]


def view(
    store: VectorStore, docs_dir: Path, source: str, page: int = 1, quote: str = ""
) -> dict[str, Any] | None:
    """What to show for `source`, or None if it isn't ingested.

    A PDF still on disk is shown as page images. Everything else is shown as text.
    """
    chunks = store.source_chunks(source)
    if not chunks:
        return None
    path = _original(source, chunks[0][1].get("content_hash", ""), docs_dir)
    if path and path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as pdf:
            number = min(max(page, 1), pdf.page_count)
            current = pdf[number - 1]
            return {
                "kind": "pdf", "pages": pdf.page_count, "page": number,
                "width": round(current.rect.width * PAGE_ZOOM),
                "height": round(current.rect.height * PAGE_ZOOM),
                "marks": find_marks(current, quote) if quote else [],
            }
    if path:
        text = "\n\n".join(d.text for d in load_file(path))
    else:
        text = _join([t for t, _ in chunks])
    # The quote has its line breaks collapsed, so let any run of whitespace match.
    pattern = r"\s+".join(map(re.escape, quote.split()))
    match = re.search(pattern, text) if pattern else None
    start, end = match.span() if match else (0, 0)
    return {"kind": "text", "before": text[:start], "hit": text[start:end], "after": text[end:]}


def page_png(store: VectorStore, docs_dir: Path, source: str, page: int) -> bytes | None:
    """One page of an ingested PDF as a PNG, or None if there is no such page."""
    chunks = store.source_chunks(source)
    path = chunks and _original(source, chunks[0][1].get("content_hash", ""), docs_dir)
    if not path or path.suffix.lower() != ".pdf":
        return None
    with pymupdf.open(path) as pdf:
        if not 1 <= page <= pdf.page_count:
            return None
        return pdf[page - 1].get_pixmap(matrix=pymupdf.Matrix(PAGE_ZOOM, PAGE_ZOOM)).tobytes("png")

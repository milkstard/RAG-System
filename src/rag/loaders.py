from __future__ import annotations

import hashlib
import logging
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

SUPPORTED = {".pdf", ".md", ".txt", ".docx", ".html", ".htm"}


@dataclass
class Document:
    text: str
    metadata: dict = field(default_factory=dict)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_text(text: str) -> str:
    """NFKC: map look-alike characters (math italic 𝐴, ligatures ﬁ, superscripts) to plain ones."""
    return unicodedata.normalize("NFKC", text)


def _load_pdf(path: Path, raw: bytes) -> list[Document]:
    import pymupdf

    docs = []
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        for i, page in enumerate(pdf, start=1):
            text = normalize_text(page.get_text()).strip()
            if text:
                docs.append(Document(text, {"page": i}))
    return docs


def _load_text(path: Path, raw: bytes) -> list[Document]:
    return [Document(raw.decode("utf-8", errors="replace"), {})]


def _load_docx(path: Path, raw: bytes) -> list[Document]:
    import docx

    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return [Document("\n".join(parts), {})]


def html_to_document(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    return title, text


def _load_html(path: Path, raw: bytes) -> list[Document]:
    title, text = html_to_document(raw.decode("utf-8", errors="replace"))
    return [Document(text, {"title": title} if title else {})]


_LOADERS = {
    ".pdf": _load_pdf,
    ".md": _load_text,
    ".txt": _load_text,
    ".docx": _load_docx,
    ".html": _load_html,
    ".htm": _load_html,
}


def load_file(path: str | Path) -> list[Document]:
    path = Path(path)
    raw = path.read_bytes()
    source = path.name
    content_hash = _hash(raw)
    docs = _LOADERS[path.suffix.lower()](path, raw)
    for d in docs:
        d.metadata.setdefault("title", source)
        d.metadata.update(source=source, content_hash=content_hash)
    return [d for d in docs if d.text.strip()]


def load_url(url: str) -> list[Document]:
    resp = httpx.get(url, follow_redirects=True, timeout=30)
    resp.raise_for_status()
    title, text = html_to_document(resp.text)
    meta = {"source": url, "title": title or url, "content_hash": _hash(resp.content)}
    return [Document(text, meta)] if text.strip() else []


def load_path(target: str | Path) -> list[Document]:
    """Load a file, directory (recursive) or http(s) URL."""
    s = str(target)
    if s.startswith(("http://", "https://")):
        return load_url(s)
    p = Path(s)
    if p.is_dir():
        docs: list[Document] = []
        for f in sorted(p.rglob("*")):
            if f.is_file():
                docs.extend(load_path(f))
        return docs
    if p.suffix.lower() not in SUPPORTED:
        log.warning("Skipping unsupported file: %s", p)
        return []
    return load_file(p)

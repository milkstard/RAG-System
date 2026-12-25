from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field

from .chunking import chunk_documents
from .embeddings import Embedder
from .loaders import load_path
from .store import VectorStore

log = logging.getLogger(__name__)


@dataclass
class IngestReport:
    sources_added: int = 0
    sources_skipped: int = 0
    chunks_added: int = 0
    errors: list[str] = field(default_factory=list)


def ingest(targets, store: VectorStore, embedder: Embedder, size: int, overlap: int,
           progress=None) -> IngestReport:
    report = IngestReport()
    for target in targets:
        try:
            docs = load_path(target)
        except Exception as e:  # noqa: BLE001
            report.errors.append(f"{target}: {e}")
            continue
        by_source = defaultdict(list)
        for d in docs:
            by_source[d.metadata["source"]].append(d)
        for source, sdocs in by_source.items():
            try:
                new_hash = sdocs[0].metadata["content_hash"]
                old_hash = store.source_hash(source)
                if old_hash == new_hash:
                    report.sources_skipped += 1
                    continue
                if old_hash is not None:
                    store.delete_source(source)
                chunks = chunk_documents(sdocs, size, overlap)
                vecs = embedder.embed_documents(
                    [c.text for c in chunks], [c.metadata.get("title") for c in chunks]
                )
                store.upsert(chunks, vecs)
                report.sources_added += 1
                report.chunks_added += len(chunks)
                if progress:
                    progress(source, len(chunks))
            except Exception as e:  # noqa: BLE001
                report.errors.append(f"{source}: {e}")
    return report

import pytest

from rag.generate import NO_ANSWER, answer
from rag.ingest import ingest
from rag.retrieve import retrieve


def _docs(tmp_path):
    (tmp_path / "cats.txt").write_text("cats purr and sleep all day long")
    (tmp_path / "space.txt").write_text("rockets launch satellites into orbit")
    return tmp_path


def test_ingest_idempotent_and_updates(tmp_path, store, embedder):
    d = _docs(tmp_path)
    r1 = ingest([d], store, embedder, 500, 50)
    assert r1.sources_added == 2 and store.count() == 2
    r2 = ingest([d], store, embedder, 500, 50)
    assert r2.sources_skipped == 2 and store.count() == 2
    (d / "cats.txt").write_text("dogs bark loudly")
    r3 = ingest([d], store, embedder, 500, 50)
    assert r3.sources_added == 1 and store.count() == 2


def test_retrieve_and_answer(tmp_path, store, embedder, llm):
    ingest([_docs(tmp_path)], store, embedder, 500, 50)
    hits = retrieve("rockets orbit", store, embedder, 1)
    assert hits[0].metadata["source"] == "space.txt"
    a = answer("rockets orbit", hits, llm)
    assert a.text == "fake answer [1]" and a.sources[0]["source"] == "space.txt"


def test_no_hits_skips_llm(llm):
    assert answer("q", [], llm).text == NO_ANSWER


def test_source_filter_and_model_mismatch(tmp_path, store, embedder):
    ingest([_docs(tmp_path)], store, embedder, 500, 50)
    hits = retrieve("rockets", store, embedder, 5, source="cats.txt")
    assert {h.metadata["source"] for h in hits} == {"cats.txt"}
    from rag.store import VectorStore
    with pytest.raises(RuntimeError):
        VectorStore(store.client._identifier if False else str(tmp_path / "chroma"), "test", "other")

from rag.chunking import chunk_documents, split_text
from rag.loaders import Document


def test_short_text_single_chunk():
    assert split_text("hello", 100, 10) == ["hello"]


def test_split_respects_size_and_overlaps():
    text = " ".join(f"word{i}" for i in range(300))
    pieces = split_text(text, 200, 40)
    assert len(pieces) > 1
    assert all(len(p) <= 200 for p in pieces)


def test_ids_deterministic():
    d = [Document("a " * 500, {"source": "x.txt"})]
    a = chunk_documents(d, 200, 20)
    b = chunk_documents(d, 200, 20)
    assert [c.id for c in a] == [c.id for c in b]
    assert len({c.id for c in a}) == len(a)

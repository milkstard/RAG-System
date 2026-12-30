import pymupdf
from test_api import client

from rag import api, documents
from rag.ingest import ingest
from rag.store import Hit

PASSAGE = "Cats sleep a lot. Rockets reach orbit in 9 minutes. Bread needs yeast."


def test_quotes_follow_the_citing_claim():
    hits = [Hit("a", PASSAGE, {}, 1.0), Hit("b", PASSAGE, {}, 0.5)]
    sources = [{"n": 1}, {"n": 2}]
    first, second = documents.add_quotes(
        sources, hits, "why does bread need yeast", "It takes 9 minutes [1]."
    )
    assert first["quote"] == "Rockets reach orbit in 9 minutes." and first["cited"]
    assert second["quote"] == "Bread needs yeast." and not second["cited"]


def test_quote_skips_the_fragment_a_chunk_starts_with():
    passage = "e had they done nothing. The account grew over five years."
    assert documents.best_sentence(passage, "nothing") == "The account grew over five years."


def test_pdf_page_has_marks_and_image(store, embedder, tmp_path):
    path = tmp_path / "r.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Cats sleep a lot.")
        page.insert_text((72, 100), "Rockets reach orbit in 9 minutes.")
        pdf.save(path)
    ingest([str(path)], store, embedder, 800, 150)
    found = documents.view(store, tmp_path, "r.pdf", 1, "Rockets reach orbit in 9 minutes.")
    assert found["kind"] == "pdf" and found["pages"] == 1
    assert len(found["marks"]) == 1
    assert documents.page_png(store, tmp_path, "r.pdf", 1).startswith(b"\x89PNG")
    assert documents.page_png(store, tmp_path, "r.pdf", 2) is None
    # A file that changed since it was ingested no longer matches its passages.
    path.write_bytes(b"changed")
    assert documents.view(store, tmp_path, "r.pdf")["kind"] == "text"


def test_text_view_marks_the_quote(store, embedder, tmp_path, monkeypatch):
    c = client(store, embedder, None, tmp_path, monkeypatch)
    try:
        c.post("/ingest", files=[("files", ("n.txt", b"Cats sleep.\nRockets  fly.", "text/plain"))])
        r = c.get("/document", params={"source": "n.txt", "quote": "Rockets fly."}).json()
        assert (r["before"], r["hit"]) == ("Cats sleep.\n", "Rockets  fly.")
        assert c.get("/document", params={"source": "../n.txt"}).status_code == 404
    finally:
        api.app.dependency_overrides.clear()


def test_delete_source_with_slashes(store, embedder, tmp_path, monkeypatch):
    c = client(store, embedder, None, tmp_path, monkeypatch)
    try:
        r = c.delete("/sources/https%3A%2F%2Fexample.com%2Fa%2Fb")
        assert r.json() == {"deleted": "https://example.com/a/b"}
    finally:
        api.app.dependency_overrides.clear()

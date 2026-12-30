from fastapi.testclient import TestClient

from rag import api
from rag.api import get_embedder, get_llm, get_store


def client(store, embedder, llm, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DOCS_DIR", tmp_path / "uploads")
    api.app.dependency_overrides[get_store] = lambda: store
    api.app.dependency_overrides[get_embedder] = lambda: embedder
    api.app.dependency_overrides[get_llm] = lambda: llm
    return TestClient(api.app)


def test_ingest_query_delete(store, embedder, llm, tmp_path, monkeypatch):
    c = client(store, embedder, llm, tmp_path, monkeypatch)
    try:
        r = c.post("/ingest", files=[("files", ("n.txt", b"rockets reach orbit", "text/plain"))])
        assert r.status_code == 200 and r.json()["chunks_added"] == 1
        r = c.post("/query", json={"question": "rockets orbit"})
        assert r.json()["answer"] == "fake answer [1]"
        assert r.json()["sources"][0]["source"] == "n.txt"
        assert set(r.json()["timings"]) == {"retrieval_s", "generation_s"}
        r = c.post("/query?stream=true", json={"question": "rockets"})
        assert "data: fake " in r.text
        assert c.get("/sources").json() == {"n.txt": 1}
        assert c.delete("/sources/n.txt").status_code == 200
        assert c.get("/sources").json() == {}
    finally:
        api.app.dependency_overrides.clear()


def test_chat_page():
    c = TestClient(api.app)
    r = c.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert 'id="chat-form"' in r.text
    assert api.get_settings().llm_model in r.text
    for asset in ("chat.js", "chat.css"):
        assert f"/static/{asset}" in r.text
        assert c.get(f"/static/{asset}").status_code == 200

import hashlib

import pytest

from rag.store import VectorStore


class FakeEmbedder:
    model = "fake-embed"

    def _vec(self, text):
        words = text.lower().split()
        v = [0.0] * 64
        for w in words:
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
        return v

    def embed_documents(self, texts, titles=None):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


class FakeLLM:
    model = "fake-llm"

    def chat(self, messages, think=None):
        return "fake answer [1]"

    def stream(self, messages):
        yield from ["fake ", "answer [1]"]


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def store(tmp_path):
    return VectorStore(str(tmp_path / "chroma"), "test", "fake-embed")

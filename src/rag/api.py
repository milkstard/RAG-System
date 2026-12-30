import json
import logging
import re
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import BaseModel

from . import documents, services
from .config import get_settings
from .generate import NO_ANSWER, answer, answer_stream, build_sources
from .ingest import ingest as run_ingest
from .llm import check_ollama
from .memory import Message, standalone_question
from .retrieve import retrieve

log = logging.getLogger(__name__)
app = FastAPI(title="RAG System")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

templates = Jinja2Templates(
    env=Environment(loader=PackageLoader("rag"), autoescape=True, undefined=StrictUndefined)
)


# Parameterless wrappers: FastAPI would otherwise treat the Settings argument as a request body.
# ChromaDB fails if two requests open its client at the same moment, as the chat page's first two do.
_store_lock = threading.Lock()


def get_store():
    with _store_lock:
        return services.get_store()


def get_embedder():
    return services.get_embedder()


def get_llm():
    return services.get_llm()

DOCS_DIR = Path("data/docs")


class QueryRequest(BaseModel):
    question: str
    k: int | None = None
    source: str | None = None
    history: list[Message] = []


class IngestRequest(BaseModel):
    urls: list[str]


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def chat_page(request: Request):
    s = get_settings()
    local = urlsplit(s.ollama_host).hostname in {"localhost", "127.0.0.1", "::1"}
    return templates.TemplateResponse(
        request, "chat.html",
        {"llm_model": s.llm_model, "local": local, "no_answer": NO_ANSWER},
    )


@app.get("/health")
def health(store=Depends(get_store)):
    s = get_settings()
    problems = check_ollama(s.ollama_host, [s.llm_model, s.embed_model])
    return {"ok": not problems, "problems": problems, "chunks": store.count()}


def _report(r):
    return {"sources_added": r.sources_added, "sources_skipped": r.sources_skipped,
            "chunks_added": r.chunks_added, "errors": r.errors}


@app.post("/ingest")
def ingest_endpoint(files: list[UploadFile] = File(...),
                    store=Depends(get_store), emb=Depends(get_embedder)):
    s = get_settings()
    targets: list[str] = []
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    for f in files:
        name = re.sub(r"[^\w.\- ]", "_", Path(f.filename or "upload").name)
        dest = DOCS_DIR / name
        with dest.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        targets.append(str(dest))
    if not targets:
        raise HTTPException(400, "Provide at least one file")
    return _report(run_ingest(targets, store, emb, s.chunk_size, s.chunk_overlap))


@app.post("/ingest/urls")
def ingest_urls(body: IngestRequest, store=Depends(get_store), emb=Depends(get_embedder)):
    s = get_settings()
    return _report(run_ingest(body.urls, store, emb, s.chunk_size, s.chunk_overlap))


def _sse(data: dict) -> str:
    # JSON keeps line breaks in a token from breaking the event framing.
    return f"data: {json.dumps(data)}\n\n"


def _stream_events(question, hits, llm):
    """The question searched for, token events, then the sources with their quotes.

    A failure part-way becomes an error event.
    """
    yield _sse({"question": question})
    tokens: list[str] = []
    try:
        for tok in answer_stream(question, hits, llm):
            tokens.append(tok)
            yield _sse({"token": tok})
    except Exception:  # the 200 status has already been sent
        log.exception("Answer stream failed")
        yield _sse({"error": "The model stopped responding. Run `rag doctor` to check Ollama."})
        return
    sources = build_sources(hits)
    yield _sse({"sources": documents.add_quotes(sources, hits, question, "".join(tokens))})


@app.post("/query")
def query_endpoint(req: QueryRequest, stream: bool = False, store=Depends(get_store),
                   emb=Depends(get_embedder), llm=Depends(get_llm)):
    s = get_settings()
    t0 = time.perf_counter()
    question = standalone_question(req.question, req.history, llm)
    t1 = time.perf_counter()
    hits = retrieve(question, store, emb, req.k or s.top_k, s.min_score, req.source)
    t2 = time.perf_counter()
    if stream:
        return StreamingResponse(_stream_events(question, hits, llm),
                                 media_type="text/event-stream")
    a = answer(question, hits, llm)
    t3 = time.perf_counter()
    sources = documents.add_quotes(a.sources, hits, question, a.text)
    return {"question": question, "answer": a.text, "sources": sources,
            "timings": {"rewrite_s": round(t1 - t0, 2), "retrieval_s": round(t2 - t1, 2),
                        "generation_s": round(t3 - t2, 2)}}


@app.get("/sources")
def list_sources(store=Depends(get_store)):
    return store.list_sources()


@app.get("/document")
def view_document(source: str, page: int = 1, quote: str = "", store=Depends(get_store)):
    found = documents.view(store, DOCS_DIR, source, page, quote)
    if found is None:
        raise HTTPException(404, "No such document")
    return found


@app.get("/document/page")
def document_page(source: str, page: int = 1, store=Depends(get_store)):
    png = documents.page_png(store, DOCS_DIR, source, page)
    if png is None:
        raise HTTPException(404, "No such page")
    return Response(png, media_type="image/png")


# `:path` because a web page's source is its URL, slashes included.
@app.delete("/sources/{source:path}")
def delete_source(source: str, store=Depends(get_store)):
    store.delete_source(source)
    return {"deleted": source}

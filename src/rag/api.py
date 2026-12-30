import json
import logging
import re
import shutil
import time
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import BaseModel

from . import services
from .config import get_settings
from .generate import answer, answer_stream, build_sources
from .ingest import ingest as run_ingest
from .llm import check_ollama
from .retrieve import retrieve

log = logging.getLogger(__name__)
app = FastAPI(title="RAG System")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

templates = Jinja2Templates(
    env=Environment(loader=PackageLoader("rag"), autoescape=True, undefined=StrictUndefined)
)


# Parameterless wrappers: FastAPI would otherwise treat the Settings argument as a request body.
def get_store():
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


class IngestRequest(BaseModel):
    urls: list[str]


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def chat_page(request: Request):
    return templates.TemplateResponse(request, "chat.html", {"llm_model": get_settings().llm_model})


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
    """Token events, then the sources. A failure part-way becomes an error event."""
    try:
        for tok in answer_stream(question, hits, llm):
            yield _sse({"token": tok})
    except Exception:  # the 200 status has already been sent
        log.exception("Answer stream failed")
        yield _sse({"error": "The model stopped responding. Run `rag doctor` to check Ollama."})
        return
    yield _sse({"sources": build_sources(hits)})


@app.post("/query")
def query_endpoint(req: QueryRequest, stream: bool = False, store=Depends(get_store),
                   emb=Depends(get_embedder), llm=Depends(get_llm)):
    s = get_settings()
    t0 = time.perf_counter()
    hits = retrieve(req.question, store, emb, req.k or s.top_k, s.min_score, req.source)
    t1 = time.perf_counter()
    if stream:
        return StreamingResponse(_stream_events(req.question, hits, llm),
                                 media_type="text/event-stream")
    a = answer(req.question, hits, llm)
    t2 = time.perf_counter()
    return {"answer": a.text, "sources": a.sources,
            "timings": {"retrieval_s": round(t1 - t0, 2), "generation_s": round(t2 - t1, 2)}}


@app.get("/sources")
def list_sources(store=Depends(get_store)):
    return store.list_sources()


@app.delete("/sources/{source}")
def delete_source(source: str, store=Depends(get_store)):
    store.delete_source(source)
    return {"deleted": source}

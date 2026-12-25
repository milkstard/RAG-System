from __future__ import annotations

import sys

import typer
from rich.console import Console
from rich.table import Table

from .config import get_settings
from .generate import answer_stream, build_sources
from .ingest import ingest as run_ingest
from .llm import check_ollama
from .retrieve import retrieve
from .services import get_embedder, get_llm, get_store

# Documents contain arbitrary Unicode; never crash on a narrow Windows console encoding.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

app = typer.Typer(help="Local RAG system (Ollama + ChromaDB)", no_args_is_help=True)
console = Console()


def _ask(question: str, k: int | None, source: str | None, show_context: bool) -> None:
    s = get_settings()
    store, emb, llm = get_store(), get_embedder(), get_llm()
    hits = retrieve(question, store, emb, k or s.top_k, s.min_score, source)
    if show_context:
        for i, h in enumerate(hits, 1):
            console.print(f"[dim][{i}] {h.metadata.get('source')} ({h.score:.3f})\n{h.text}\n[/dim]")
    for token in answer_stream(question, hits, llm):
        console.print(token, end="", markup=False, highlight=False)
    console.print()
    if hits:
        t = Table("#", "Source", "Page", "Score")
        for src in build_sources(hits):
            t.add_row(str(src["n"]), str(src["source"]), str(src["page"] or "-"), str(src["score"]))
        console.print(t)


@app.command()
def ingest(targets: list[str] = typer.Argument(..., help="Files, folders or URLs")):
    """Ingest documents into the vector store."""
    s = get_settings()
    report = run_ingest(
        targets, get_store(), get_embedder(), s.chunk_size, s.chunk_overlap,
        progress=lambda src, n: console.print(f"  + {src}: {n} chunks"),
    )
    console.print(
        f"Added {report.sources_added} sources ({report.chunks_added} chunks), "
        f"skipped {report.sources_skipped} unchanged."
    )
    for err in report.errors:
        console.print(f"[red]error:[/red] {err}")
    if report.errors:
        raise typer.Exit(1)


@app.command()
def query(question: str, k: int = typer.Option(None, "--k"),
          source: str = typer.Option(None, "--source"),
          show_context: bool = typer.Option(False, "--show-context")):
    """Ask a question."""
    _ask(question, k, source, show_context)


@app.command()
def chat():
    """Interactive Q&A (empty line or Ctrl+C to quit)."""
    while True:
        try:
            q = console.input("[bold cyan]you>[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        _ask(q, None, None, False)


@app.command()
def sources():
    """List ingested sources."""
    t = Table("Source", "Chunks")
    for name, n in sorted(get_store().list_sources().items()):
        t.add_row(name, str(n))
    console.print(t)


@app.command()
def delete(source: str):
    """Delete a source's chunks."""
    get_store().delete_source(source)
    console.print(f"Deleted {source}")


@app.command()
def reset(yes: bool = typer.Option(False, "--yes")):
    """Wipe the collection."""
    if not yes:
        typer.confirm("Delete ALL ingested data?", abort=True)
    get_store().reset()
    console.print("Collection reset.")


@app.command()
def doctor():
    """Check Ollama, models and ChromaDB."""
    s = get_settings()
    problems = check_ollama(s.ollama_host, [s.llm_model, s.embed_model])
    try:
        console.print(f"ChromaDB OK ({get_store(s).count()} chunks)")
    except Exception as e:  # noqa: BLE001
        problems.append(f"ChromaDB: {e}")
    for p in problems:
        console.print(f"[red]FAIL[/red] {p}")
    if problems:
        raise typer.Exit(1)
    console.print("[green]All checks passed.[/green]")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    """Run the REST API."""
    import uvicorn

    uvicorn.run("rag.api:app", host=host, port=port)

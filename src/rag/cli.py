from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .config import get_settings
from .evaluate import load_dataset, run_eval
from .generate import answer_stream, build_sources
from .ingest import ingest as run_ingest
from .llm import OllamaLLM, check_ollama
from .memory import Message, standalone_question
from .retrieve import retrieve
from .services import get_embedder, get_llm, get_store

# Documents contain arbitrary Unicode; never crash on a narrow Windows console encoding.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

app = typer.Typer(help="Local RAG system (Ollama + ChromaDB)", no_args_is_help=True)
console = Console()


def _ask(question: str, k: int | None, source: str | None, show_context: bool,
         history: list[Message] | None = None) -> str:
    """Print the answer to `question` and return its text."""
    s = get_settings()
    store, emb, llm = get_store(), get_embedder(), get_llm()
    rewritten = standalone_question(question, history or [], llm)
    if rewritten != question:
        console.print(f"Searched for: {rewritten}", style="dim", markup=False, highlight=False)
        question = rewritten
    t0 = time.perf_counter()
    hits = retrieve(question, store, emb, k or s.top_k, s.min_score, source)
    t_retrieval = time.perf_counter() - t0
    console.print(f"[dim]Retrieval done   {t_retrieval:.1f}s ({len(hits)} chunks)[/dim]")
    if show_context:
        for i, h in enumerate(hits, 1):
            console.print(f"[dim][{i}] {h.metadata.get('source')} ({h.score:.3f})\n{h.text}\n[/dim]")
    console.print("[dim]Waiting for the LLM...[/dim]")
    t1 = time.perf_counter()
    first = True
    tokens: list[str] = []
    for token in answer_stream(question, hits, llm):
        tokens.append(token)
        if first:
            console.print(f"[dim]LLM first token  {time.perf_counter() - t1:.1f}s[/dim]")
            first = False
        console.print(token, end="", markup=False, highlight=False)
    console.print()
    console.print(f"[dim]LLM done         {time.perf_counter() - t1:.1f}s "
                  f"(total {time.perf_counter() - t0:.1f}s)[/dim]")
    if hits:
        t = Table("#", "Source", "Page", "Score")
        for src in build_sources(hits):
            t.add_row(str(src["n"]), str(src["source"]), str(src["page"] or "-"), str(src["score"]))
        console.print(t)
    return "".join(tokens)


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


@app.command("eval")
def eval_cmd(dataset: Path = typer.Argument(..., help="JSONL file of questions and gold answers"),
             k: int = typer.Option(None, "--k", help="Chunks retrieved per question"),
             source: str = typer.Option(None, "--source", help="Override the dataset's source filter"),
             judge_model: str = typer.Option(None, "--judge-model", help="Default: the answer model"),
             no_judge: bool = typer.Option(False, "--no-judge", help="Skip the LLM judge"),
             out: Path = typer.Option(None, "--out", help="Results JSON path")):
    """Evaluate retrieval and answer quality against a gold question set."""
    s = get_settings()
    k = k or s.top_k
    items = load_dataset(dataset)
    judge_llm = None if no_judge else OllamaLLM(
        s.ollama_host, judge_model or s.llm_model, 0.0, s.num_ctx)

    out = out or Path("data/eval/results") / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".partial.jsonl")
    partial.write_text("", encoding="utf-8")

    def show(r: dict) -> None:
        with partial.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        mark = "[green]PASS[/green]" if r["passed"] else "[red]FAIL[/red]"
        console.print(
            f"{mark} {r['id']} retrieval {r['retrieval_s']}s | LLM {r['generation_s']}s | "
            f"judge {r['judge_s']}s | pages={r['retrieved_pages']}")

    rep = run_eval(items, get_store(), get_embedder(), get_llm(), judge_llm, k, source,
                   s.min_score, progress=show)
    agg = rep["aggregate"]

    t = Table("Section", "Score")
    for sec, v in agg["sections"].items():
        t.add_row(f"{sec}. {v['name']}", f"{v['score']}/{v['total']}")
    t.add_row("[bold]Total[/bold]", f"[bold]{agg['total']['score']}/{agg['total']['of']}[/bold]")
    console.print(t)

    def pct(v):
        return "-" if v is None else f"{v:.0%}"

    tt = Table("Q", "Section", "Result", "Retrieval (s)", "LLM (s)", "Judge (s)", "Total (s)")
    for r in rep["results"]:
        tt.add_row(r["id"], r["section"], "PASS" if r["passed"] else "FAIL",
                   f"{r['retrieval_s']:.2f}", f"{r['generation_s']:.1f}", f"{r['judge_s']:.1f}",
                   f"{r['retrieval_s'] + r['generation_s'] + r['judge_s']:.1f}")
    tt.add_row("[bold]Mean[/bold]", "", "", f"{agg['mean_retrieval_s']:.2f}",
               f"{agg['mean_generation_s']:.1f}", f"{agg['mean_judge_s']:.1f}",
               f"{agg['mean_retrieval_s'] + agg['mean_generation_s'] + agg['mean_judge_s']:.1f}")
    console.print(tt)

    m = Table("Metric", "Value")
    for kk, v in agg["retrieval"]["hit_at_k"].items():
        m.add_row(f"Hit@{kk}", pct(v))
    m.add_row("MRR", f"{agg['retrieval']['mrr']:.3f}")
    m.add_row("Correctness (judge)", "-" if agg["correctness_mean"] is None
              else f"{agg['correctness_mean']:.2f}")
    m.add_row("Faithful (judge)", pct(agg["faithful_rate"]))
    m.add_row("Numeric match", pct(agg["numeric_match_rate"]))
    m.add_row("Valid citations", pct(agg["citation_valid_rate"]))
    m.add_row("False refusals", pct(agg["false_refusal_rate"]))
    m.add_row("Abstained on unanswerable", pct(agg["abstention_pass_rate"]))
    console.print(m)

    for r in rep["results"]:
        if not r["passed"]:
            console.print(f"\n[red]FAIL {r['id']}[/red] {r['question']}\n"
                          f"  gold: {r['gold']}\n  got:  {r['predicted']}\n"
                          f"  gold pages {r['gold_pages']} / retrieved {r['retrieved_pages']}",
                          markup=True, highlight=False)

    rep["config"] = {
        "llm_model": s.llm_model, "embed_model": s.embed_model, "judge_model":
        None if no_judge else (judge_model or s.llm_model), "chunk_size": s.chunk_size,
        "chunk_overlap": s.chunk_overlap, "top_k": k, "min_score": s.min_score,
        "temperature": s.temperature, "dataset": str(dataset),
    }
    out.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"\nResults written to {out}")


@app.command()
def chat():
    """Interactive Q&A (empty line or Ctrl+C to quit)."""
    history: list[Message] = []
    while True:
        try:
            q = console.input("[bold cyan]you>[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        reply = _ask(q, None, None, False, history)
        history += [Message(role="user", content=q), Message(role="assistant", content=reply)]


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

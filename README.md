# RAG-System

Fully local Retrieval-Augmented Generation: **Ollama** (`gemma4` for answers, `embeddinggemma` for
embeddings) + **ChromaDB**. Ingests PDF, Markdown/text, DOCX and HTML (files, folders or URLs).
Answers cite their sources. Use it from a CLI, a simple chat page or a REST API.

## Setup
1. Install [Ollama](https://ollama.com/download), then:
   ```
   ollama pull gemma4
   ollama pull embeddinggemma
   ```
2. Install the project:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -e ".[dev]"
   copy .env.example .env   # optional; all settings use the RAG_ prefix
   ```
3. Check everything: `rag doctor`

## Project structure
| File | Usage |
|---|---|
| `pyproject.toml` | Dependencies, `rag` command and tool config |
| `.env.example` | Template of all settings (copy to `.env`) |
| `data/docs/sample.md` | Sample document to try ingesting |
| `data/chroma/` | ChromaDB storage (created on first use, gitignored) |
| `src/rag/config.py` | Settings (models, chunk size, top-k) from env |
| `src/rag/loaders.py` | Reads PDF (PyMuPDF), MD/TXT, DOCX, HTML and URLs |
| `src/rag/chunking.py` | Splits text into overlapping chunks with stable IDs |
| `src/rag/embeddings.py` | Turns text into vectors via Ollama (embeddinggemma) |
| `src/rag/llm.py` | Chats with the Ollama model (gemma4) and checks Ollama health |
| `src/rag/store.py` | ChromaDB wrapper (save, search, delete, list) |
| `src/rag/ingest.py` | Pipeline: load, chunk, embed, store |
| `src/rag/memory.py` | Rewrites follow-up questions using the chat history |
| `src/rag/retrieve.py` | Finds the most relevant chunks for a question |
| `src/rag/generate.py` | Builds the prompt and returns an answer with citations |
| `src/rag/documents.py` | Picks the sentence to quote for a citation and locates it in the document |
| `src/rag/services.py` | Builds the store, embedder and LLM from settings |
| `src/rag/cli.py` | `rag` terminal commands |
| `src/rag/api.py` | FastAPI REST endpoints and the chat page |
| `src/rag/templates/`, `src/rag/static/` | Chat page: Jinja2 templates, CSS and JS |
| `src/rag/evaluate.py` | Retrieval and answer quality metrics (`rag eval`) |
| `data/eval/` | Gold questions (`stock_trader_qa.jsonl`, readable copy in `.md`); results go to `results/` |
| `tests/conftest.py` | Fake embedder and LLM, temp database |
| `tests/test_*.py` | Tests for chunking, loaders, pipeline and API |

## CLI
```
rag ingest data/docs https://example.com/page
rag query "What does this project use for embeddings?" --show-context
rag chat
rag sources | rag delete <source> | rag reset --yes
rag serve --port 8000
```
Re-ingesting unchanged files is skipped; changed files replace their old chunks.
Switching `RAG_EMBED_MODEL` requires `rag reset --yes` and a re-ingest.

## Chat page
Run `rag serve` and open http://localhost:8000/. Answers stream in and are formatted from Markdown
(`marked` and `DOMPurify`, kept in `static/vendor/`). Follow-up questions work: with history, the model first
rewrites your question so it stands alone, and the page shows what it searched for. The chat is kept
until the tab closes; **New Chat** clears it. `rag chat` remembers the conversation too.

The page also lists your documents, and you can add files or web links and remove them (with **Undo**).
Click a citation number to see the passage: PDFs open at the page with the sentence highlighted, other
documents open as text. The highlighted sentence is the closest word match to what the answer says, so
check it, don't assume it is exactly what the model read. Page images need the original file in
`data/docs/` (where uploads go); otherwise the stored text is shown.

## REST API (`rag serve`, docs at http://localhost:8000/docs)
| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Chat page (HTML) |
| GET | `/health` | Ollama + model status, chunk count |
| POST | `/ingest` | multipart upload (`files`) |
| POST | `/ingest/urls` | JSON `{"urls": [...]}` |
| POST | `/query[?stream=true]` | `{"question", "k"?, "source"?, "history"?}` (`history`: `[{"role": "user"\|"assistant", "content"}]`) → question searched + answer + sources (each with a `quote` and whether it was `cited`). With `stream=true`: SSE events of JSON, `{"question"}`, then `{"token"}` repeated, then `{"sources"}` (or `{"error"}`) |
| GET | `/sources` | chunks per source |
| GET | `/document?source=&page=&quote=` | how to show a source: PDF page count and highlight boxes, or its text |
| GET | `/document/page?source=&page=` | one PDF page as a PNG |
| DELETE | `/sources/{source}` | remove a source |

## Evaluation
```
rag ingest data/docs/how-to-earn-stock-trader.pdf
rag eval data/eval/stock_trader_qa.jsonl            # add --k 8, --no-judge, --judge-model ...
```
Dataset rows: `{"id","section","question","answer","pages":[..],"answerable","source"}`.
Reports Hit@k and MRR by page, judge correctness and faithfulness (local model, temperature 0),
number match, citation validity and abstention on unanswerable questions, plus a /20 score sheet
(pass = correct and cites a chunk from a gold page; for unanswerable, the exact refusal string).
Full results JSON with a config snapshot is saved to `data/eval/results/` for comparing runs.

## Tests
`pytest` (uses fake embedder/LLM, no Ollama needed) and `ruff check src tests`.

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .embeddings import Embedder
from .generate import NO_ANSWER, answer
from .llm import LLM
from .retrieve import retrieve
from .store import Hit, VectorStore

SECTIONS = {
    "A": "Direct", "B": "Reworded", "C": "Numbers and tables",
    "D": "More than one fact", "E": "Cannot be answered",
}

JUDGE_PROMPT = (
    "You grade answers from a question-answering system. Reply with ONLY a JSON object:\n"
    '{"correctness": 0 | 0.5 | 1, "faithful": true | false, "reason": "<one short sentence>"}\n'
    "correctness: 1 = the system answer contains all key facts and numbers of the reference "
    "answer and nothing contradicting it; 0.5 = partially correct or missing a key fact; "
    "0 = wrong or missing.\n"
    "faithful: true only if every claim in the system answer is supported by the context."
)


@dataclass
class EvalItem:
    id: str
    question: str
    answer: str
    section: str = ""
    pages: list[int] = field(default_factory=list)
    answerable: bool = True
    source: str | None = None


def load_dataset(path: str | Path) -> list[EvalItem]:
    items: list[EvalItem] = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            d = json.loads(line)
            items.append(EvalItem(
                id=d["id"], question=d["question"], answer=d["answer"],
                section=d.get("section", ""), pages=[int(p) for p in d.get("pages", [])],
                answerable=bool(d.get("answerable", True)), source=d.get("source"),
            ))
        except (KeyError, ValueError, TypeError) as e:
            raise ValueError(f"{path}:{n}: invalid dataset row ({e!r})") from e
    if not items:
        raise ValueError(f"{path}: dataset is empty")
    return items


# ---------- retrieval ----------

def eval_retrieval(pages: list[int], hits: list[Hit], ks: list[int]) -> dict:
    """Hit@k and reciprocal rank of the first chunk whose page is a gold page."""
    gold = set(pages)
    rank = next((i for i, h in enumerate(hits, 1) if h.metadata.get("page") in gold), None)
    return {
        "hit": {k: rank is not None and rank <= k for k in ks},
        "rr": 1 / rank if rank else 0.0,
    }


# ---------- deterministic answer checks ----------

_NUM = re.compile(r"(?<![\w.])[-−]?\$?\d[\d,]*(?:\.\d+)?")
_CITE = re.compile(r"\[(\d+)\]")


def numbers(text: str) -> set[float]:
    text = _CITE.sub(" ", text)
    out: set[float] = set()
    for tok in _NUM.findall(text):
        tok = tok.replace("−", "-").replace("$", "").replace(",", "")
        try:
            out.add(float(tok))
        except ValueError:
            pass
    return out


def numeric_match(gold: str, pred: str) -> bool | None:
    """True if every number of the gold answer appears in the prediction (None: no numbers)."""
    g = numbers(gold)
    if not g:
        return None
    p = numbers(pred)
    # A system answer may state a loss as "$0.75" where the gold says "-$0.75".
    return all(x in p or -x in p for x in g)


def citation_check(text: str, hits: list[Hit], pages: list[int]) -> dict:
    cited = sorted({int(n) for n in _CITE.findall(text)})
    valid = bool(cited) and all(1 <= n <= len(hits) for n in cited)
    cited_pages = sorted({hits[n - 1].metadata.get("page") for n in cited if 1 <= n <= len(hits)}
                         - {None})
    return {
        "cited": cited, "valid": valid, "cited_pages": cited_pages,
        "gold_page_cited": valid and bool(set(cited_pages) & set(pages)),
    }


def is_abstention(text: str) -> bool:
    return text.strip() == NO_ANSWER


# ---------- LLM judge ----------

def parse_judge(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        d = json.loads(m.group(0)) if m else {}
        c = float(d["correctness"])
        return {
            "correctness": min((0.0, 0.5, 1.0), key=lambda v: abs(v - c)),
            "faithful": bool(d.get("faithful", False)),
            "reason": str(d.get("reason", "")),
        }
    except (KeyError, ValueError, TypeError):
        return {"correctness": 0.0, "faithful": False, "reason": f"unparseable judge output: {raw[:120]!r}",
                "judge_error": True}


def judge(llm: LLM, item: EvalItem, pred: str, hits: list[Hit]) -> dict:
    ctx = "\n\n".join(f"[{i}] {h.text}" for i, h in enumerate(hits, 1))
    user = (f"Question: {item.question}\n\nReference answer: {item.answer}\n\n"
            f"System answer: {pred}\n\nContext given to the system:\n{ctx}")
    raw = llm.chat([{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": user}])
    return parse_judge(raw)


# ---------- orchestration ----------

def _passed(item: EvalItem, r: dict) -> bool:
    if not item.answerable:
        return r["abstained"]
    if r["abstained"]:
        return False
    # Judge verdict when available, otherwise the deterministic number check.
    correct = r["correctness"] == 1.0 if r.get("correctness") is not None else bool(r["numeric_match"])
    return correct and r["citation"]["gold_page_cited"]


def aggregate(results: list[dict], items: list[EvalItem], ks: list[int]) -> dict:
    by_id = {i.id: i for i in items}
    ans = [r for r in results if by_id[r["id"]].answerable]
    unans = [r for r in results if not by_id[r["id"]].answerable]
    n = len(ans) or 1
    judged = [r for r in ans if r.get("correctness") is not None]
    nums = [r["numeric_match"] for r in ans if r["numeric_match"] is not None]
    sections = {}
    for sec, name in SECTIONS.items():
        rs = [r for r in results if r["section"] == sec]
        if rs:
            sections[sec] = {"name": name, "score": sum(r["passed"] for r in rs), "total": len(rs)}
    return {
        "total": {"score": sum(r["passed"] for r in results), "of": len(results)},
        "sections": sections,
        "retrieval": {
            "hit_at_k": {k: sum(r["hit"][k] for r in ans) / n for k in ks},
            "mrr": sum(r["rr"] for r in ans) / n,
        },
        "correctness_mean": sum(r["correctness"] for r in judged) / len(judged) if judged else None,
        "faithful_rate": (sum(r["faithful"] for r in judged) / len(judged)) if judged else None,
        "numeric_match_rate": sum(nums) / len(nums) if nums else None,
        "citation_valid_rate": sum(r["citation"]["valid"] for r in ans) / n,
        "false_refusal_rate": sum(r["abstained"] for r in ans) / n,
        "abstention_pass_rate": (sum(r["abstained"] for r in unans) / len(unans)) if unans else None,
        "mean_latency_s": sum(r["latency_s"] for r in results) / (len(results) or 1),
        "mean_retrieval_s": sum(r["retrieval_s"] for r in results) / (len(results) or 1),
        "mean_generation_s": sum(r["generation_s"] for r in results) / (len(results) or 1),
        "mean_judge_s": sum(r["judge_s"] for r in results) / (len(results) or 1),
    }


def run_eval(items: list[EvalItem], store: VectorStore, embedder: Embedder, llm: LLM,
             judge_llm: LLM | None, k: int = 5, source: str | None = None,
             min_score: float = 0.0, progress=None) -> dict:
    ks = sorted({x for x in (1, 3, k) if x <= k})
    results: list[dict] = []
    for item in items:
        t0 = time.perf_counter()
        hits = retrieve(item.question, store, embedder, k, min_score, source or item.source)
        t1 = time.perf_counter()
        ans = answer(item.question, hits, llm)
        t2 = time.perf_counter()
        r: dict = {
            "id": item.id, "section": item.section, "question": item.question,
            "gold": item.answer, "gold_pages": item.pages, "predicted": ans.text,
            "retrieved_pages": [h.metadata.get("page") for h in hits],
            "retrieval_s": round(t1 - t0, 2), "generation_s": round(t2 - t1, 2),
            "judge_s": 0.0, "latency_s": round(t2 - t0, 2),
            "abstained": is_abstention(ans.text),
            "numeric_match": numeric_match(item.answer, ans.text) if item.answerable else None,
            "citation": citation_check(ans.text, hits, item.pages),
            "correctness": None, "faithful": None,
        }
        if item.answerable:
            r.update(eval_retrieval(item.pages, hits, ks))
        else:
            r.update(hit={x: False for x in ks}, rr=0.0)
        if judge_llm and item.answerable and not r["abstained"]:
            j = judge(judge_llm, item, ans.text, hits)
            r.update(correctness=j["correctness"], faithful=j["faithful"], judge_reason=j["reason"])
        elif judge_llm and item.answerable:
            r.update(correctness=0.0, faithful=True, judge_reason="false refusal")
        if judge_llm and item.answerable:
            r["judge_s"] = round(time.perf_counter() - t2, 2)
        r["passed"] = _passed(item, r)
        results.append(r)
        if progress:
            progress(r)
    return {"k": k, "ks": ks, "results": results, "aggregate": aggregate(results, items, ks)}

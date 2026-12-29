import json

from rag.evaluate import (
    EvalItem,
    citation_check,
    eval_retrieval,
    is_abstention,
    load_dataset,
    numeric_match,
    parse_judge,
    run_eval,
)
from rag.generate import NO_ANSWER
from rag.ingest import ingest
from rag.store import Hit


def _hit(page, text="x"):
    return Hit(f"id{page}", text, {"page": page}, 0.9)


def test_numeric_match_normalises():
    assert numeric_match("-$0.75 per hour", "A loss of −$0.75 an hour [1]")
    assert numeric_match("a loss of $0.75", "median of -0.75 per hour")
    assert numeric_match("22.05% and 49.12%", "22.05% beat; 49.12% beat")
    assert numeric_match("$123,350", "You need $123350.")
    assert not numeric_match("$123,350", "You need $108,350 [1]")
    assert numeric_match("no digits here", "anything") is None


def test_retrieval_hit_and_mrr():
    hits = [_hit(1), _hit(7), _hit(2)]
    r = eval_retrieval([2, 9], hits, [1, 3])
    assert r["hit"] == {1: False, 3: True} and abs(r["rr"] - 1 / 3) < 1e-9
    assert eval_retrieval([5], hits, [3])["rr"] == 0.0


def test_citation_check():
    hits = [_hit(1), _hit(4)]
    assert citation_check("yes [2]", hits, [4])["gold_page_cited"]
    c = citation_check("yes [1][3]", hits, [4])
    assert not c["valid"] and not c["gold_page_cited"]
    assert not citation_check("no citation", hits, [4])["valid"]


def test_abstention_and_judge_parsing():
    assert is_abstention(f" {NO_ANSWER}\n") and not is_abstention("The answer is 5")
    j = parse_judge('ok {"correctness": 0.9, "faithful": true, "reason": "r"} done')
    assert j["correctness"] == 1.0 and j["faithful"]
    bad = parse_judge("garbage")
    assert bad["correctness"] == 0.0 and bad["judge_error"]


def test_load_dataset(tmp_path):
    p = tmp_path / "d.jsonl"
    p.write_text(json.dumps({"id": "q1", "question": "q", "answer": "a", "pages": [2]}) + "\n")
    assert load_dataset(p)[0].pages == [2]
    p.write_text('{"id": "q1"}\n')
    try:
        load_dataset(p)
    except ValueError as e:
        assert "invalid dataset row" in str(e)
    else:
        raise AssertionError("expected ValueError")


class JudgeLLM:
    model = "judge"

    def chat(self, messages):
        return '{"correctness": 1, "faithful": true, "reason": "ok"}'

    def stream(self, messages):
        yield self.chat(messages)


def test_run_eval_end_to_end(tmp_path, store, embedder, llm):
    (tmp_path / "space.txt").write_text("rockets launch satellites into orbit")
    ingest([tmp_path], store, embedder, 500, 50)
    # The loader sets no page for .txt, so gold pages are empty: citation can't hit a page.
    items = [
        EvalItem("a", "rockets orbit", "rockets launch satellites", "A", [], True),
        EvalItem("b", "unrelated", "n/a", "E", [], False),
    ]
    rep = run_eval(items, store, embedder, llm, JudgeLLM(), k=3)
    r = {x["id"]: x for x in rep["results"]}
    assert r["a"]["correctness"] == 1.0 and r["a"]["citation"]["valid"]
    assert not r["a"]["passed"]  # no gold page cited
    assert not r["b"]["passed"]  # FakeLLM answers instead of abstaining
    assert rep["aggregate"]["total"] == {"score": 0, "of": 2}
    assert rep["ks"] == [1, 3]

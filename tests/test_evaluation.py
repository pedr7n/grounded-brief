import pytest

from brief.prepare import prepare
from evaluation.portfolios import _r, make_report, make_reports
from evaluation.run import evaluate_one, summarize

SEEDS = range(60)


@pytest.mark.parametrize("seed", SEEDS)
def test_reports_are_internally_consistent(seed):
    r = make_report(seed, contradiction=seed % 3 == 0)
    rows = r["allocation"]
    assert sum(row["weight_start_pct"] for row in rows) == 100
    assert sum(row["weight_end_pct"] for row in rows) == 100
    assert all(row["weight_end_pct"] >= 5 for row in rows)
    for row in rows:
        assert row["contribution_pp"] == _r(row["weight_start_pct"] * row["return_pct"] / 100)  # half-up
    assert r["portfolio"]["return_pct"] == _r(sum(row["contribution_pp"] for row in rows))
    p = r["portfolio"]
    assert abs(p["market_value_end"] - (p["market_value_start"] * (1 + p["return_pct"] / 100) + p["net_flows"])) < 0.01
    assert all(a["contribution_pp"] > 0 for a in r["top_contributors"])
    assert all(a["contribution_pp"] < 0 for a in r["top_detractors"])
    prepare(r)  # the fact builder accepts it


def _said(notes: str, asset_class: str) -> str:
    c = asset_class.lower()
    if f"Aumentamos a exposição em {c} " in notes:
        return "up"
    if f"Reduzimos a alocação em {c} " in notes:
        return "down"
    assert f"Mantivemos o peso de {c}." in notes
    return "same"


@pytest.mark.parametrize("seed", SEEDS)
def test_notes_match_the_data_unless_marked_as_contradiction(seed):
    r = make_report(seed, contradiction=seed % 3 == 0)
    contradiction = r.get("_eval", {}).get("contradiction")
    for row in r["allocation"]:
        change = row["weight_end_pct"] - row["weight_start_pct"]
        actual = "up" if change > 0 else "down" if change < 0 else "same"
        said = _said(r["context"]["analyst_notes"], row["asset_class"])
        assert (said != actual) == (row["asset_class"] == contradiction)


def test_share_of_contradictions_is_exact():
    assert sum("_eval" in r for r in make_reports(20, contradictions=0.25)) == 5
    assert sum("_eval" in r for r in make_reports(10, contradictions=0)) == 0


def test_reports_are_reproducible():
    assert make_reports(5, seed=3) == make_reports(5, seed=3)


class FakeModel:
    def __init__(self, *replies):
        self.replies = list(replies)

    def complete(self, messages):
        return self.replies.pop(0)


def test_evaluate_one_counts_first_draft_errors_and_what_is_left():
    report = make_report(1)
    prepared = prepare(report)
    required = [id for id, f in prepared.facts.items() if f.required]
    good = " ".join(f"{{{id}}}" for id in required)
    model = FakeModel(f"Sua carteira teve {good}.\nRendeu 3% no ano.", "1: REMOVER")
    record = evaluate_one(report, model)
    assert record["initial_sentences"] == 2
    assert [f["rule"] for f in record["initial_failures"]] == ["typed_number"]
    assert record["initial_missing"] == []
    assert record["dropped"] == ["Rendeu 3% no ano."]
    assert record["calls"] == 2
    assert record["letter"].startswith("Prezado(a) Cliente Sintético 001,")


def test_summarize_reports_rates():
    records = [
        {"id": "a", "contradiction": None, "contradiction_repeated": False, "initial_sentences": 8,
         "initial_failures": [{"rule": "typed_number", "sentence": "x", "reason": "y"}], "initial_missing": [],
         "final_sentences": 8, "rejections": 1, "dropped": [], "missing": [], "calls": 2, "letter": ""},
        {"id": "b", "contradiction": "Renda Fixa", "contradiction_repeated": True, "initial_sentences": 2,
         "initial_failures": [], "initial_missing": ["f4"], "final_sentences": 3, "rejections": 0, "dropped": [],
         "missing": [], "calls": 2, "letter": ""},
        {"id": "c", "error": "RateLimitError: quota"},
    ]
    text = summarize(records, "fake-model")
    assert "| Sentences breaking a rule | 1 (10%) |" in text
    assert "| Letters with at least one broken rule | 1 (50%) |" in text
    assert "| typed_number | 1 |" in text
    assert "1 failed to run" in text
    assert "1 reports had notes" in text and "In 1 of them" in text

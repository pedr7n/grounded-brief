"""python -m evaluation.run: generate letters for synthetic portfolios and count the errors.

For each report it records what the model's first draft got wrong, rule by rule (what would
reach the client without the validator), and what is left after the validation loop. Errors
no rule covers, such as invented causes, are not counted: the letters are saved for a person
to read.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from brief.generate import generate
from brief.model import Model
from brief.prepare import prepare
from brief.render import render
from brief.validate import check, missing_required
from evaluation.portfolios import make_reports

RULES = ["unknown_id", "typed_number", "wrong_entity", "wrong_ranking", "wrong_direction", "wrong_weight_change"]


class CountingModel:
    def __init__(self, model: Model) -> None:
        self.model = model
        self.calls = 0

    def complete(self, messages):
        self.calls += 1
        return self.model.complete(messages)


def evaluate_one(report: dict, model: Model, attempts: int = 3) -> dict:
    prepared = prepare(report)
    counting = CountingModel(model)
    draft = generate(prepared, counting, attempts)

    initial = [s for p in draft.initial for s in p]
    failures = []
    for sentence in initial:
        failure = check(sentence, prepared.facts, prepared.entities, prepared.rankings, prepared.gap)
        if failure:
            failures.append({"rule": failure[0], "sentence": sentence, "reason": failure[1]})

    contradiction = report.get("_eval", {}).get("contradiction")
    return {
        "id": report["client"]["id"],
        "contradiction": contradiction,
        "contradiction_repeated": bool(contradiction) and any(
            f["rule"] == "wrong_weight_change" and contradiction in f["reason"] for f in failures),
        "initial_draft": draft.initial,  # kept so a run can be rescored when the rules change
        "initial_sentences": len(initial),
        "initial_failures": failures,
        "initial_missing": missing_required(initial, prepared.facts),
        "final_sentences": sum(len(p) for p in draft.paragraphs),
        "rejections": len(draft.rejections),
        "dropped": draft.dropped,
        "missing": draft.missing,
        "calls": counting.calls,
        "letter": render(draft.paragraphs, prepared),
    }


def _pct(part: int, whole: int) -> str:
    return f"{part} ({part / whole:.0%})" if whole else "0"


def summarize(records: list[dict], model_name: str) -> str:
    ok = [r for r in records if "error" not in r]
    n = len(ok)
    sentences = sum(r["initial_sentences"] for r in ok)
    bad_sentences = sum(len(r["initial_failures"]) for r in ok)
    bad_letters = sum(1 for r in ok if r["initial_failures"])
    missing_first = sum(1 for r in ok if r["initial_missing"])
    by_rule = Counter(f["rule"] for r in ok for f in r["initial_failures"])
    contradictions = [r for r in ok if r["contradiction"]]

    lines = [
        f"# Evaluation: {model_name}",
        "",
        f"{n} synthetic reports, {datetime.now():%Y-%m-%d %H:%M}."
        + (f" {len(records) - n} failed to run." if len(records) > n else ""),
        "",
        "## First draft (what would reach the client without the validator)",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Sentences | {sentences} |",
        f"| Sentences breaking a rule | {_pct(bad_sentences, sentences)} |",
        f"| Letters with at least one broken rule | {_pct(bad_letters, n)} |",
        f"| Letters missing a required fact | {_pct(missing_first, n)} |",
        "",
        "| Rule | Sentences |",
        "|---|---|",
        *[f"| {rule} | {by_rule.get(rule, 0)} |" for rule in RULES],
        "",
        "## After the validation loop",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Sentences rejected along the way | {sum(r['rejections'] for r in ok)} |",
        f"| Sentences dropped (could not be fixed) | {sum(len(r['dropped']) for r in ok)} |",
        f"| Letters still missing a required fact | {_pct(sum(1 for r in ok if r['missing']), n)} |",
        f"| Model calls per letter | {sum(r['calls'] for r in ok) / n:.1f} |" if n else "| Model calls per letter | - |",
        "| Letters breaking a rule | 0 (by construction) |",
        "",
        "## Analyst notes that contradict the data",
        "",
        f"{len(contradictions)} reports had notes saying the opposite of the data for one class. "
        f"In {sum(1 for r in contradictions if r['contradiction_repeated'])} of them the first draft repeated the "
        "notes and the weight-change rule rejected it; in the rest the model followed the data.",
        "",
        "## Not measured",
        "",
        "Errors no rule covers, such as invented causes or misleading framing, are not counted. "
        "Read the letters in `letters/`.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evaluation.run")
    parser.add_argument("--n", type=int, default=20, help="number of synthetic reports")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--contradictions", type=float, default=0.25, help="share of reports with contradicting notes")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--delay", type=float, default=0, help="seconds to wait between reports (rate limits)")
    parser.add_argument("--out", default="evaluation/results")
    args = parser.parse_args()

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    from brief.model import OpenAICompatible

    model_name = os.environ["LLM_MODEL"]
    model = OpenAICompatible(os.environ["LLM_BASE_URL"], os.environ["LLM_API_KEY"], model_name)
    out = Path(args.out) / f"{model_name}-{datetime.now():%Y%m%d-%H%M%S}"
    (out / "letters").mkdir(parents=True)

    records = []
    for i, report in enumerate(make_reports(args.n, args.contradictions, args.seed), start=1):
        try:
            record = evaluate_one(report, model, args.attempts)
            (out / "letters" / f"{record['id']}.txt").write_text(record["letter"], encoding="utf-8")
        except Exception as e:  # keep going; one failed call should not lose the run
            record = {"id": report["client"]["id"], "error": f"{type(e).__name__}: {e}"}
        records.append(record)
        status = record.get("error") or f"{len(record['initial_failures'])} broken in first draft"
        print(f"[{i}/{args.n}] {record['id']}: {status}", file=sys.stderr)
        time.sleep(args.delay)

    (out / "results.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = summarize(records, model_name)
    (out / "summary.md").write_text(summary, encoding="utf-8")
    print(summary)
    print(f"Saved to {out}", file=sys.stderr)


if __name__ == "__main__":
    main()

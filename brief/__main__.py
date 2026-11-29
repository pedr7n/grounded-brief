"""python -m brief report.json: generate, validate and render one report.

Reads LLM_BASE_URL, LLM_MODEL and LLM_API_KEY from the environment or a .env file.
"""

import argparse
import json
import os
import sys

from brief.generate import generate
from brief.model import OpenAICompatible
from brief.prepare import prepare
from brief.render import render


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m brief")
    parser.add_argument("report", help="quarterly portfolio JSON")
    parser.add_argument("--attempts", type=int, default=3, help="validation rounds before dropping a sentence")
    args = parser.parse_args()

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    with open(args.report, encoding="utf-8") as f:
        prepared = prepare(json.load(f))
    for warning in prepared.warnings:
        print(f"[aviso] {warning}", file=sys.stderr)
    model = OpenAICompatible(os.environ["LLM_BASE_URL"], os.environ["LLM_API_KEY"], os.environ["LLM_MODEL"])
    draft = generate(prepared, model, args.attempts)

    print(render(draft.paragraphs, prepared))
    for r in draft.rejections:
        print(f"[rejeitada, rodada {r.attempt}] {r.sentence}\n    motivo: {r.reason}", file=sys.stderr)
    for s in draft.dropped:
        print(f"[removida] {s}", file=sys.stderr)
    for id in draft.missing:
        fact = prepared.facts[id]
        print(f"[faltando] {{{id}}} {fact.label}: {fact.value}", file=sys.stderr)


if __name__ == "__main__":
    main()

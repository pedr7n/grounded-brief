import json
from pathlib import Path

import pytest

from brief.generate import generate, parse_repairs
from brief.prepare import prepare
from brief.render import render

EXAMPLE = Path(__file__).parent.parent / "examples" / "quarterly_portfolio" / "andrade.json"


class FakeModel:
    """Returns scripted replies in order and records what it was sent."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    def complete(self, messages):
        self.calls.append([dict(m) for m in messages])
        return self.replies.pop(0)


@pytest.fixture
def prepared():
    return prepare(json.loads(EXAMPLE.read_text()))


def test_clean_draft_needs_one_call(prepared):
    model = FakeModel("No {p1}, sua carteira rendeu {f4}.\n\nO patrimônio chegou a {f2}.")
    draft = generate(prepared, model)
    assert draft.paragraphs == [["No {p1}, sua carteira rendeu {f4}."], ["O patrimônio chegou a {f2}."]]
    assert draft.rejections == [] and len(model.calls) == 1


def test_rejected_sentence_is_sent_back_and_replaced(prepared):
    model = FakeModel(
        "No 3º trimestre, sua carteira rendeu {f4}.\nO patrimônio chegou a {f2}.",
        "1: No {p1}, sua carteira rendeu {f4}.",
    )
    draft = generate(prepared, model)
    assert draft.paragraphs == [["No {p1}, sua carteira rendeu {f4}.", "O patrimônio chegou a {f2}."]]
    assert len(draft.rejections) == 1 and draft.rejections[0].attempt == 1
    repair_request = model.calls[1][-1]["content"]
    assert "No 3º trimestre" in repair_request and "Motivo" in repair_request


def test_model_can_remove_a_sentence(prepared):
    model = FakeModel("Sua carteira rendeu {f4}.\nA meta para o próximo ano é {f99}.", "1: REMOVER")
    draft = generate(prepared, model)
    assert draft.paragraphs == [["Sua carteira rendeu {f4}."]]
    assert draft.dropped == ["A meta para o próximo ano é {f99}."]


def test_sentence_still_wrong_after_last_attempt_is_dropped(prepared):
    model = FakeModel("Sua carteira rendeu {f4}.\nRendeu 3% no ano.", "1: Rendeu 3,1% no ano.")
    draft = generate(prepared, model, max_attempts=2)
    assert draft.paragraphs == [["Sua carteira rendeu {f4}."]]
    assert draft.dropped == ["Rendeu 3,1% no ano."]
    assert [r.attempt for r in draft.rejections] == [1, 2]


def test_empty_paragraph_disappears(prepared):
    model = FakeModel("Sua carteira rendeu {f4}.\n\nRendeu 3% no ano.", "1: REMOVER")
    assert generate(prepared, model).paragraphs == [["Sua carteira rendeu {f4}."]]


def test_client_name_is_never_sent_to_the_model(prepared):
    model = FakeModel("Sua carteira rendeu {f4}.")
    generate(prepared, model)
    assert "Andrade" not in json.dumps(model.calls, ensure_ascii=False)


def test_markup_around_citations_is_stripped(prepared):
    model = FakeModel('No `{p1}`, sua carteira rendeu **{f4}**, abaixo do "{a1}".')
    assert generate(prepared, model).paragraphs == [["No {p1}, sua carteira rendeu {f4}, abaixo do {a1}."]]


def test_parse_repairs_tolerates_formats():
    assert parse_repairs("1: Uma.\n2. Duas.\n`3: Três.`\nlixo") == {1: "Uma.", 2: "Duas.", 3: "Três."}


def test_render_fills_values_and_adds_salutation(prepared):
    text = render([["No {p1}, sua carteira rendeu {f4}, abaixo do {a1}."]], prepared)
    assert text == "Prezada Família Andrade,\n\nNo 3º trimestre de 2026, sua carteira rendeu +2,85%, abaixo do CDI.\n"


def test_render_avoids_double_period_after_points(prepared):
    assert render([["A renda fixa contribuiu com {f15}."]], prepared).endswith("+1,44 p.p.\n")


def test_render_refuses_unknown_ids(prepared):
    with pytest.raises(ValueError, match="f99"):
        render([["Valor {f99}."]], prepared)

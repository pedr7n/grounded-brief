import json
from dataclasses import replace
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
def full():
    """The Andrade example as prepare() builds it, with required facts."""
    return prepare(json.loads(EXAMPLE.read_text()))


@pytest.fixture
def prepared(full):
    """Same facts with nothing required, for tests about other parts of the loop."""
    return replace(full, facts={id: replace(f, required=False) for id, f in full.facts.items()})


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


# Required facts. In the Andrade example: f4, f5 (quarter returns), f8, f9 (year returns), a5, a6 (detractors).
COMPLETE = "Sua carteira rendeu {f4}, contra {f5} do {a1}. No ano, {f8} contra {f9}.\n\nOs destaques negativos foram o {a5} e o {a6}."


def test_required_facts_are_marked_in_the_prompt(full):
    model = FakeModel(COMPLETE)
    generate(full, model)
    facts_message = model.calls[0][1]["content"]
    assert "{f4} Retorno da carteira no período: +2,85% [carteira] (obrigatório)" in facts_message
    assert "{f6} Diferença da carteira para o benchmark no período: -0,45 p.p. [carteira]\n" in facts_message


def test_complete_draft_needs_one_call(full):
    model = FakeModel(COMPLETE)
    draft = generate(full, model)
    assert len(model.calls) == 1 and draft.missing == []


def test_missing_required_facts_are_asked_for_and_placed_in_their_paragraph(full):
    model = FakeModel(
        "Sua carteira rendeu {f4}, contra {f5} do {a1}. No ano, {f8} contra {f9}.\n\nO patrimônio chegou a {f2}.",
        "2: O {a5} teve contribuição de {f31}.\n2: O {a6} teve contribuição de {f32}.",
    )
    draft = generate(full, model)
    request = model.calls[1][-1]["content"]
    assert "{a5} Ativo com contribuição negativa: ETF S&P 500" in request
    assert "2. O patrimônio chegou a {f2}." in request
    assert draft.paragraphs[1] == ["O patrimônio chegou a {f2}.", "O {a5} teve contribuição de {f31}.",
                                   "O {a6} teve contribuição de {f32}."]
    assert draft.missing == []


def test_added_sentences_are_validated_too(full):
    model = FakeModel(
        "Sua carteira rendeu {f4}, contra {f5} do {a1}. No ano, {f8} contra {f9}.",
        "1: O ETF S&P 500 e o {a6} tiveram contribuição negativa.",  # types the name: rejected
        "1: Os destaques negativos foram o {a5} e o {a6}.",
    )
    draft = generate(full, model)
    assert draft.rejections[0].sentence == "O ETF S&P 500 e o {a6} tiveram contribuição negativa."
    assert draft.paragraphs == [["Sua carteira rendeu {f4}, contra {f5} do {a1}. No ano, {f8} contra {f9}.",
                                 "Os destaques negativos foram o {a5} e o {a6}."]]
    assert draft.missing == []


def test_sentence_for_unknown_paragraph_becomes_a_new_paragraph(full):
    model = FakeModel("Sua carteira rendeu {f4}, contra {f5} do {a1}. No ano, {f8} contra {f9}.",
                      "7: Os destaques negativos foram o {a5} e o {a6}.")
    draft = generate(full, model)
    assert draft.paragraphs[-1] == ["Os destaques negativos foram o {a5} e o {a6}."]


def test_still_missing_after_last_attempt_is_reported(full):
    model = FakeModel("Sua carteira rendeu {f4}.", "1: Nada a acrescentar.", "1: Ainda nada.")
    draft = generate(full, model, max_attempts=3)
    assert draft.missing == ["f5", "f8", "f9", "a5", "a6"]
    assert draft.paragraphs[0][0] == "Sua carteira rendeu {f4}."


def test_dropping_a_sentence_can_make_a_required_fact_missing(full):
    model = FakeModel("Sua carteira rendeu {f4}, contra {f5} do {a1}. No ano, {f8} contra {f9}.\nO {a5} e o {a6} caíram 3%.",
                      "1: REMOVER", "1: Nada.")
    draft = generate(full, model, max_attempts=3)
    assert draft.dropped == ["O {a5} e o {a6} caíram 3%."]
    assert draft.missing == ["a5", "a6"]


def test_notes_and_profile_are_sent_as_context(prepared):
    model = FakeModel("Sua carteira rendeu {f4}.")
    generate(prepared, model)
    facts_message = model.calls[0][1]["content"]
    assert "Notas do analista (contexto, não são fatos):\nAumentamos a exposição" in facts_message
    assert "Perfil do cliente (para o tom e a ênfase, não mencione):\nFamília com perfil moderado" in facts_message


def test_client_name_in_the_notes_never_reaches_the_model(prepared):
    data = json.loads(EXAMPLE.read_text())
    data["context"]["analyst_notes"] = "A Família Andrade pediu menos risco."
    full = prepare(data)
    plain = replace(full, facts={id: replace(f, required=False) for id, f in full.facts.items()})
    model = FakeModel("Sua carteira rendeu {f4}.")
    generate(plain, model)
    assert "Andrade" not in json.dumps(model.calls, ensure_ascii=False)

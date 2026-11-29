import json
from dataclasses import replace
from pathlib import Path

import pytest

from brief.prepare import Config, prepare
from brief.validate import validate

EXAMPLES = Path(__file__).parent.parent / "examples" / "quarterly_portfolio"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / f"{name}.json").read_text())


def by_label(prepared, label: str):
    matches = [f for f in prepared.facts.values() if f.label == label]
    assert len(matches) == 1, label
    return matches[0]


@pytest.fixture
def andrade():
    return prepare(load("andrade"))


@pytest.fixture
def souza():
    return prepare(load("souza"))


def test_ids_are_unique_and_match_the_key(andrade):
    assert all(id == fact.id for id, fact in andrade.facts.items())


def test_portfolio_facts(andrade):
    assert by_label(andrade, "Período do relatório").value == "3º trimestre de 2026"
    assert by_label(andrade, "Retorno da carteira no período").value == "+2,85%"
    assert by_label(andrade, "Patrimônio no fim do período").value == "R$ 48.045.200,00"


def test_derived_facts_are_computed_and_traced(andrade):
    diff = by_label(andrade, "Diferença da carteira para o benchmark no período")
    assert diff.value == "-0,45 p.p."
    assert "−" in diff.source
    assert by_label(andrade, "Retorno da carteira como percentual do benchmark no período").value == "86,4%"


def test_withdrawal_direction_goes_in_the_label(andrade, souza):
    assert by_label(andrade, "Resgates líquidos no período").value == "R$ 500.000,00"
    assert by_label(souza, "Aportes líquidos no período").value == "R$ 300.000,00"


def test_no_percent_of_benchmark_when_benchmark_is_not_positive():
    data = load("andrade")
    data["portfolio"]["benchmark"]["return_pct"] = -0.5
    labels = [f.label for f in prepare(data).facts.values()]
    assert "Retorno da carteira como percentual do benchmark no período" not in labels


def test_class_facts_belong_to_their_class(andrade):
    assert by_label(andrade, "Contribuição de Renda Fixa para o retorno da carteira").entity == "Renda Fixa"


def test_allocation_is_ordered_by_contribution(andrade):
    classes = [f.label for f in andrade.facts.values()
               if f.label.startswith("Contribuição de ") and f.source.startswith("allocation")]
    assert classes[0] == "Contribuição de Renda Fixa para o retorno da carteira"
    assert classes[-1] == "Contribuição de Internacional para o retorno da carteira"


def test_asset_names_are_cited_and_linked_to_their_contribution(andrade):
    asset = next(f for f in andrade.facts.values() if f.value == "ETF S&P 500")
    assert asset.id.startswith("a") and asset.entity == "Internacional"
    assert by_label(andrade, f"Contribuição de {asset.id} para o retorno da carteira").value == "-0,12 p.p."


def test_detractor_floor_filters():
    names = lambda p: [f.value for f in p.facts.values() if f.label == "Ativo com contribuição negativa"]
    data = load("andrade")
    assert names(prepare(data)) == ["ETF S&P 500", "Fundo Macro Alfa"]
    assert names(prepare(data, replace(Config(), detractor_floor_pp=-0.10))) == ["ETF S&P 500"]
    assert names(prepare(data, replace(Config(), top_detractors=1))) == ["ETF S&P 500"]


def test_no_detractors_means_no_detractor_facts(souza):
    assert not any(f.label == "Ativo com contribuição negativa" for f in souza.facts.values())


def test_client_name_never_becomes_a_fact(andrade):
    for fact in andrade.facts.values():
        assert "Andrade" not in fact.value and "Andrade" not in fact.label
    assert andrade.salutation == "Prezada Família Andrade"


def test_entities_are_the_allocation_classes_with_aliases(souza):
    assert souza.entities == {"Renda Fixa": ["RF"], "Multimercado": ["multimercados"], "Internacional": ["exterior"]}


def test_rejects_unknown_schema_version():
    data = load("andrade")
    data["schema_version"] = "9.9"
    with pytest.raises(ValueError, match="schema_version"):
        prepare(data)


def test_expected_sentences_pass_the_validator(andrade):
    # The Andrade target text, as the model would write it with these facts.
    sentences = [
        "No {p1}, sua carteira rendeu {f4}, abaixo do {a1}, que rendeu {f5} no período.",
        "No ano, a carteira acumula {f8}, contra {f9} do {a1}.",
        "O patrimônio passou de {f1} para {f2}, já considerando resgates líquidos de {f3}.",
        "A renda fixa foi a maior contribuição para o resultado, com {f15}, seguida pela renda variável, com {f19}.",
        "A parcela internacional teve a menor contribuição, com {f27}.",
        "Entre os ativos, o {a2} foi o principal destaque, com contribuição de {f28}.",
        "Do lado negativo, o {a5} teve contribuição de {f31}.",
        "Na alocação, a renda variável subiu de {f16} para {f17} da carteira, enquanto a renda fixa passou de {f12} para {f13}.",
    ]
    for s in sentences:
        assert validate(s, andrade.facts, andrade.entities, andrade.rankings, andrade.gap) is None, s


def test_validator_catches_a_class_mixup(andrade):
    assert validate("A renda variável contribuiu com {f15}.", andrade.facts, andrade.entities) is not None


def test_required_facts(andrade, souza):
    required = lambda p: [f.value for f in p.facts.values() if f.required]
    assert required(andrade) == ["+2,85%", "+3,30%", "+9,10%", "+10,20%", "ETF S&P 500", "Fundo Macro Alfa"]
    assert required(souza) == ["+3,62%", "+3,30%", "+10,85%", "+10,20%"]


def test_rankings_come_from_the_allocation(andrade):
    assert andrade.rankings.values["contribution"]["Renda Fixa"] == 1.44
    assert andrade.rankings.values["return"]["Renda Variável"] == 4.50


def test_validator_catches_the_ambiguous_highlight(andrade):
    # Seen in a real run: Renda Variável had the highest return, but Renda Fixa contributed most.
    sentence = "A Renda Variável foi o destaque positivo do trimestre com valorização de {f18}."
    assert "Ambiguous" in validate(sentence, andrade.facts, andrade.entities, andrade.rankings)


def test_benchmark_gap(andrade, souza):
    assert (andrade.gap.name, andrade.gap.quarter, andrade.gap.year) == ("CDI", -0.45, -1.10)
    assert souza.gap.quarter == 0.32 and souza.gap.year == 0.65


def test_context_is_read(andrade):
    assert andrade.notes.startswith("Aumentamos a exposição em renda variável")
    assert "perfil moderado" in andrade.profile
    assert andrade.warnings == []


def test_context_is_optional():
    data = load("andrade")
    del data["context"]
    prepared = prepare(data)
    assert (prepared.notes, prepared.profile, prepared.warnings) == ("", "", [])


def test_client_name_is_removed_from_the_context():
    data = load("andrade")
    data["context"]["analyst_notes"] = "A família andrade pediu menos risco."
    prepared = prepare(data)
    assert prepared.notes == "A o cliente pediu menos risco."
    assert any("replaced" in w for w in prepared.warnings)


def test_surname_alone_is_flagged():
    data = load("souza")
    data["context"]["client_profile"] = "O Sr. Souza prefere tom formal."
    assert any("'Souza'" in w for w in prepare(data).warnings)


def test_numbers_in_the_context_are_flagged():
    data = load("andrade")
    data["context"]["analyst_notes"] = "Reduzimos renda variável em 5%."
    assert any("numbers" in w for w in prepare(data).warnings)


def test_weight_changes_are_ranked(andrade):
    changes = andrade.rankings.values["weight_change"]
    assert changes == {"Renda Fixa": -1.0, "Multimercado": -1.0, "Renda Variável": 2.0, "Internacional": 0.0}


def test_validator_catches_notes_that_contradict_the_data(andrade):
    # If the notes said "reduzimos renda variável", the model would repeat it; the data says it went up.
    sentence = "Reduzimos a exposição em renda variável para proteger o patrimônio."
    assert "went up" in validate(sentence, andrade.facts, andrade.entities, andrade.rankings, andrade.gap)

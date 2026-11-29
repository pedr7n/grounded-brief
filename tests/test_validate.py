import pytest

from brief.facts import Fact, Rankings
from brief.validate import (cited_ids, missing_required, named_entities, typed_number, unknown_id,
                            validate, wrong_entity, wrong_ranking)

FACTS = {
    "f1": Fact("f1", "Group revenue", "€412.6 m", None),
    "f3": Fact("f3", "Retail sales", "€268.0 m", "Retail"),
    "f5": Fact("f5", "Retail gross margin", "38.4%", "Retail"),
    "f7": Fact("f7", "Wholesale volume change", "0.0%", "Wholesale"),
}
ENTITIES = {"Retail": [], "Wholesale": []}

# A Brazilian portfolio, with asset names and the period as citable values.
CARTEIRA = {
    "f1": Fact("f1", "Retorno da carteira", "+2,85%", None),
    "f2": Fact("f2", "Contribuição Renda Fixa", "+1,44 p.p.", "Renda Fixa"),
    "f3": Fact("f3", "Contribuição Renda Variável", "+0,90 p.p.", "Renda Variável"),
    "f4": Fact("f4", "Contribuição Tesouro IPCA+ 2035", "+0,52 p.p.", "Renda Fixa"),
    "a1": Fact("a1", "Ativo", "Tesouro IPCA+ 2035", "Renda Fixa"),
    "p1": Fact("p1", "Período", "3º trimestre de 2026", None),
}
CLASSES = {"Renda Fixa": ["RF"], "Renda Variável": ["RV"], "Multimercado": []}


def test_cited_ids_in_order():
    assert cited_ids("Revenue was {f1}, retail {f3}.") == ["f1", "f3"]


def test_cited_ids_include_assets_and_periods():
    assert cited_ids("No {p1}, o {a1} contribuiu com {f4}.") == ["p1", "a1", "f4"]


# Rule 1 — unknown id
def test_unknown_id_rejects_missing_fact():
    assert unknown_id("Guidance raised to {f12}.", FACTS) is not None


def test_unknown_id_reason_names_the_id():
    assert "f12" in unknown_id("Guidance raised to {f12}.", FACTS)


def test_unknown_id_accepts_known_facts():
    assert unknown_id("Revenue was {f1}, retail {f3}.", FACTS) is None


def test_unknown_id_rejects_missing_asset():
    assert unknown_id("O {a9} se destacou.", CARTEIRA) is not None


# Rule 2 — typed number
def test_typed_number_rejects_digit_in_text():
    assert typed_number("Net debt fell roughly 9% to {f1}.") is not None


def test_typed_number_ignores_digits_inside_citations():
    assert typed_number("Revenue was {f1} and retail {f3}.") is None


def test_typed_number_rejects_asset_name_typed_out():
    assert typed_number("O Tesouro IPCA+ 2035 contribuiu com {f4}.") is not None


@pytest.mark.parametrize("sentence", [
    "Sua carteira rendeu cinco por cento.",
    "A renda fixa ocupa metade da carteira.",
    "Rendeu {f1}, o dobro do ano passado.",
    "Foram resgatados dois milhões.",
    "No terceiro trimestre, sua carteira rendeu {f1}.",
    "Subiu um ponto em relação ao {a1}.",
    "Os três maiores ativos somaram {f4}.",
])
def test_typed_number_rejects_numbers_in_words(sentence):
    assert typed_number(sentence) is not None


@pytest.mark.parametrize("sentence", [
    "Uma classe se destacou, com {f2}.",  # "uma" as an article
    "Em segundo lugar ficou a renda variável.",
    "O {a1} teve um trimestre positivo.",
])
def test_typed_number_accepts_words_that_are_not_numbers(sentence):
    assert typed_number(sentence) is None


def test_typed_number_accepts_cited_asset_and_period():
    assert typed_number("No {p1}, o {a1} contribuiu com {f4}.") is None


# Rule 3 — wrong entity
def test_wrong_entity_rejects_other_entitys_fact():
    assert wrong_entity("Wholesale margin improved to {f5}.", FACTS, ENTITIES) is not None


def test_wrong_entity_accepts_matching_entity():
    assert wrong_entity("Wholesale volumes were flat at {f7}.", FACTS, ENTITIES) is None


def test_wrong_entity_accepts_whole_portfolio_facts():
    assert wrong_entity("Retail grew while group revenue reached {f1}.", FACTS, ENTITIES) is None


def test_named_entities_ignore_case_and_accents():
    assert named_entities("A renda variavel subiu.", CLASSES) == {"Renda Variável"}


def test_named_entities_match_aliases_as_whole_words():
    assert named_entities("A RF rendeu mais.", CLASSES) == {"Renda Fixa"}
    assert named_entities("Abriu o FRF.", CLASSES) == set()


def test_wrong_entity_rejects_asset_from_other_class():
    assert wrong_entity("Na renda variável, o destaque foi o {a1}.", CARTEIRA, CLASSES) is not None


def test_wrong_entity_accepts_sentence_naming_two_entities():
    sentence = "A renda fixa contribuiu com {f2}, seguida pela renda variável, com {f3}."
    assert wrong_entity(sentence, CARTEIRA, CLASSES) is None


# All rules together
@pytest.mark.parametrize(
    "sentence, passes",
    [
        ("Group revenue reached {f1}.", True),
        ("Retail drove the growth, with sales of {f3}.", True),
        ("Wholesale margin improved to {f5}.", False),
        ("Net debt fell roughly 9% to {f1}.", False),
        ("Guidance raised to {f12}.", False),
    ],
)
def test_validate(sentence, passes):
    assert (validate(sentence, FACTS, ENTITIES) is None) == passes


@pytest.mark.parametrize(
    "sentence, passes",
    [
        ("No {p1}, sua carteira rendeu {f1}.", True),
        ("Entre os ativos, o {a1} foi o principal destaque, com {f4}.", True),
        ("A renda fixa foi a maior contribuição, com {f2}.", True),
        ("No 3º trimestre, sua carteira rendeu {f1}.", False),
        ("A renda variável contribuiu com {f2}.", False),
        ("O multimercado contribuiu com {f5}.", False),
    ],
)
def test_validate_portfolio(sentence, passes):
    assert (validate(sentence, CARTEIRA, CLASSES) is None) == passes


# Document rule — required facts
REQUIRED = {
    "f1": Fact("f1", "Retorno", "+2,85%", None, required=True),
    "f2": Fact("f2", "Patrimônio", "R$ 1,00", None),
    "a1": Fact("a1", "Detrator", "Fundo X", "Multimercado", required=True),
}


def test_missing_required_lists_uncited_required_facts():
    assert missing_required(["O patrimônio chegou a {f2}."], REQUIRED) == ["f1", "a1"]


def test_missing_required_looks_across_sentences():
    assert missing_required(["Rendeu {f1}.", "O {a1} caiu."], REQUIRED) == []


# Rule 4 — ranking claims. Renda Fixa contributed most; Renda Variável had the highest return.
RANKINGS = Rankings({
    "contribution": {"Renda Fixa": 1.44, "Renda Variável": 0.90, "Multimercado": 0.42},
    "return": {"Renda Fixa": 3.20, "Renda Variável": 4.50, "Multimercado": 2.10},
})


def ranking(sentence: str) -> str | None:
    return wrong_ranking(sentence, CARTEIRA, CLASSES, RANKINGS)


@pytest.mark.parametrize("sentence", [
    "A renda fixa foi a maior contribuição para o resultado, com {f2}.",
    "A renda fixa respondeu pela maior parte do resultado.",
    "A renda variável teve o maior retorno do trimestre, com {f3}.",
    "O multimercado teve a menor contribuição.",
    "A renda fixa foi a maior contribuição, seguida pela renda variável, com {f3}.",
    "Na renda fixa, o {a1} foi o principal destaque.",  # about the asset, not the class
    "A renda variável subiu no trimestre.",  # no claim
])
def test_wrong_ranking_accepts_true_claims(sentence):
    assert ranking(sentence) is None


@pytest.mark.parametrize("sentence", [
    "A renda variável foi a maior contribuição, com {f3}.",
    "A renda variável puxou o resultado.",
    "A renda fixa teve o maior retorno do trimestre.",
    "A renda variável teve a menor contribuição.",
])
def test_wrong_ranking_rejects_false_claims(sentence):
    assert ranking(sentence) is not None


def test_ambiguous_claim_must_hold_for_both_measures():
    reason = ranking("A renda variável foi o destaque positivo do trimestre, com {f3}.")
    assert "Ambiguous" in reason and "return" in reason and "contribution" in reason


def test_ambiguous_claim_true_for_both_passes():
    both = Rankings({"contribution": {"Renda Fixa": 2.0, "Multimercado": 0.5},
                     "return": {"Renda Fixa": 3.7, "Multimercado": 3.4}})
    assert wrong_ranking("A renda fixa liderou a valorização.", CARTEIRA, CLASSES, both) is None


def test_qualifier_settles_an_ambiguous_claim():
    assert ranking("Em termos de retorno, a renda variável liderou os ganhos.") is None
    assert ranking("Em contribuição, a renda fixa foi o principal destaque.") is None
    assert ranking("Em termos de contribuição, a renda variável liderou.") is not None


def test_ambiguous_claim_true_for_neither():
    assert "neither" in ranking("O multimercado teve o melhor desempenho.")


def test_wrong_ranking_skipped_without_rankings():
    assert wrong_ranking("A renda variável puxou o resultado.", CARTEIRA, CLASSES, None) is None


def test_validate_runs_the_ranking_rule():
    assert validate("A renda variável puxou o resultado.", CARTEIRA, CLASSES, RANKINGS) is not None


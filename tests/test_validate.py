from brief.facts import Fact
from brief.validate import cited_ids, typed_number, unknown_id

FACTS = {
    "f1": Fact("f1", "Group revenue", "€412.6 m", "Group"),
    "f3": Fact("f3", "Retail sales", "€268.0 m", "Retail"),
    "f5": Fact("f5", "Retail gross margin", "38.4%", "Retail"),
    "f7": Fact("f7", "Wholesale volume change", "0.0%", "Wholesale"),
}
ENTITIES = ["Retail", "Wholesale"]


def test_cited_ids_in_order():
    assert cited_ids("Revenue was {f1}, retail {f3}.") == ["f1", "f3"]


# Rule 1 — unknown id
def test_unknown_id_rejects_missing_fact():
    assert unknown_id("Guidance raised to {f12}.", FACTS) is not None


def test_unknown_id_reason_names_the_id():
    assert "f12" in unknown_id("Guidance raised to {f12}.", FACTS)


def test_unknown_id_accepts_known_facts():
    assert unknown_id("Revenue was {f1}, retail {f3}.", FACTS) is None


# Rule 2 — typed number
def test_typed_number_rejects_digit_in_text():
    assert typed_number("Net debt fell roughly 9% to {f1}.") is not None


def test_typed_number_ignores_digits_inside_citations():
    assert typed_number("Revenue was {f1} and retail {f3}.") is None

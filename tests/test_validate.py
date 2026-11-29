from brief.facts import Fact
from brief.validate import cited_ids

FACTS = {
    "f1": Fact("f1", "Group revenue", "€412.6 m", "Group"),
    "f3": Fact("f3", "Retail sales", "€268.0 m", "Retail"),
    "f5": Fact("f5", "Retail gross margin", "38.4%", "Retail"),
    "f7": Fact("f7", "Wholesale volume change", "0.0%", "Wholesale"),
}
ENTITIES = ["Retail", "Wholesale"]


def test_cited_ids_in_order():
    assert cited_ids("Revenue was {f1}, retail {f3}.") == ["f1", "f3"]

import re

from brief.facts import Fact

CITATION = re.compile(r"\{(f\d+)\}")


def cited_ids(sentence: str) -> list[str]:
    """Return the fact ids a sentence cites, in order: "{f1} and {f3}" -> ["f1", "f3"]."""
    return CITATION.findall(sentence)


def unknown_id(sentence: str, facts: dict[str, Fact]) -> str | None:
    for id in cited_ids(sentence):
        if id not in facts:
            return f"Cited {id}, which is not in facts."
    return None
    

def typed_number(sentence: str) -> str | None:
    rest = CITATION.sub("", sentence)
    if re.search(r"\d", rest):
        return "Types a number the facts do not supply."

    return None

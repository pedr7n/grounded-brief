import re

from brief.facts import Fact

CITATION = re.compile(r"\{(f\d+)\}")


def cited_ids(sentence: str) -> list[str]:
    """Return the fact ids a sentence cites, in order: "{f1} and {f3}" -> ["f1", "f3"]."""
    return CITATION.findall(sentence)

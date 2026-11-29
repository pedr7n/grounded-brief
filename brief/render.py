"""Fill citations with the real values and add the salutation."""

from brief.prepare import Prepared
from brief.validate import CITATION


def fill(sentence: str, prepared: Prepared) -> str:
    def value(match) -> str:
        id = match.group(1)
        if id not in prepared.facts:
            raise ValueError(f"Cannot render {id}: not in facts. Validate before rendering.")
        return prepared.facts[id].value

    filled = CITATION.sub(value, sentence)
    # A value ending in "p.p." at the end of a sentence would leave "p.p.." behind.
    return filled.replace("p.p..", "p.p.")


def render(paragraphs: list[list[str]], prepared: Prepared) -> str:
    body = "\n\n".join(" ".join(fill(s, prepared) for s in p) for p in paragraphs)
    return f"{prepared.salutation},\n\n{body}\n"

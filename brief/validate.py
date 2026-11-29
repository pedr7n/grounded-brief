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


def wrong_entity(sentence: str, facts: dict[str, Fact], entities: list[str]) -> str | None:
    named = None
    for entity in entities:
        if entity in sentence:
            named = entity
    if named is None:
        return None
    for id in cited_ids(sentence):
        fact_entity = facts[id].entity
        if fact_entity != "Group" and fact_entity != named:
            return f"Says {named} but {id} is a {fact_entity} fact"
    return None


def validate(sentence: str, facts: dict[str, Fact], entities: list[str]) -> str | None:
    """Run the rules in order and return the first rejection reason, or None if the sentence passes."""
    reason = unknown_id(sentence, facts)
    if reason is not None:
        return reason
    
    reason = typed_number(sentence)
    if reason is not None:
        return reason

    reason = wrong_entity(sentence, facts, entities)
    if reason is not None:
        return reason

    
    return None

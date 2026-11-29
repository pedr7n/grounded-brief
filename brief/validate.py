import re
import unicodedata

from brief.facts import Fact

CITATION = re.compile(r"\{([fap]\d+)\}")


def cited_ids(sentence: str) -> list[str]:
    """Return the ids a sentence cites, in order: "{f1} and {a3}" -> ["f1", "a3"]."""
    return CITATION.findall(sentence)


def normalize(text: str) -> str:
    """Lowercase and strip accents, so "Renda Variável" matches "renda variavel"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def named_entities(sentence: str, entities: dict[str, list[str]]) -> set[str]:
    """Return the entities a sentence names, by their name or any alias, outside citations."""
    text = normalize(CITATION.sub(" ", sentence))
    named = set()
    for entity, aliases in entities.items():
        for name in [entity, *aliases]:
            if re.search(rf"\b{re.escape(normalize(name))}\b", text):
                named.add(entity)
                break
    return named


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


def wrong_entity(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]]) -> str | None:
    named = named_entities(sentence, entities)
    if not named:
        return None
    for id in cited_ids(sentence):
        fact_entity = facts[id].entity
        if fact_entity is not None and fact_entity not in named:
            return f"Says {' and '.join(sorted(named))} but {id} is a {fact_entity} fact"
    return None


def missing_required(sentences: list[str], facts: dict[str, Fact]) -> list[str]:
    """Return the ids of required facts that no sentence cites, in fact order.

    Unlike the other rules this one looks at the whole text: leaving something out is not
    a property of any single sentence.
    """
    cited = {id for sentence in sentences for id in cited_ids(sentence)}
    return [id for id, fact in facts.items() if fact.required and id not in cited]


def validate(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]]) -> str | None:
    """Run the rules in order and return the first rejection reason, or None if the sentence passes.

    entities maps each entity name to its aliases, e.g. {"Renda Fixa": ["RF"]}.
    """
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

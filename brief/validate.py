import re
import unicodedata

from brief.facts import Fact, Rankings

CITATION = re.compile(r"\{([fap]\d+)\}")


def cited_ids(sentence: str) -> list[str]:
    """Return the ids a sentence cites, in order: "{f1} and {a3}" -> ["f1", "a3"]."""
    return CITATION.findall(sentence)


def normalize(text: str) -> str:
    """Lowercase and strip accents, so "Renda Variável" matches "renda variavel"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _text(sentence: str) -> str:
    """The sentence as the entity and claim rules read it: citations blanked, normalized."""
    return normalize(CITATION.sub(" ", sentence))


def entity_mentions(text: str, entities: dict[str, list[str]]) -> list[tuple[str, int]]:
    """Return (entity, position) for every mention of an entity, by name or alias, in normalized text."""
    mentions = []
    for entity, aliases in entities.items():
        for name in [entity, *aliases]:
            for match in re.finditer(rf"\b{re.escape(normalize(name))}\b", text):
                mentions.append((entity, match.start()))
    return mentions


def named_entities(sentence: str, entities: dict[str, list[str]]) -> set[str]:
    """Return the entities a sentence names, by their name or any alias, outside citations."""
    return {entity for entity, _ in entity_mentions(_text(sentence), entities)}


def unknown_id(sentence: str, facts: dict[str, Fact]) -> str | None:
    for id in cited_ids(sentence):
        if id not in facts:
            return f"Cited {id}, which is not in facts."
    return None


# Numbers written as words. "um/uma" only counts before a unit, since it is also the article.
NUMBER_WORDS = re.compile(
    r"\b(dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze"
    r"|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta"
    r"|noventa|cem|cento|duzent[oa]s|trezent[oa]s|quatrocent[oa]s|quinhent[oa]s|seiscent[oa]s"
    r"|setecent[oa]s|oitocent[oa]s|novecent[oa]s|mil|milhao|milhoes|bilhao|bilhoes"
    r"|metade|dobro|triplo|terco|por cento)\b"
    r"|\b(um|uma) (ponto|mil|milhao|bilhao|quarto|quinto|decimo)\b"
    r"|\b(primeiro|segundo|terceiro|quarto) (trimestre|semestre)\b"
)


def typed_number(sentence: str) -> str | None:
    rest = CITATION.sub("", sentence)
    if re.search(r"\d", rest):
        return "Types a number the facts do not supply."
    if NUMBER_WORDS.search(normalize(rest)):
        return "Writes a number in words; cite the fact instead."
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


# Claims that an entity is first or last, the side they claim, and the measures they can mean.
# Phrases are matched on normalized text (lowercase, no accents). Ambiguous words ("liderou",
# "destaque positivo") can mean return or contribution, so they must hold for both.
CLAIMS = [
    (re.compile(r"maior(es)? contribuic|mais contribuiu|puxou|principal (fonte|motor|responsavel)"
                r"|maior parte do (resultado|retorno|ganho)"), "top", ("contribution",)),
    (re.compile(r"maior (retorno|rentabilidade|valorizacao|alta|rendimento)|rendeu mais|mais rentavel"
                r"|melhor retorno"), "top", ("return",)),
    (re.compile(r"lider|destaque positivo|principal destaque|maior destaque|melhor (desempenho|resultado)"),
     "top", ("contribution", "return")),
    (re.compile(r"menor(es)? contribuic|menos contribuiu"), "bottom", ("contribution",)),
    (re.compile(r"menor (retorno|rentabilidade|valorizacao|rendimento)|rendeu menos|pior retorno"),
     "bottom", ("return",)),
    (re.compile(r"pior (desempenho|resultado)"), "bottom", ("contribution", "return")),
]
SIDE = {"top": "highest", "bottom": "lowest"}
# "Em termos de retorno, a renda variável liderou" says which measure an ambiguous word means.
QUALIFIERS = {
    "return": re.compile(r"\bem (termos de )?(retorno|rentabilidade)"),
    "contribution": re.compile(r"\bem (termos de )?contribuic"),
}


def wrong_ranking(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]],
                  rankings: Rankings | None) -> str | None:
    """Reject "X had the largest contribution" when X does not.

    The claim is taken to be about the entity named closest to it. A sentence that cites an
    asset is skipped: "na renda fixa, o {a2} foi o principal destaque" is about the asset.
    """
    if rankings is None:
        return None
    if any(id.startswith("a") and facts[id].entity is not None for id in cited_ids(sentence)):
        return None
    text = _text(sentence)
    mentions = entity_mentions(text, entities)
    if not mentions:
        return None
    qualified = [m for m, pattern in QUALIFIERS.items() if pattern.search(text)]
    for pattern, side, measures in CLAIMS:
        if len(measures) > 1 and len(qualified) == 1:
            measures = tuple(qualified)
        for claim in pattern.finditer(text):
            entity = min(mentions, key=lambda m: abs(m[1] - claim.start()))[0]
            holds = [m for m in measures if rankings.is_extreme(m, entity, side)]
            if len(holds) == len(measures):
                continue
            if len(measures) == 1:
                return f"Says {entity} has the {SIDE[side]} {measures[0]}, but it does not."
            if holds:
                fails = next(m for m in measures if m not in holds)
                return (f"Ambiguous claim about {entity}: it has the {SIDE[side]} {holds[0]} but not the "
                        f"{SIDE[side]} {fails}. Say which one you mean.")
            return f"Says {entity} was {SIDE[side]}, but it has neither the {SIDE[side]} return nor contribution."
    return None


def missing_required(sentences: list[str], facts: dict[str, Fact]) -> list[str]:
    """Return the ids of required facts that no sentence cites, in fact order.

    Unlike the other rules this one looks at the whole text: leaving something out is not
    a property of any single sentence.
    """
    cited = {id for sentence in sentences for id in cited_ids(sentence)}
    return [id for id, fact in facts.items() if fact.required and id not in cited]


def validate(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]],
             rankings: Rankings | None = None) -> str | None:
    """Run the rules in order and return the first rejection reason, or None if the sentence passes.

    entities maps each entity name to its aliases, e.g. {"Renda Fixa": ["RF"]}. Without
    rankings the ranking rule is skipped.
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

    reason = wrong_ranking(sentence, facts, entities, rankings)
    if reason is not None:
        return reason

    return None

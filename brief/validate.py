import re
import unicodedata

from brief.facts import BenchmarkGap, Fact, Rankings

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


# "nessa classe", "deste segmento": a class named in an earlier sentence. Rules read one sentence
# at a time, so they cannot tell which class it is; the model is asked to name it instead.
VAGUE_CLASS = re.compile(r"\b(n|d)?(ess|est)[ae]s? (classes?|segmentos?)\b")


def wrong_entity(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]]) -> str | None:
    vague = VAGUE_CLASS.search(_text(sentence))
    if vague:
        return f'Says "{vague.group(0)}"; name the class instead, since each sentence is checked on its own.'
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
                r"|maior parte do (resultado|retorno|ganho)|lider\w* (a |as )?contribuic"), "top", ("contribution",)),
    (re.compile(r"maior (retorno|rentabilidade|valorizacao|alta|rendimento)|rendeu mais|mais rentavel"
                r"|melhor retorno|lider\w* (o |a )?(retorno|rentabilidade|valorizacao)"), "top", ("return",)),
    (re.compile(r"lider(?!\w* (o |a |as )?(retorno|rentabilidade|valorizacao|contribuic))|destaque positivo"
                r"|principal destaque|maior destaque|melhor (desempenho|resultado)"),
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


# Claims that the portfolio beat or trailed its benchmark.
BELOW = re.compile(r"abaixo d|inferior|ficou atras|aquem d|perdeu para|nao (superou|bateu|acompanhou|alcancou)")
ABOVE = re.compile(r"acima d|super(ou|ior|ando|a)\b|bateu|a frente d|ultrapass|excedeu|excedente")
YEAR = re.compile(r"\bano\b|acumulad|anual")
QUARTER = re.compile(r"trimestr|periodo|intervalo")
BENCHMARK_WORDS = re.compile(r"benchmark|indicador|referencia|indexador")


def wrong_direction(sentence: str, facts: dict[str, Fact], gap: BenchmarkGap | None) -> str | None:
    """Reject "acima do CDI" when the portfolio was below it, for the quarter or the year.

    The period is the last one named before the claim ("no ano, superou"), or else the first
    one after it ("ficou abaixo do CDI no trimestre"). With no period named, it is the year if
    the sentence cites only year facts, else the quarter.
    """
    if gap is None:
        return None
    text = _text(sentence)
    cited = [facts[id] for id in cited_ids(sentence)]
    mentions_benchmark = (re.search(rf"\b{re.escape(normalize(gap.name))}\b", text) or BENCHMARK_WORDS.search(text)
                          or any(f.source.startswith("portfolio.benchmark") for f in cited))
    if not mentions_benchmark:
        return None

    claims = [(m.start(), "below") for m in BELOW.finditer(text)]
    claims += [(m.start(), "above") for m in ABOVE.finditer(text) if not text[max(0, m.start() - 4):m.start()] == "nao "]
    cues = [(m.start(), "year") for m in YEAR.finditer(text)] + [(m.start(), "quarter") for m in QUARTER.finditer(text)]
    if cues:
        default = None
    else:
        default = "year" if cited and all("ytd" in f.source for f in cited) else "quarter"

    for position, side in claims:
        if default:
            period = default
        else:
            before = [c for c in cues if c[0] < position]
            period = max(before)[1] if before else min(cues)[1]
        value = gap.year if period == "year" else gap.quarter
        actual = "above" if value > 0 else "below" if value < 0 else "level with"
        if actual != side:
            when = "over the year" if period == "year" else "in the quarter"
            return f"Says the portfolio was {side} {gap.name} {when}, but it was {actual} it."
    return None


# Claims that a class's weight went up, down or stayed. Only read in sentences about weight,
# since "a renda variável subiu" alone is about its return.
WEIGHT_WORDS = re.compile(r"\b(peso|exposicao|alocacao|participacao|posicao|fatia|parcela alocada)")
WEIGHT_UP = re.compile(r"aument|elev|\bsub(iu|iram|ir)\b|cresceu|ampli|reforc|acrescent")
WEIGHT_DOWN = re.compile(r"reduz|diminu|\bcai(u|ram)\b|\bcort|recu(ou|aram)|enxug")
WEIGHT_REACH = 40  # characters between a weight word and the verb that goes with it
PURPOSE = re.compile(r"\b(para|visando|a fim de|de modo a|buscando|com o objetivo de)\s+$")
WEIGHT_SAME = re.compile(r"mant(eve|ivemos|iveram|ida|ido)|estavel|inalterad|permaneceu")


def wrong_weight_change(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]],
                        rankings: Rankings | None) -> str | None:
    """Reject "reduzimos a exposição em renda variável" when its weight went up.

    This is where the analyst's notes and the data can disagree. Each weight word goes with
    the verb nearest to it and the class named nearest to it; sentences citing an asset are
    skipped.
    """
    if rankings is None or "weight_change" not in rankings.values:
        return None
    if any(id.startswith("a") and facts[id].entity is not None for id in cited_ids(sentence)):
        return None
    text = _text(sentence)
    if not WEIGHT_WORDS.search(text):
        return None
    mentions = entity_mentions(text, entities)
    if not mentions:
        return None
    changes = rankings.values["weight_change"]
    verbs = [(m.start(), said) for pattern, said in
             ((WEIGHT_UP, "went up"), (WEIGHT_DOWN, "went down"), (WEIGHT_SAME, "stayed the same"))
             for m in pattern.finditer(text)
             if not PURPOSE.search(text[:m.start()])]  # "para reduzir a dependência" is a purpose
    # Each weight word goes with its nearest verb, so "aumentamos a exposição em X para reduzir a
    # dependência do mercado local" is read as "went up": "reduzir" is about the dependence.
    for word in WEIGHT_WORDS.finditer(text):
        near = [v for v in verbs if abs(v[0] - word.start()) <= WEIGHT_REACH]
        if not near:
            continue
        said = min(near, key=lambda v: abs(v[0] - word.start()))[1]
        entity = min(mentions, key=lambda m: abs(m[1] - word.start()))[0]
        if entity not in changes:
            continue
        change = changes[entity]
        actual = "went up" if change > 0 else "went down" if change < 0 else "stayed the same"
        if actual != said:
            return f"Says the weight of {entity} {said}, but it {actual}."
    return None


def missing_required(sentences: list[str], facts: dict[str, Fact]) -> list[str]:
    """Return the ids of required facts that no sentence cites, in fact order.

    Unlike the other rules this one looks at the whole text: leaving something out is not
    a property of any single sentence.
    """
    cited = {id for sentence in sentences for id in cited_ids(sentence)}
    return [id for id, fact in facts.items() if fact.required and id not in cited]


def check(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]],
          rankings: Rankings | None = None, gap: BenchmarkGap | None = None) -> tuple[str, str] | None:
    """Run the rules in order and return (rule name, reason) for the first that fails, or None.

    The unknown-id rule runs first so the others only ever look up facts that exist.
    """
    rules = [
        ("unknown_id", lambda: unknown_id(sentence, facts)),
        ("typed_number", lambda: typed_number(sentence)),
        ("wrong_entity", lambda: wrong_entity(sentence, facts, entities)),
        ("wrong_ranking", lambda: wrong_ranking(sentence, facts, entities, rankings)),
        ("wrong_direction", lambda: wrong_direction(sentence, facts, gap)),
        ("wrong_weight_change", lambda: wrong_weight_change(sentence, facts, entities, rankings)),
    ]
    for name, rule in rules:
        reason = rule()
        if reason is not None:
            return name, reason
    return None


def validate(sentence: str, facts: dict[str, Fact], entities: dict[str, list[str]],
             rankings: Rankings | None = None, gap: BenchmarkGap | None = None) -> str | None:
    """Run the rules in order and return the first rejection reason, or None if the sentence passes.

    entities maps each entity name to its aliases, e.g. {"Renda Fixa": ["RF"]}. Without
    rankings or gap, the ranking or direction rule is skipped.
    """
    failure = check(sentence, facts, entities, rankings, gap)
    return failure[1] if failure else None

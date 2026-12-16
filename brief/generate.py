"""Ask the model for a draft, validate every sentence, and send rejected ones back to be fixed."""

import re
from dataclasses import dataclass, field

from brief.model import Model
from brief.prepare import Prepared
from brief.validate import check, missing_required

SYSTEM = """Você escreve o comentário trimestral da carteira de investimentos de um cliente de um family office.

Regras obrigatórias:
1. Escreva em português do Brasil, em tom profissional e cordial, falando diretamente com o cliente ("sua carteira").
2. Nunca escreva um número, uma data, um ano, um percentual, o nome de um ativo ou o nome do benchmark por extenso. Cite sempre pelo id entre chaves, por exemplo {f4} ou {a2}, sem crases nem aspas em volta. Nenhum dígito pode aparecer fora das chaves, nem em ordinais como "3º".
3. Só cite ids que estão na lista de fatos.
4. Quando citar um fato de uma classe de ativo, não mencione outra classe na mesma frase, a menos que também cite um fato dessa outra classe. Diga sempre o nome da classe, mesmo que ela apareça na frase anterior: nunca "nessa classe", "essa classe" ou "esse segmento".
5. Só afirme o que os fatos e as notas do analista sustentam. Não invente causas, não comente o mercado e não faça previsões além do que as notas dizem.
6. Não escreva saudação nem despedida: o sistema adiciona.
7. Cite todos os fatos marcados como (obrigatório).
8. Retorno é quanto uma classe rendeu; contribuição é quanto ela somou ao resultado da carteira. Ao dizer que uma classe foi a maior, a menor, liderou ou foi destaque, diga se é em retorno ou em contribuição.
9. As notas do analista explicam decisões e contexto: use-as para dar sentido aos números, com as palavras de quem gere a carteira ("aumentamos", "optamos por"). Elas não são fatos: nunca repita números que apareçam nelas.
10. O perfil do cliente diz o que destacar e em que tom escrever. Não o mencione no texto.

Escolha o que dizer:
- Não cite todos os fatos. Uma boa carta tem de 6 a 10 frases, em 3 ou 4 parágrafos, e usa só os fatos que ajudam o cliente a entender o trimestre.
- Comece pelo que mais importa: como a carteira foi em relação ao benchmark.
- Depois, destaque o que foi relevante neste trimestre: a classe que mais contribuiu, aportes ou resgates, ativos que tiraram retorno, uma mudança de alocação que chame atenção.
- Deixe de fora o que não acrescenta: pesos que quase não mudaram, classes com contribuição pequena, o patrimônio inicial e final se não houver nada a dizer sobre eles, números repetidos.
- Prefira uma frase que conecte dois fatos a duas frases soltas.

Tom:
- Escreva como um gestor que conhece o cliente, não como um sistema: frases naturais e variadas, sem jargão desnecessário.
- Evite repetir fórmulas como "registrou", "apresentou" ou "contribuiu com" em frases seguidas.
- Use o artigo certo para cada ativo (a LCI, o CDB, o fundo).

Formato da resposta:
- Uma frase por linha.
- Uma linha em branco entre parágrafos.
- Sem markdown, sem listas, sem títulos."""

REPAIR = """As frases abaixo foram rejeitadas pela verificação automática.

{items}

Reescreva cada uma corrigindo o problema e seguindo todas as regras. Responda uma linha por frase, no formato `número: frase corrigida`. Se não for possível corrigir sem inventar informação, responda `número: REMOVER`."""

ADD = """O texto não cita estes fatos obrigatórios:

{items}

Texto atual, com os parágrafos numerados:

{text}

Escreva uma frase nova para cada fato, seguindo todas as regras. Responda uma linha por frase, no formato `número do parágrafo: frase`, indicando em qual parágrafo a frase entra."""

REMOVE = "REMOVER"


@dataclass(frozen=True)
class Rejection:
    attempt: int
    sentence: str
    reason: str
    rule: str = ""


@dataclass
class Draft:
    paragraphs: list[list[str]]
    initial: list[list[str]] = field(default_factory=list)  # the model's first draft, before any check
    rejections: list[Rejection] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)  # sentences left out of the final text
    missing: list[str] = field(default_factory=list)  # required fact ids still not cited at the end


def facts_prompt(prepared: Prepared) -> str:
    lines = ["Fatos (cite pelo id):"]
    for fact in prepared.facts.values():
        owner = fact.entity or "carteira"
        required = " (obrigatório)" if fact.required else ""
        lines.append(f"{{{fact.id}}} {fact.label}: {fact.value} [{owner}]{required}")
    lines.append("")
    lines.append("Classes de ativo: " + ", ".join(prepared.entities))
    if prepared.notes:
        lines += ["", "Notas do analista (contexto, não são fatos):", prepared.notes]
    if prepared.profile:
        lines += ["", "Perfil do cliente (para o tom e a ênfase, não mencione):", prepared.profile]
    return "\n".join(lines)


def clean(sentence: str) -> str:
    """Strip markup models like to add around citations: `{f4}`, "{f4}", **{f4}**."""
    return re.sub(r"(`|\*\*|\")(\{[fap]\d+\})\1", r"\2", sentence.strip())


def parse_draft(text: str) -> list[list[str]]:
    paragraphs = []
    for block in re.split(r"\n\s*\n", text.strip()):
        sentences = [clean(line) for line in block.splitlines() if line.strip()]
        if sentences:
            paragraphs.append(sentences)
    return paragraphs


def parse_numbered(text: str) -> list[tuple[int, str]]:
    """Lines like "2: frase" -> [(2, "frase")], in order. Other lines are ignored."""
    pairs = []
    for line in text.splitlines():
        match = re.match(r"\s*`?(\d+)\s*[:.)-]\s*(.+?)`?\s*$", line)
        if match:
            pairs.append((int(match.group(1)), clean(match.group(2))))
    return pairs


def parse_repairs(text: str) -> dict[int, str]:
    return dict(parse_numbered(text))


def _sentences(draft: Draft) -> list[str]:
    return [s for p in draft.paragraphs for s in p if s is not None]


def _compact(draft: Draft) -> None:
    draft.paragraphs = [[s for s in p if s is not None] for p in draft.paragraphs]


def _ask(model: Model, messages: list[dict[str, str]], content: str) -> str:
    messages.append({"role": "user", "content": content})
    reply = model.complete(messages)
    messages.append({"role": "assistant", "content": reply})
    return reply


def _repair(draft: Draft, bad: list[tuple[int, int, str]], model: Model, messages: list[dict[str, str]]) -> None:
    items = "\n".join(f"{n}. {draft.paragraphs[p][s]}\n   Motivo: {reason}"
                      for n, (p, s, reason) in enumerate(bad, start=1))
    repairs = parse_repairs(_ask(model, messages, REPAIR.format(items=items)))
    for n, (p, s, _) in enumerate(bad, start=1):
        fixed = repairs.get(n)
        if fixed == REMOVE:
            draft.dropped.append(draft.paragraphs[p][s])
            draft.paragraphs[p][s] = None
        elif fixed:
            draft.paragraphs[p][s] = fixed
        # No answer for this number: keep the sentence; the next check rejects it again.
    _compact(draft)


def _add_missing(draft: Draft, missing: list[str], prepared: Prepared, model: Model,
                 messages: list[dict[str, str]]) -> None:
    items = "\n".join(f"{{{id}}} {prepared.facts[id].label}: {prepared.facts[id].value}" for id in missing)
    text = "\n\n".join(f"{n}. " + " ".join(p) for n, p in enumerate(draft.paragraphs, start=1))
    for n, sentence in parse_numbered(_ask(model, messages, ADD.format(items=items, text=text))):
        if 1 <= n <= len(draft.paragraphs):
            draft.paragraphs[n - 1].append(sentence)
        else:
            draft.paragraphs.append([sentence])


def generate(prepared: Prepared, model: Model, max_attempts: int = 3) -> Draft:
    """Return a draft whose sentences all pass the validator and that cites every required fact.

    Each round checks every sentence. Rejected sentences go back to be fixed; once all pass,
    missing required facts are asked for, and the new sentences are checked in the next round.
    After max_attempts rounds, sentences still rejected are dropped (Draft.dropped) and
    required facts still missing are reported (Draft.missing).
    """
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": facts_prompt(prepared)},
    ]
    reply = model.complete(messages)
    messages.append({"role": "assistant", "content": reply})
    draft = Draft(parse_draft(reply))
    draft.initial = [list(p) for p in draft.paragraphs]

    for attempt in range(1, max_attempts + 1):
        bad = []
        for p, paragraph in enumerate(draft.paragraphs):
            for s, sentence in enumerate(paragraph):
                failure = check(sentence, prepared.facts, prepared.entities, prepared.rankings, prepared.gap)
                if failure is not None:
                    rule, reason = failure
                    bad.append((p, s, reason))
                    draft.rejections.append(Rejection(attempt, sentence, reason, rule))
        missing = [] if bad else missing_required(_sentences(draft), prepared.facts)
        if not bad and not missing:
            break

        if attempt == max_attempts:
            for p, s, _ in bad:
                draft.dropped.append(draft.paragraphs[p][s])
                draft.paragraphs[p][s] = None
            _compact(draft)
            break

        if bad:
            _repair(draft, bad, model, messages)
        else:
            _add_missing(draft, missing, prepared, model, messages)

    draft.paragraphs = [p for p in draft.paragraphs if p]
    draft.missing = missing_required(_sentences(draft), prepared.facts)
    return draft

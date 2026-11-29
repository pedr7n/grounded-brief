"""Ask the model for a draft, validate every sentence, and send rejected ones back to be fixed."""

import re
from dataclasses import dataclass, field

from brief.model import Model
from brief.prepare import Prepared
from brief.validate import validate

SYSTEM = """Você escreve o comentário trimestral da carteira de investimentos de um cliente de um family office.

Regras obrigatórias:
1. Escreva em português do Brasil, em tom profissional e cordial, falando diretamente com o cliente ("sua carteira").
2. Nunca escreva um número, uma data, um ano, um percentual, o nome de um ativo ou o nome do benchmark por extenso. Cite sempre pelo id entre chaves, por exemplo {f4} ou {a2}, sem crases nem aspas em volta. Nenhum dígito pode aparecer fora das chaves, nem em ordinais como "3º".
3. Só cite ids que estão na lista de fatos.
4. Quando citar um fato de uma classe de ativo, não mencione outra classe na mesma frase, a menos que também cite um fato dessa outra classe.
5. Só afirme o que os fatos sustentam. Não explique causas, não comente o mercado e não faça previsões.
6. Não escreva saudação nem despedida: o sistema adiciona.

Formato da resposta:
- Uma frase por linha.
- Uma linha em branco entre parágrafos.
- Sem markdown, sem listas, sem títulos.

Estrutura sugerida, um parágrafo por item:
1. Retorno da carteira no período e no ano, comparado ao benchmark.
2. Evolução do patrimônio e movimentações.
3. Contribuição das classes de ativo, da maior para a menor.
4. Ativos de destaque, positivos e negativos. Se não houver ativos com contribuição negativa na lista, diga que nenhum ativo teve contribuição negativa relevante.
5. Mudanças na alocação. Se o peso de uma classe não mudou, diga que se manteve e cite o valor uma vez."""

REPAIR = """As frases abaixo foram rejeitadas pela verificação automática.

{items}

Reescreva cada uma corrigindo o problema e seguindo todas as regras. Responda uma linha por frase, no formato `número: frase corrigida`. Se não for possível corrigir sem inventar informação, responda `número: REMOVER`."""

REMOVE = "REMOVER"


@dataclass(frozen=True)
class Rejection:
    attempt: int
    sentence: str
    reason: str


@dataclass
class Draft:
    paragraphs: list[list[str]]
    rejections: list[Rejection] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)  # sentences left out of the final text


def facts_prompt(prepared: Prepared) -> str:
    lines = ["Fatos (cite pelo id):"]
    for fact in prepared.facts.values():
        owner = fact.entity or "carteira"
        lines.append(f"{{{fact.id}}} {fact.label}: {fact.value} [{owner}]")
    lines.append("")
    lines.append("Classes de ativo: " + ", ".join(prepared.entities))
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


def parse_repairs(text: str) -> dict[int, str]:
    repairs = {}
    for line in text.splitlines():
        match = re.match(r"\s*`?(\d+)\s*[:.)-]\s*(.+?)`?\s*$", line)
        if match:
            repairs[int(match.group(1))] = clean(match.group(2))
    return repairs


def generate(prepared: Prepared, model: Model, max_attempts: int = 3) -> Draft:
    """Return a draft whose remaining sentences all pass the validator.

    Sentences still rejected after max_attempts checks are dropped and listed in Draft.dropped.
    """
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": facts_prompt(prepared)},
    ]
    reply = model.complete(messages)
    messages.append({"role": "assistant", "content": reply})
    draft = Draft(parse_draft(reply))

    for attempt in range(1, max_attempts + 1):
        bad = []
        for p, paragraph in enumerate(draft.paragraphs):
            for s, sentence in enumerate(paragraph):
                reason = validate(sentence, prepared.facts, prepared.entities)
                if reason is not None:
                    bad.append((p, s, reason))
                    draft.rejections.append(Rejection(attempt, sentence, reason))
        if not bad:
            break

        if attempt == max_attempts:
            for p, s, _ in bad:
                draft.dropped.append(draft.paragraphs[p][s])
                draft.paragraphs[p][s] = None
            break

        items = "\n".join(f"{n}. {draft.paragraphs[p][s]}\n   Motivo: {reason}"
                          for n, (p, s, reason) in enumerate(bad, start=1))
        messages.append({"role": "user", "content": REPAIR.format(items=items)})
        reply = model.complete(messages)
        messages.append({"role": "assistant", "content": reply})

        repairs = parse_repairs(reply)
        for n, (p, s, _) in enumerate(bad, start=1):
            fixed = repairs.get(n)
            if fixed == REMOVE:
                draft.dropped.append(draft.paragraphs[p][s])
                draft.paragraphs[p][s] = None
            elif fixed:
                draft.paragraphs[p][s] = fixed
            # No answer for this number: keep the sentence; the next check rejects it again.

        draft.paragraphs = [[s for s in p if s is not None] for p in draft.paragraphs]

    draft.paragraphs = [[s for s in p if s is not None] for p in draft.paragraphs]
    draft.paragraphs = [p for p in draft.paragraphs if p]
    return draft

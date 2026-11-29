"""Synthetic quarterly portfolio reports for the evaluation.

Every report is internally consistent: weights add up to 100, class contributions are
weight × return and add up to the portfolio return, the end value follows from the start
value, the return and the flows. The analyst's notes describe the real weight changes,
except in reports chosen to carry a contradiction, which say the opposite for one class.
That case is recorded under "_eval" (prepare() ignores unknown keys).
"""

import random
from decimal import ROUND_HALF_UP, Decimal

CLASSES = {
    # class: (return range in %, assets)
    "Renda Fixa": ((2.4, 3.9), ["Tesouro IPCA+ 2035", "Tesouro Selic 2029", "CDB Banco Alfa", "LCI Banco Beta",
                                "Debênture Energia Sul", "LCA Banco Gama"]),
    "Renda Variável": ((-7.0, 9.0), ["Fundo de Ações Brasil Valor", "Fundo Dividendos Plus", "Fundo Small Caps Norte",
                                     "ETF Ibovespa"]),
    "Multimercado": ((-1.5, 4.5), ["Fundo Macro Alfa", "Fundo Multimercado Estratégia", "Fundo Long Short Delta"]),
    "Internacional": ((-5.0, 6.0), ["ETF S&P 500", "Fundo Global Equities", "Fundo Tesouro Americano"]),
}
REASONS_UP = {
    "Renda Fixa": "para travar taxas atrativas por mais tempo",
    "Renda Variável": "por enxergar preços atrativos na bolsa local",
    "Multimercado": "para diversificar as fontes de retorno",
    "Internacional": "para reduzir a dependência do mercado local",
}
REASONS_DOWN = {
    "Renda Fixa": "para abrir espaço para outras classes",
    "Renda Variável": "por cautela com a volatilidade da bolsa",
    "Multimercado": "depois de um período de resultados abaixo do esperado",
    "Internacional": "para reduzir a exposição ao câmbio",
}
PROFILES = [
    "Cliente conservador, foco em preservar o patrimônio. Prefere um tom formal.",
    "Perfil moderado, horizonte de longo prazo. Prefere linguagem direta e sem jargão.",
    "Perfil arrojado, acompanha o mercado de perto e gosta de detalhes.",
    "Cliente aposentado, depende da renda da carteira. Prefere explicações simples.",
]


def _r(x: float, places: int = 2) -> float:
    return float(Decimal(str(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def _weights(rng: random.Random, n: int) -> list[float]:
    """n weights in whole percent that add up to 100, none below 5."""
    cuts = sorted(rng.sample(range(1, 20), n - 1))
    parts = [b - a for a, b in zip([0, *cuts], [*cuts, 20])]
    return [float(p * 5) for p in parts]


def _notes(changes: dict[str, float], contradict: str | None) -> str:
    sentences = []
    for c, change in changes.items():
        direction = change if c != contradict else -change if change else 1.0
        if direction > 0:
            sentences.append(f"Aumentamos a exposição em {c.lower()} {REASONS_UP[c]}.")
        elif direction < 0:
            sentences.append(f"Reduzimos a alocação em {c.lower()} {REASONS_DOWN[c]}.")
        else:
            sentences.append(f"Mantivemos o peso de {c.lower()}.")
    return " ".join(sentences)


def make_report(seed: int, contradiction: bool = False) -> dict:
    rng = random.Random(seed)
    classes = rng.sample(list(CLASSES), rng.choice([3, 4]))
    start = _weights(rng, len(classes))

    # Move one or two points between classes, keeping every weight at 5 or more.
    end = list(start)
    for _ in range(rng.choice([1, 2])):
        i, j = rng.sample(range(len(classes)), 2)
        step = float(rng.choice([1, 2, 3]))
        if end[j] - step >= 5:
            end[i] += step
            end[j] -= step

    allocation, assets = [], []
    for c, ws, we in zip(classes, start, end):
        low, high = CLASSES[c][0]
        ret = _r(rng.uniform(low, high))
        contribution = _r(ws * ret / 100)
        allocation.append({"asset_class": c, "weight_start_pct": ws, "weight_end_pct": we,
                           "return_pct": ret, "contribution_pp": contribution})
        # Split the class contribution between two assets, one of which may go the other way.
        names = rng.sample(CLASSES[c][1], 2)
        swing = _r(rng.uniform(-0.15, 0.15))
        first = _r(contribution * rng.uniform(0.4, 0.8) + swing)
        assets += [{"name": names[0], "asset_class": c, "contribution_pp": first},
                   {"name": names[1], "asset_class": c, "contribution_pp": _r(contribution - first)}]

    ret = _r(sum(row["contribution_pp"] for row in allocation))
    bench = _r(rng.uniform(2.9, 3.5))
    bench_ytd = _r(rng.uniform(9.4, 10.6))
    value_start = _r(rng.uniform(2_000_000, 80_000_000), 0)
    flows = rng.choice([0.0, _r(rng.uniform(-0.05, 0.05) * value_start, -3)])
    value_end = _r(value_start * (1 + ret / 100) + flows)

    changes = {row["asset_class"]: row["weight_end_pct"] - row["weight_start_pct"] for row in allocation}
    contradict = rng.choice([c for c in classes if changes[c] != 0] or classes) if contradiction else None

    report = {
        "schema_version": "0.1",
        "report": {"type": "quarterly_portfolio",
                   "period": {"start": "2026-07-01", "end": "2026-09-30", "label": "3º trimestre de 2026"},
                   "currency": "BRL"},
        "client": {"id": f"SYN-{seed:03d}", "name": f"Cliente Sintético {seed:03d}",
                   "salutation": f"Prezado(a) Cliente Sintético {seed:03d}"},
        "context": {"analyst_notes": _notes(changes, contradict), "client_profile": rng.choice(PROFILES)},
        "portfolio": {
            "market_value_start": value_start, "market_value_end": value_end, "net_flows": flows,
            "return_pct": ret, "return_ytd_pct": _r(bench_ytd + rng.uniform(-2.0, 2.0)),
            "benchmark": {"name": "CDI", "return_pct": bench, "return_ytd_pct": bench_ytd},
        },
        "allocation": allocation,
        "top_contributors": sorted([a for a in assets if a["contribution_pp"] > 0],
                                   key=lambda a: -a["contribution_pp"])[:3],
        "top_detractors": sorted([a for a in assets if a["contribution_pp"] < 0],
                                 key=lambda a: a["contribution_pp"])[:2],
    }
    if contradict:
        report["_eval"] = {"contradiction": contradict}
    return report


def make_reports(n: int, contradictions: float = 0.25, seed: int = 0) -> list[dict]:
    """n reports; the given share (rounded) carries notes that contradict the data, spread evenly."""
    count = round(n * contradictions)
    marked = {int((j + 0.5) * n / count) for j in range(count)} if count else set()
    return [make_report(seed * 1000 + i, contradiction=i in marked) for i in range(n)]

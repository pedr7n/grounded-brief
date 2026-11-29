"""Turn a quarterly portfolio report (the canonical JSON) into facts the model may cite.

Everything the model sees comes out of here. The client's name and salutation are kept
apart in Prepared and never become facts.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from brief import format as fmt
from brief.facts import BenchmarkGap, Fact, Rankings

SCHEMA_VERSION = "0.1"
REPORT_TYPE = "quarterly_portfolio"

DEFAULT_ALIASES = {
    "Renda Fixa": ["RF"],
    "Renda Variável": ["RV"],
    "Multimercado": ["multimercados"],
    "Internacional": ["exterior"],
}


@dataclass(frozen=True)
class Config:
    """Business rules an office can change."""

    top_contributors: int = 3
    contributor_floor_pp: float = 0.03  # a contributor needs at least this many points
    top_detractors: int = 2
    detractor_floor_pp: float = -0.03  # a detractor must be at or below this
    aliases: dict[str, list[str]] = field(default_factory=lambda: DEFAULT_ALIASES)


@dataclass(frozen=True)
class Prepared:
    facts: dict[str, Fact]
    entities: dict[str, list[str]]
    rankings: Rankings
    gap: BenchmarkGap
    salutation: str  # local only: filled in by rendering, never sent to the model
    client_id: str
    notes: str = ""  # analyst's notes, sent to the model as context (client name removed)
    profile: str = ""  # client profile, sent to the model to adjust tone and emphasis
    warnings: list[str] = field(default_factory=list)  # for the analyst, about the inputs


class _Ids:
    """Hand out f1, f2, ... a1, a2, ... in the order facts are added."""

    def __init__(self) -> None:
        self.facts: dict[str, Fact] = {}
        self.counts: dict[str, int] = {}

    def add(self, kind: str, label: str, value: str, entity: str | None, source: str,
            required: bool = False) -> str:
        self.counts[kind] = self.counts.get(kind, 0) + 1
        id = f"{kind}{self.counts[kind]}"
        self.facts[id] = Fact(id, label, value, entity, source, required)
        return id


def _d(x: float) -> Decimal:
    return Decimal(str(x))


def _check(data: dict) -> None:
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ValueError(f"schema_version is {version!r}, expected {SCHEMA_VERSION!r}.")
    kind = data["report"].get("type")
    if kind != REPORT_TYPE:
        raise ValueError(f"report.type is {kind!r}, expected {REPORT_TYPE!r}.")
    currency = data["report"].get("currency")
    if currency != "BRL":
        raise ValueError(f"report.currency is {currency!r}; only 'BRL' is supported.")


def _portfolio(ids: _Ids, data: dict) -> None:
    p = data["portfolio"]
    b = p["benchmark"]

    ids.add("p", "Período do relatório", data["report"]["period"]["label"], None, "report.period.label")
    ids.add("a", "Benchmark", b["name"], None, "portfolio.benchmark.name")

    ids.add("f", "Patrimônio no início do período", fmt.money(p["market_value_start"]), None,
            "portfolio.market_value_start")
    ids.add("f", "Patrimônio no fim do período", fmt.money(p["market_value_end"]), None,
            "portfolio.market_value_end")

    # Signed money reads badly ("resgates de -R$ 500.000,00"), so the label carries the direction.
    flows = p["net_flows"]
    label = "Aportes líquidos no período" if flows > 0 else "Resgates líquidos no período" if flows < 0 \
        else "Movimentações líquidas no período"
    ids.add("f", label, fmt.money(abs(flows)), None, "portfolio.net_flows (valor absoluto)")

    # Required: a letter that doesn't say how the portfolio did against its benchmark is not a letter.
    ids.add("f", "Retorno da carteira no período", fmt.percent(p["return_pct"]), None, "portfolio.return_pct",
            required=True)
    ids.add("f", "Retorno do benchmark no período", fmt.percent(b["return_pct"]), None,
            "portfolio.benchmark.return_pct", required=True)
    ids.add("f", "Diferença da carteira para o benchmark no período",
            fmt.points(_d(p["return_pct"]) - _d(b["return_pct"])), None,
            "portfolio.return_pct − portfolio.benchmark.return_pct")
    if b["return_pct"] > 0:
        ids.add("f", "Retorno da carteira como percentual do benchmark no período",
                fmt.percent(_d(p["return_pct"]) / _d(b["return_pct"]) * 100, places=1, signed=False), None,
                "portfolio.return_pct ÷ portfolio.benchmark.return_pct × 100")

    # Required too: a good quarter can hide a bad year, and the reverse.
    ids.add("f", "Retorno da carteira no ano", fmt.percent(p["return_ytd_pct"]), None, "portfolio.return_ytd_pct",
            required=True)
    ids.add("f", "Retorno do benchmark no ano", fmt.percent(b["return_ytd_pct"]), None,
            "portfolio.benchmark.return_ytd_pct", required=True)
    ids.add("f", "Diferença da carteira para o benchmark no ano",
            fmt.points(_d(p["return_ytd_pct"]) - _d(b["return_ytd_pct"])), None,
            "portfolio.return_ytd_pct − portfolio.benchmark.return_ytd_pct")
    if b["return_ytd_pct"] > 0:
        ids.add("f", "Retorno da carteira como percentual do benchmark no ano",
                fmt.percent(_d(p["return_ytd_pct"]) / _d(b["return_ytd_pct"]) * 100, places=1, signed=False),
                None, "portfolio.return_ytd_pct ÷ portfolio.benchmark.return_ytd_pct × 100")


def _allocation(ids: _Ids, data: dict) -> None:
    # Largest contribution first, so the order the model sees matches the ranking.
    rows = sorted(enumerate(data["allocation"]), key=lambda r: r[1]["contribution_pp"], reverse=True)
    for i, row in rows:
        c = row["asset_class"]
        src = f"allocation[{i}]"
        ids.add("f", f"Peso de {c} no início do período", fmt.percent(row["weight_start_pct"], 1, signed=False),
                c, f"{src}.weight_start_pct")
        ids.add("f", f"Peso de {c} no fim do período", fmt.percent(row["weight_end_pct"], 1, signed=False),
                c, f"{src}.weight_end_pct")
        ids.add("f", f"Retorno de {c} no período", fmt.percent(row["return_pct"]), c, f"{src}.return_pct")
        ids.add("f", f"Contribuição de {c} para o retorno da carteira", fmt.points(row["contribution_pp"]),
                c, f"{src}.contribution_pp")


def _assets(ids: _Ids, rows: list[dict], key: str, label: str, required: bool = False) -> None:
    for i, row in rows:
        c = row["asset_class"]
        a = ids.add("a", label, row["name"], c, f"{key}[{i}].name", required)
        ids.add("f", f"Contribuição de {a} para o retorno da carteira", fmt.points(row["contribution_pp"]),
                c, f"{key}[{i}].contribution_pp")


def select_contributors(data: dict, config: Config) -> list[tuple[int, dict]]:
    """Positive assets at or above the floor, largest first, at most top_contributors."""
    rows = [(i, r) for i, r in enumerate(data["top_contributors"])
            if r["contribution_pp"] >= config.contributor_floor_pp]
    rows.sort(key=lambda r: r[1]["contribution_pp"], reverse=True)
    return rows[: config.top_contributors]


def select_detractors(data: dict, config: Config) -> list[tuple[int, dict]]:
    """Negative assets at or below the floor, most negative first, at most top_detractors."""
    rows = [(i, r) for i, r in enumerate(data["top_detractors"])
            if r["contribution_pp"] <= config.detractor_floor_pp]
    rows.sort(key=lambda r: r[1]["contribution_pp"])
    return rows[: config.top_detractors]


def _context(data: dict) -> tuple[str, str, list[str]]:
    """Read the analyst's notes and the client profile, removing the client's name.

    Both go to the model, so the name is replaced before anything leaves the server.
    """
    context = data.get("context", {})
    name = data["client"]["name"]
    warnings = []
    texts = {}
    for key in ("analyst_notes", "client_profile"):
        text = (context.get(key) or "").strip()
        if re.search(re.escape(name), text, re.IGNORECASE):
            text = re.sub(re.escape(name), "o cliente", text, flags=re.IGNORECASE)
            warnings.append(f"context.{key} mentioned the client's name; it was replaced by 'o cliente'.")
        surname = name.split()[-1]
        if len(surname) >= 3 and re.search(rf"\b{re.escape(surname)}\b", text, re.IGNORECASE):
            warnings.append(f"context.{key} still mentions '{surname}', which may identify the client.")
        if re.search(r"\d", text):
            warnings.append(f"context.{key} has numbers. They will not appear in the text, since the model can only "
                            "cite facts; if a number matters, add it to the data.")
        texts[key] = text
    return texts["analyst_notes"], texts["client_profile"], warnings


def prepare(data: dict, config: Config = Config()) -> Prepared:
    _check(data)
    ids = _Ids()
    _portfolio(ids, data)
    _allocation(ids, data)
    _assets(ids, select_contributors(data, config), "top_contributors", "Ativo com contribuição positiva")
    # Required: bad news that passed the office's threshold must not be left out.
    _assets(ids, select_detractors(data, config), "top_detractors", "Ativo com contribuição negativa",
            required=True)

    classes = [row["asset_class"] for row in data["allocation"]]
    entities = {c: config.aliases.get(c, []) for c in classes}
    rankings = Rankings({
        "contribution": {row["asset_class"]: row["contribution_pp"] for row in data["allocation"]},
        "return": {row["asset_class"]: row["return_pct"] for row in data["allocation"]},
        "weight_change": {row["asset_class"]: float(_d(row["weight_end_pct"]) - _d(row["weight_start_pct"]))
                          for row in data["allocation"]},
    })
    notes, profile, warnings = _context(data)

    return Prepared(
        facts=ids.facts,
        entities=entities,
        rankings=rankings,
        gap=BenchmarkGap(
            name=data["portfolio"]["benchmark"]["name"],
            quarter=float(_d(data["portfolio"]["return_pct"]) - _d(data["portfolio"]["benchmark"]["return_pct"])),
            year=float(_d(data["portfolio"]["return_ytd_pct"]) - _d(data["portfolio"]["benchmark"]["return_ytd_pct"])),
        ),
        salutation=data["client"]["salutation"],
        client_id=data["client"]["id"],
        notes=notes,
        profile=profile,
        warnings=warnings,
    )

"""Turn spreadsheet exports (CSV) into the canonical quarterly portfolio JSON.

Two files per batch: one row per client (portfolios) and one row per asset (positions).
A mapping says which column holds what, and how the file is written. Anything that cannot
be read without guessing is rejected with the file, row and column, all problems at once.

    python -m brief.ingest mapping.json carteiras.csv posicoes.csv --out reports/
"""

import argparse
import csv
import io
import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

PORTFOLIO_FIELDS = {
    # canonical key: required
    "client_id": True, "name": True, "salutation": True, "period_label": True,
    "market_value_start": True, "market_value_end": True, "net_flows": True,
    "return_pct": True, "return_ytd_pct": True,
    "benchmark": True, "benchmark_return_pct": True, "benchmark_return_ytd_pct": True,
    "period_start": False, "period_end": False, "analyst_notes": False, "client_profile": False,
}
POSITION_FIELDS = {
    "client_id": True, "asset": True, "asset_class": True,
    "weight_start_pct": True, "weight_end_pct": True, "contribution_pp": True,
}
NUMERIC = {"market_value_start", "market_value_end", "net_flows", "return_pct", "return_ytd_pct",
           "benchmark_return_pct", "benchmark_return_ytd_pct", "weight_start_pct", "weight_end_pct",
           "contribution_pp"}
WEIGHT_TOLERANCE = Decimal("0.5")  # weights must add up to 100 within this many points
TOP = 5  # contributors and detractors passed on; prepare() applies the office's thresholds


class IngestError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


# ---------------------------------------------------------------- reading files

def read_text(path: Path, encoding: str) -> str:
    """Read with the given encoding, or try UTF-8 then Latin-1 when it is "auto"."""
    raw = path.read_bytes()
    if encoding != "auto":
        return raw.decode(encoding)
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def read_rows(path: Path, encoding: str, delimiter: str) -> list[dict[str, str]]:
    text = read_text(path, encoding)
    if delimiter == "auto":
        try:
            delimiter = csv.Sniffer().sniff(text[:4096], delimiters=";,\t").delimiter
        except csv.Error:
            raise IngestError([f"{path.name}: could not tell the column separator; set \"delimiter\" in the mapping."])
    return list(csv.DictReader(io.StringIO(text), delimiter=delimiter))


# ---------------------------------------------------------------- numbers

def clean_number(raw: str) -> tuple[bool, str]:
    """Strip currency, %, p.p. and spaces; return (negative, "1.234,56")."""
    s = raw.strip().replace("R$", "").replace("%", "").replace("p.p.", "").replace(" ", "").replace(" ", "")
    negative = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    return negative, s.strip("-()+")


def decimal_evidence(raw: str) -> str | None:
    """What one value says about the decimal separator: ",", ".", "ambiguous" or None (no separator)."""
    _, s = clean_number(raw)
    commas, dots = s.count(","), s.count(".")
    if commas and dots:
        return "," if s.rfind(",") > s.rfind(".") else "."
    if not commas and not dots:
        return None
    sep = "," if commas else "."
    if s.count(sep) > 1:
        return "." if sep == "," else ","  # repeated separator: it groups thousands
    return "ambiguous" if len(s.split(sep)[1]) == 3 else sep


def column_decimal(values: list[str]) -> str | None:
    """The decimal separator a column's values agree on, "ambiguous", "mixed" or None (all integers)."""
    seen = {decimal_evidence(v) for v in values if v.strip()} - {None}
    decided = seen - {"ambiguous"}
    if len(decided) > 1:
        return "mixed"
    if decided:
        return decided.pop()
    return "ambiguous" if seen else None


def parse_number(raw: str, decimal: str) -> Decimal:
    negative, s = clean_number(raw)
    thousands = "." if decimal == "," else ","
    s = s.replace(thousands, "").replace(decimal, ".")
    value = Decimal(s)
    return -value if negative else value


def decide_decimals(rows: list[dict[str, str]], columns: dict[str, str], setting: str, filename: str,
                    problems: list[str]) -> dict[str, str]:
    """Decimal separator per numeric column: the mapping's, the column's own, or else the file's."""
    numeric = {key: col for key, col in columns.items() if key in NUMERIC}
    if setting != "auto":
        return {key: setting for key in numeric}
    per_column = {key: column_decimal([r.get(col, "") for r in rows]) for key, col in numeric.items()}
    for key, verdict in per_column.items():
        if verdict == "mixed":
            problems.append(f"{filename}, column '{numeric[key]}': mixes 1.234,56 and 1,234.56 formats.")
    file_wide = {v for v in per_column.values() if v in {",", "."}}
    decided = {}
    for key, verdict in per_column.items():
        if verdict in {",", "."}:
            decided[key] = verdict
        elif verdict == "ambiguous":
            if len(file_wide) == 1:
                decided[key] = next(iter(file_wide))
            else:
                examples = [r[numeric[key]] for r in rows if decimal_evidence(r.get(numeric[key], "")) == "ambiguous"]
                problems.append(f"{filename}, column '{numeric[key]}': values like '{examples[0]}' could be read "
                                "two ways; set \"decimal\" in the mapping.")
        else:
            decided[key] = "."  # integers only: either reading gives the same number
    return decided


# ---------------------------------------------------------------- building reports

def _r(x: Decimal, places: int = 2) -> float:
    return float(x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def _table(path: Path, columns: dict[str, str], fields: dict[str, bool], mapping: dict,
           problems: list[str]) -> list[dict]:
    """Read a file into rows keyed by canonical names, numbers parsed; problems collected."""
    missing_keys = [k for k, required in fields.items() if required and k not in columns]
    if missing_keys:
        problems.append(f"{path.name}: the mapping does not say which column holds {', '.join(missing_keys)}.")
        return []
    rows = read_rows(path, mapping.get("encoding", "auto"), mapping.get("delimiter", "auto"))
    header = rows[0].keys() if rows else []
    absent = [col for key, col in columns.items() if key in fields and col not in header]
    if absent:
        problems.append(f"{path.name}: columns not found: {', '.join(repr(c) for c in absent)}.")
        return []
    decimals = decide_decimals(rows, columns, mapping.get("decimal", "auto"), path.name, problems)
    out = []
    for line, row in enumerate(rows, start=2):  # line 1 is the header
        item = {}
        for key, col in columns.items():
            if key not in fields:
                continue
            raw = (row.get(col) or "").strip()
            if key in NUMERIC:
                if not raw:
                    problems.append(f"{path.name}, line {line}, column '{col}': empty.")
                    continue
                if key not in decimals:
                    continue  # column already reported as unreadable
                try:
                    item[key] = parse_number(raw, decimals[key])
                except InvalidOperation:
                    problems.append(f"{path.name}, line {line}, column '{col}': '{raw}' is not a number.")
            else:
                if not raw and fields[key]:
                    problems.append(f"{path.name}, line {line}, column '{col}': empty.")
                item[key] = raw
        item["_line"] = line
        out.append(item)
    return out


def _report(p: dict, positions: list[dict], problems: list[str]) -> dict | None:
    cid = p["client_id"]
    if not positions:
        problems.append(f"client {cid}: no positions.")
        return None
    for key in ("weight_start_pct", "weight_end_pct"):
        total = sum(pos[key] for pos in positions)
        if abs(total - 100) > WEIGHT_TOLERANCE:
            problems.append(f"client {cid}: {key} adds up to {total}, not 100.")
    classes: dict[str, dict] = {}
    for pos in positions:
        c = classes.setdefault(pos["asset_class"], {"ws": Decimal(0), "we": Decimal(0), "contrib": Decimal(0)})
        c["ws"] += pos["weight_start_pct"]
        c["we"] += pos["weight_end_pct"]
        c["contrib"] += pos["contribution_pp"]
    allocation = []
    for name, c in classes.items():
        if c["ws"] == 0:
            problems.append(f"client {cid}: {name} had no weight at the start, so its return cannot be computed.")
            continue
        allocation.append({"asset_class": name, "weight_start_pct": _r(c["ws"], 1), "weight_end_pct": _r(c["we"], 1),
                           "return_pct": _r(c["contrib"] / c["ws"] * 100), "contribution_pp": _r(c["contrib"])})
    assets = [{"name": pos["asset"], "asset_class": pos["asset_class"], "contribution_pp": _r(pos["contribution_pp"])}
              for pos in positions]
    report = {
        "schema_version": "0.1",
        "report": {"type": "quarterly_portfolio",
                   "period": {"start": p.get("period_start", ""), "end": p.get("period_end", ""),
                              "label": p["period_label"]},
                   "currency": "BRL"},
        "client": {"id": cid, "name": p["name"], "salutation": p["salutation"]},
        "portfolio": {
            "market_value_start": _r(p["market_value_start"]), "market_value_end": _r(p["market_value_end"]),
            "net_flows": _r(p["net_flows"]), "return_pct": _r(p["return_pct"]),
            "return_ytd_pct": _r(p["return_ytd_pct"]),
            "benchmark": {"name": p["benchmark"], "return_pct": _r(p["benchmark_return_pct"]),
                          "return_ytd_pct": _r(p["benchmark_return_ytd_pct"])},
        },
        "allocation": allocation,
        "top_contributors": sorted([a for a in assets if a["contribution_pp"] > 0],
                                   key=lambda a: -a["contribution_pp"])[:TOP],
        "top_detractors": sorted([a for a in assets if a["contribution_pp"] < 0],
                                 key=lambda a: a["contribution_pp"])[:TOP],
    }
    notes, profile = p.get("analyst_notes", ""), p.get("client_profile", "")
    if notes or profile:
        report["context"] = {"analyst_notes": notes, "client_profile": profile}
    return report


def ingest(mapping: dict, portfolios_csv: Path, positions_csv: Path) -> list[dict]:
    """Return one canonical report per client, or raise IngestError listing every problem."""
    problems: list[str] = []
    portfolios = _table(portfolios_csv, mapping["portfolios"], PORTFOLIO_FIELDS, mapping, problems)
    positions = _table(positions_csv, mapping["positions"], POSITION_FIELDS, mapping, problems)
    if problems:
        raise IngestError(problems)

    known = {p["client_id"] for p in portfolios}
    for pos in positions:
        if pos["client_id"] not in known:
            problems.append(f"{positions_csv.name}, line {pos['_line']}: client '{pos['client_id']}' is not in "
                            f"{portfolios_csv.name}.")
    reports = []
    for p in portfolios:
        report = _report(p, [pos for pos in positions if pos["client_id"] == p["client_id"]], problems)
        if report:
            reports.append(report)
    if problems:
        raise IngestError(problems)
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m brief.ingest")
    parser.add_argument("mapping", help="JSON mapping for this source")
    parser.add_argument("portfolios", help="CSV with one row per client")
    parser.add_argument("positions", help="CSV with one row per asset")
    parser.add_argument("--out", default=".", help="folder for the JSON reports")
    args = parser.parse_args()

    mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8"))
    try:
        reports = ingest(mapping, Path(args.portfolios), Path(args.positions))
    except IngestError as e:
        for problem in e.problems:
            print(f"[erro] {problem}", file=sys.stderr)
        sys.exit(1)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for report in reports:
        path = out / f"{re.sub(r'[^A-Za-z0-9_-]', '_', report['client']['id'])}.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()

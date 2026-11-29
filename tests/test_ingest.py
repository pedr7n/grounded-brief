import json
from decimal import Decimal
from pathlib import Path

import pytest

from brief.ingest import IngestError, column_decimal, decimal_evidence, ingest, parse_number
from brief.prepare import prepare

ROOT = Path(__file__).parent.parent
CSV = ROOT / "examples" / "csv"
MAPPING = json.loads((CSV / "mapping.json").read_text(encoding="utf-8"))


# ---------------- reading one number
@pytest.mark.parametrize("raw, decimal, value", [
    ("R$ 47.200.000,00", ",", "47200000.00"),
    ("2,85%", ",", "2.85"),
    ("-500.000,00", ",", "-500000.00"),
    ("(1.234,56)", ",", "-1234.56"),
    ("-0,12 p.p.", ",", "-0.12"),
    ("1,234.56", ".", "1234.56"),
    ("15", ",", "15"),
])
def test_parse_number(raw, decimal, value):
    assert parse_number(raw, decimal) == Decimal(value)


@pytest.mark.parametrize("raw, evidence", [
    ("1.234,56", ","),
    ("1,234.56", "."),
    ("2,85", ","),
    ("2.85", "."),
    ("1.234.567", ","),   # repeated dot groups thousands
    ("1.500", "ambiguous"),
    ("1,500", "ambiguous"),
    ("15", None),
])
def test_decimal_evidence(raw, evidence):
    assert decimal_evidence(raw) == evidence


def test_column_decides_from_its_unambiguous_values():
    assert column_decimal(["1.500", "2.300,10"]) == ","
    assert column_decimal(["1.500", "2.300"]) == "ambiguous"
    assert column_decimal(["1.234,56", "1,234.56"]) == "mixed"
    assert column_decimal(["10", "20"]) is None


# ---------------- the example files
@pytest.fixture
def reports():
    return {r["client"]["id"]: r for r in ingest(MAPPING, CSV / "carteiras.csv", CSV / "posicoes.csv")}


@pytest.mark.parametrize("cid, name", [("CL-0042", "andrade"), ("CL-0107", "souza")])
def test_csv_gives_the_same_report_as_the_json_example(reports, cid, name):
    want = json.loads((ROOT / "examples" / "quarterly_portfolio" / f"{name}.json").read_text(encoding="utf-8"))
    got = reports[cid]
    for key in ("report", "client", "context", "portfolio"):
        assert got[key] == want[key], key
    by_class = lambda rows: sorted(rows, key=lambda r: r["asset_class"])
    assert by_class(got["allocation"]) == by_class(want["allocation"])


def test_contributors_and_detractors_are_sorted(reports):
    andrade = reports["CL-0042"]
    assert [a["name"] for a in andrade["top_contributors"][:3]] == \
        ["Tesouro IPCA+ 2035", "Fundo de Ações Brasil Valor", "CDB Pós-fixado Banco Alfa"]
    assert [a["name"] for a in andrade["top_detractors"]] == ["ETF S&P 500", "Fundo Macro Alfa"]
    assert reports["CL-0107"]["top_detractors"] == []


def test_ingested_reports_go_through_prepare(reports):
    for report in reports.values():
        assert prepare(report).facts


# ---------------- problems
def write(tmp_path: Path, name: str, text: str, encoding: str = "utf-8") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


PORTFOLIO_HEADER = ("Cliente;Nome;Saudação;Período;Patrimônio Inicial;Patrimônio Final;Movimentações;"
                    "Retorno Trimestre;Retorno Ano;Benchmark;Benchmark Trimestre;Benchmark Ano\n")
ONE_PORTFOLIO = PORTFOLIO_HEADER + "C1;Ana Lima;Prezada Ana;T3;1.000,00;1.030,00;0,00;3,00%;9,00%;CDI;3,30%;10,20%\n"
POSITIONS_HEADER = "Cliente;Ativo;Classe;Peso Inicial;Peso Final;Contribuição (p.p.)\n"
SIMPLE_MAPPING = {**MAPPING, "portfolios": {k: v for k, v in MAPPING["portfolios"].items()
                                            if k not in {"period_start", "period_end", "analyst_notes",
                                                         "client_profile"}}}


def run(tmp_path, positions: str, portfolios: str = ONE_PORTFOLIO, mapping: dict = SIMPLE_MAPPING,
        encoding: str = "utf-8"):
    return ingest(mapping, write(tmp_path, "c.csv", portfolios, encoding),
                  write(tmp_path, "p.csv", POSITIONS_HEADER + positions, encoding))


def test_latin1_file_is_read(tmp_path):
    reports = run(tmp_path, "C1;Título A;Renda Fixa;100;100;3,00\n", encoding="latin-1")
    assert reports[0]["top_contributors"][0]["name"] == "Título A"


def test_ambiguous_column_is_rejected_with_its_name(tmp_path):
    portfolios = PORTFOLIO_HEADER + "C1;Ana;Prezada Ana;T3;1.000;1.030;0;3;9;CDI;3;10\n"
    with pytest.raises(IngestError) as error:
        run(tmp_path, "C1;A;Renda Fixa;100;100;3\n", portfolios=portfolios)
    assert any("'Patrimônio Inicial'" in p and "'1.000'" in p for p in error.value.problems)


def test_ambiguous_column_is_settled_by_the_mapping(tmp_path):
    portfolios = PORTFOLIO_HEADER + "C1;Ana;Prezada Ana;T3;1.000;1.030;0;3;9;CDI;3;10\n"
    reports = run(tmp_path, "C1;A;Renda Fixa;100;100;3\n", portfolios=portfolios,
                  mapping={**SIMPLE_MAPPING, "decimal": ","})
    assert reports[0]["portfolio"]["market_value_start"] == 1000.0


def test_weights_must_add_up_to_100(tmp_path):
    with pytest.raises(IngestError, match="weight_start_pct adds up to 90"):
        run(tmp_path, "C1;A;Renda Fixa;90;100;3,00\n")


def test_every_problem_is_reported_at_once(tmp_path):
    positions = "C1;A;Renda Fixa;90;100;abc\nC1;B;Renda Fixa;1x;0;0,10\n"
    with pytest.raises(IngestError) as error:
        run(tmp_path, positions)
    problems = "\n".join(error.value.problems)
    assert "line 2, column 'Contribuição (p.p.)': 'abc' is not a number" in problems
    assert "line 3, column 'Peso Inicial': '1x' is not a number" in problems


def test_position_for_unknown_client(tmp_path):
    with pytest.raises(IngestError, match="client 'C9' is not in c.csv"):
        run(tmp_path, "C1;A;Renda Fixa;100;100;3,00\nC9;B;Renda Fixa;10;10;0,10\n")


def test_missing_column_is_named(tmp_path):
    portfolios = ONE_PORTFOLIO.replace("Benchmark Ano", "Bench Ano")
    with pytest.raises(IngestError, match="columns not found: 'Benchmark Ano'"):
        run(tmp_path, "C1;A;Renda Fixa;100;100;3,00\n", portfolios=portfolios)


def test_class_figures_are_summed_from_positions(tmp_path):
    reports = run(tmp_path, "C1;A;Renda Fixa;60;55;1,80\nC1;B;Renda Fixa;20;20;0,60\nC1;C;Multimercado;20;25;0,60\n")
    rf = next(r for r in reports[0]["allocation"] if r["asset_class"] == "Renda Fixa")
    assert rf == {"asset_class": "Renda Fixa", "weight_start_pct": 80.0, "weight_end_pct": 75.0,
                  "return_pct": 3.0, "contribution_pp": 2.4}

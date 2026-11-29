# Quarterly portfolio report: input format (draft v0.1)

The canonical JSON every source turns into. A CSV upload and a JSON integration both end up here, and everything after (facts, model, validator, render) reads only this format.

Each `*.json` file has an `*_expected.md` next to it: the text we want the finished pipeline to produce from that data. The examples are made up.

| File | Case |
|---|---|
| `andrade.json` | Balanced portfolio, underperformed the CDI, net withdrawal, has detractors |
| `souza.json` | Conservative portfolio, beat the CDI, net contribution, no detractors |

## Fields

| Field | Meaning |
|---|---|
| `schema_version` | Version of this format. |
| `report.type` | Always `quarterly_portfolio` for now. |
| `report.period` | ISO dates (`YYYY-MM-DD`) and a display label. |
| `report.currency` | ISO code; all money fields are in this currency. |
| `client.id` | Internal id. |
| `client.name`, `client.salutation` | **Never sent to the model.** Filled in by code when rendering. The salutation is given, not inferred, so the code never guesses how to address someone. |
| `context.analyst_notes` (optional) | Free text from the analyst: decisions and their reasons. Sent to the model as context, never as facts. The client's name is replaced by "o cliente" before sending; numbers trigger a warning, since they cannot reach the text. |
| `context.client_profile` (optional) | Free text about the client (risk profile, preferred tone). Used for tone and emphasis, never mentioned in the text. |
| `portfolio.market_value_start` / `_end` | Money, plain numbers with `.` as decimal separator. |
| `portfolio.net_flows` | Contributions minus withdrawals in the period. Negative = net withdrawal. |
| `portfolio.return_pct`, `return_ytd_pct` | Time-weighted return in percent (`2.85` means 2.85%), as reported by the source. Not recomputed from the values. |
| `portfolio.benchmark` | Name and returns of the benchmark, same units. |
| `allocation[]` | One row per asset class: weights at start and end (percent), return (percent), contribution to the portfolio return (percentage points). |
| `top_contributors[]`, `top_detractors[]` | Assets with the largest positive / negative contribution, in percentage points, after the office's threshold is applied. May be empty: that means no *relevant* detractor, not that none was negative. |
| `identifier` (optional, on assets) | `{"type": "CNPJ" \| "ISIN" \| "ticker", "value": "..."}`. Lets a later step look the asset up in a public base for a standard name and asset class. |

Units are in the field name: `_pct` is percent, `_pp` is percentage points, no suffix on money. Numbers are always JSON numbers, never formatted strings: formatting (`R$ 1.234,56`, `+2,85%`) belongs to rendering.

## Open questions

1. ~~Names with digits~~: solved, asset names and periods are cited as `{a1}` and `{p1}`.
2. ~~"Group" entity~~: solved, whole-portfolio facts have `entity=None` and entities have aliases.
3. ~~Derived numbers~~: solved, `brief/prepare.py` computes the difference to the benchmark and the return as a percentage of it, and records the formula in each fact's `source`.
4. ~~Analyst notes~~: solved, `context.analyst_notes` and `context.client_profile`. Claims about weight changes are checked against the data, so notes that contradict it are caught.
5. **Thresholds.** How many contributors/detractors to include is a business rule, configured per office (`Config` in `brief/prepare.py`) and applied in code before the model sees anything. Current default: top 3 contributors at or above +0,03 p.p., top 2 detractors at or below −0,03 p.p. The floor should be calibrated against 20–30 past letters (smallest negative that was mentioned vs largest that was left out).

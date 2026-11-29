# Grounded Brief

**English** · [Português](README.pt-BR.md)

LLM-written financial summaries where every number comes from your data.

Language models write fluent reports, and they also invent numbers: "revenue grew 9%" when it grew 8.1%. In a report a client relies on, one wrong figure is enough to lose their trust.

Grounded Brief never lets the model type a number. The model gets facts with ids and writes sentences that cite them:

```text
Group revenue reached {f1}, up {f2} on last year.
```

Code checks each sentence, then fills each citation with the real value from the data:

```text
Group revenue reached €412.6 m, up +8.1% on last year.
```

> **Status:** in progress. Validation, generation, CSV input and the evaluation harness work and are tested; a full evaluation run, the HTTP API and a demo come next (see [Roadmap](#roadmap)).

## The validator

A sentence is rejected, with a reason, when it:

| Rule | Example | Why it is rejected |
|---|---|---|
| Cites an unknown fact | `Guidance was raised to {f12}.` | There is no fact `f12`. |
| Types its own number | `Net debt fell roughly 9% to {f6}.` | "9%" comes from the model, not from the data. Numbers in words ("cinco por cento", "metade") count too. |
| Cites another entity's fact | `Wholesale margin improved to {f5}.` | `f5` is the Retail margin. |
| Claims a ranking that is false | `Renda Variável was the largest contributor.` | Renda Fixa contributed more. Ambiguous words ("led", "highlight") must hold for both return and contribution, unless the sentence says which one it means. |
| Gets the benchmark comparison wrong | `Sua carteira ficou acima do CDI no trimestre.` | The portfolio trailed the CDI. The period (quarter or year) is read from the words around the claim. |
| Gets a weight change wrong | `Reduzimos a exposição em renda variável.` | Its weight went up. This is where the analyst's notes and the data can disagree. |

```python
from brief.facts import Fact
from brief.validate import validate

facts = {
    "f1": Fact("f1", "Group revenue", "€412.6 m", None),  # None: belongs to the whole group
    "f5": Fact("f5", "Retail gross margin", "38.4%", "Retail"),
}
entities = {"Retail": [], "Wholesale": ["wholesale business"]}  # name -> aliases

validate("Group revenue reached {f1}.", facts, entities)
# None: the sentence passes

validate("Wholesale margin improved to {f5}.", facts, entities)
# 'Says Wholesale but f5 is a Retail fact'
```

Citations come in three kinds: `{f1}` for numbers, `{a1}` for names (assets, benchmark) and `{p1}` for periods. Names like "Tesouro IPCA+ 2035" contain digits, so the model cites them instead of typing them. Entities match by name or alias, ignoring case and accents, and a sentence that names several entities may cite facts from any of them.

One more rule looks at the whole text instead of a single sentence: **required facts** must be cited somewhere. The fact builder marks the portfolio's and the benchmark's return, for the quarter and the year, and every detractor as required, so the model cannot leave out how the portfolio did or the bad news. When one is missing, the model is asked for a sentence that cites it, and that sentence goes through the same rules.

The input can also carry the analyst's notes and the client's profile as free text. The model uses the notes to explain decisions ("aumentamos renda variável por enxergar preços atrativos") and the profile to set tone and emphasis. They are context, not facts: a number in the notes still cannot reach the text, and the client's name is removed from them before anything is sent to the model.

The rules run in order and the first one that fails gives the reason. Order matters: the unknown-id check runs first, so the later rules only see facts that exist.

What the validator does not catch: a real number in a wrong claim it has no rule for. Rankings and benchmark comparisons are checked, but "Retail grew because of new stores" passes: there is no data about why. Those cases need a person, and the evaluation will measure how often they happen.

## Run it

Requires Python 3.12 or later.

```bash
git clone https://github.com/pedr7n/grounded-brief.git
cd grounded-brief
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

To generate a report you need a model. Any OpenAI-compatible endpoint works (Gemini, OpenAI, a local Ollama):

```bash
pip install -e ".[llm]"
cp .env.example .env   # then fill in LLM_API_KEY
python -m brief examples/quarterly_portfolio/andrade.json
```

The report goes to stdout. Rejected sentences, and any dropped after three rounds, go to stderr.

### From spreadsheet exports (CSV)

Most data arrives as CSV: one file with a row per client, one with a row per asset. A mapping says which column holds what; the asset rows are summed into asset classes.

```bash
python -m brief.ingest examples/csv/mapping.json examples/csv/carteiras.csv examples/csv/posicoes.csv --out reports/
python -m brief reports/CL-0042.json
```

The encoding, the column separator and the decimal separator can each be set in the mapping or left as `"auto"`. Brazilian files (`;`, `1.234,56`, `R$`, `%`) are the common case, and a number read the wrong way would be 1,000 times off without any error, so the decimal separator is never guessed value by value: each column decides from its own unambiguous values, then the rest of the file decides, and a column with only values like `1.500` is rejected until the mapping says how to read it. Every problem is reported at once, with file, line and column.

## Evaluation

`python -m evaluation.run --n 20` generates synthetic quarterly reports whose numbers add up (weights to 100, class contributions to the portfolio return), writes a letter for each, and reports what the model's first draft got wrong rule by rule (what would reach the client without the validator) and what was left after the validation loop. A share of the reports carries analyst notes that contradict the data on purpose, to see whether the weight-change rule catches the model repeating them. Letters and results go to `evaluation/results/` (not committed).

Errors no rule covers, such as an invented cause, are not counted; the letters are saved so a person can read them.

**First run** (gemini-3-flash-preview, 15 of 20 reports; the rest hit the free tier's rate limit): 131 sentences, and every sentence the rules rejected in the first drafts turned out to be correct. The 5 rejections were false positives in two rules ("liderou a contribuição" read as ambiguous; "aumentamos a exposição … para reduzir a dependência" read as a cut), and one correct sentence was dropped because of it. Both rules were fixed and the sentences added as tests. The run did not include contradicting notes; a full run is pending.

## Roadmap

- [x] Fact model and citation parser
- [x] Validator: six rules per sentence and one on the whole text (required facts)
- [x] Fact builder for quarterly portfolio reports, with Brazilian formatting and derived facts (`brief/prepare.py`)
- [x] Prompt and model call (any OpenAI-compatible endpoint), with rejected sentences sent back to be fixed
- [x] Rendering: citations replaced by formatted values
- [x] Model chooses what to highlight; analyst notes and client profile as context
- [x] CSV processor, with a mapping per source and no guessing on number formats
- [x] Evaluation harness on synthetic portfolios
- [ ] Full evaluation run, per model
- [ ] HTTP API and Docker
- [ ] Demo page

## License

MIT

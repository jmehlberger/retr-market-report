# retr-market-report

**Quarterly multifamily market reports from raw public transfer records, with AI agents that research the deals the rules can't settle.**

Wisconsin publishes every real estate transfer as a Real Estate Transfer Return (RETR). The data is public but messy: condo deeds, LLC shuffles between the same owners, corrections, $0 estate transfers and mistyped unit counts all sit next to real sales. A broker who wants a clean "what sold this quarter" report ends up scrubbing spreadsheets by hand.

This project turns one CSV export into a client-ready PDF and an audit workbook in one command, and it is built to be rerun every quarter.

![Sample report](docs/sample_report.png)

*Rendered from the synthetic fixture in `tests/fixtures`. See [docs/sample_report.pdf](docs/sample_report.pdf).*

## How it works

```mermaid
flowchart LR
    A[RETR CSV export] --> B[Ingest<br/>dedupe, parse, quarter]
    B --> C[Rules engine<br/>hard removals + soft flags]
    C -->|clean sales| F[Metrics]
    C -->|flagged sales| D[Investigator agent<br/>web search + structured finding]
    D --> E[(findings/*.json<br/>cached, versionable)]
    G[overrides.toml<br/>reviewer decisions] --> C
    E --> C
    F --> H[Commentary agent<br/>numeric guardrail]
    F --> I[PDF report]
    H --> I
    F --> J[Audit workbook]
```

**1. Rules engine (deterministic).** Removes what is clearly not an arm's-length sale: condominiums, corrections, filings that declare a relationship, $0 transfers, and deals where buyer and seller share a name, contact or mailing address. Addresses are normalized so `3801 REGENT ST UPPR` and `3801 Regent Street, Upper` match.

It then raises **soft flags** instead of guessing:
- *Possible related parties*: the two sides share a surname, or a chain of shared names and addresses across other filings links them (a breadth-first search over an entity graph built from the whole export).
- *Suspect unit counts*: the legal description covers several addresses or another town, or the price per unit is far outside the typical sale.

**2. Investigator agent.** Each flagged sale goes to Claude with the filing facts and the specific doubt. The agent researches it with web search and must answer through a `submit_finding` tool, so the output is always structured: a related-party probability, a unit estimate with a confidence score, a plain summary and its sources. Findings are cached as JSON, so a deal is researched once and the result can be reviewed in a pull request.

**3. Human in the loop.** `config/overrides.toml` holds reviewer decisions (drop this sale, the real unit count is 48). Overrides beat findings, and findings beat raw filings. A finding below `min_unit_confidence` never changes a number; it only explains a footnote.

**4. Commentary agent with a guardrail.** The model writes the opening commentary from a facts sheet built from the computed metrics. Every number in its draft must appear verbatim in that sheet, otherwise the draft is rejected and retried once, then replaced by a deterministic template. The commentary can be worded by a model but cannot invent a figure.

**5. Outputs.** A two-to-three-page PDF (commentary, headline figures, size and municipality breakdowns, price-per-unit chart, every sale with footnotes) and an Excel audit workbook (every record, why it was kept or removed, the research behind each flag, and a summary tab of live formulas).

Without an API key the whole pipeline still runs offline: flagged sales are kept with footnotes and the commentary comes from the template. CI runs that way.

## Quick start

```bash
git clone https://github.com/jmehlberger/retr-market-report.git
cd retr-market-report
pip install -e ".[agents,dev]"
pytest

# demo on synthetic data, no key needed
retr-report build tests/fixtures/sample_retr.csv --quarter 2026Q4 --no-agents --findings tests/fixtures/findings
```

## Quarterly runbook

1. On the [Wisconsin DOR site](https://tap.revenue.wi.gov/mta/_/), open *Search Wisconsin Property Data*, then Advanced. Filter County **Dane**, Number of Units **5-200**, and a Date Recorded range covering this quarter and the previous one. Select All, Generate Report, download the CSV into `data/raw/`.
2. Research and build:
   ```bash
   export ANTHROPIC_API_KEY=...
   retr-report run data/raw/*.csv --quarter 2027Q1
   ```
3. Skim `out/Sales audit.xlsx` (the Research tab). Record any correction in `config/overrides.toml` and rerun `retr-report build ...`.
4. Send `out/Dane County Multifamily Report 2027Q1.pdf`.

| Command | What it does |
|---|---|
| `retr-report investigate CSV... --quarter Q` | Research new flagged sales and cache the findings |
| `retr-report build CSV... --quarter Q` | Build the PDF and workbook from rules, findings and overrides |
| `retr-report run CSV... --quarter Q` | Both, in order |

Options: `--pulled YYYY-MM-DD` (download date; a quarter ending later is marked preliminary), `--no-agents`, `--force` (re-research), `--config`, `--out`.

## Configuration

`config/dane_multifamily.toml` sets the county, unit range, branding, screening thresholds, `flagged_policy` (`keep` with footnotes, or `hold` for review) and the model. Copy it to report on another county or asset size.

## Layout

```
src/retr_report/
  ingest.py          parse and de-duplicate RETR exports
  entities.py        name/address normalization, entity graph, display text
  rules.py           removals, soft flags, resolution by findings and overrides
  metrics.py         quarter figures; the single source for every number shown
  findings.py        finding cache (JSON) and reviewer overrides (TOML)
  agents/
    investigator.py  web-search research agent with a structured tool output
    commentator.py   commentary agent + numeric guardrail + template fallback
    llm.py           optional client; absent key means offline mode
  render/            PDF (reportlab) and audit workbook (openpyxl)
  cli.py
config/              report settings and reviewer overrides
tests/               rule, agent (fake client) and end-to-end tests on synthetic data
scripts/make_sample_data.py   regenerates the synthetic fixture
```

## Data and privacy

Real RETR exports name private individuals, so `data/raw/`, `data/findings/` and `out/` are git-ignored. Everything in the repo is synthetic. The state's data is informational and not guaranteed accurate; the report says so.

## Results on real data

On a Dane County export covering July 1 to December 17, 2026 (48 records), the rules removed 22 non-arm's-length transfers. Among them was a filing marked "no relationship" where buyer and seller shared an address and contact. The rules flagged 6 of the remaining 26 sales. Research resolved one unit count outright: a 24-unit filing actually covered two 24-unit buildings, which moved that sale from $200,000 to $100,000 per unit. The other five were kept with footnotes and their confidence recorded.

## License

MIT

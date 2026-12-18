# retr-market-report

**Quarterly multifamily market reports from raw public transfer records, with AI agents that research the deals the rules can't settle.**

Wisconsin publishes every real estate transfer as a Real Estate Transfer Return (RETR). The data is public but messy: condo deeds, LLC shuffles between the same owners, corrections, $0 estate transfers and mistyped unit counts all sit next to real sales. A broker who wants a clean "what sold this quarter" report ends up scrubbing spreadsheets by hand.

This project turns one export into a client-ready PDF and an audit workbook. Rules clear out what is obviously not a sale, AI agents research what looks off, and a person makes the final call on every outlier through a small web app. It is built to be rerun every quarter.

## The web app

`retr-report serve` opens a four-step page in your browser:

1. **Upload** the RETR export (.csv, or .xlsx if it was saved from Excel).
2. **Review the outliers.** Each questionable sale is a card: the facts, why it was flagged, the research behind it, and a suggested answer. You include or exclude it, correct the unit count, and leave a note. Records the rules removed are listed too, and any of them can be put back. Nothing goes into the report until every outlier has an answer, and answers are saved, so next quarter only new deals are asked about.
3. **Name and describe** the report: title, prepared by, contact line, quarter, and the opening commentary. Type your own, or have it drafted from the numbers (by the commentary agent when a key is set).
4. **Explore and download.** A dashboard of the quarter: KPI cards with six-month sparklines and quarter-over-quarter trends, monthly volume, volume by municipality, price per unit by property, and a searchable, sortable sales table. A size filter (5–9, 10–24, 25–200 units) updates every number and chart in place. Then download the PDF and the audit workbook.

![Reviewing outliers](docs/app_review.png)

![Report dashboard](docs/app_dashboard.png)

The page is one HTML file with no build step (Tailwind, Chart.js and Lucide from a CDN, Jost and Inter from Google Fonts), with light and dark themes. It needs an internet connection for those assets; the data never leaves your machine.

![Sample report](docs/sample_report.png)

*Screens and report rendered from the synthetic fixture in `tests/fixtures`. See [docs/sample_report.pdf](docs/sample_report.pdf).*

## How it works

```mermaid
flowchart LR
    A[RETR CSV export] --> B[Ingest<br/>dedupe, parse, quarter]
    B --> C[Rules engine<br/>hard removals + soft flags]
    C -->|clean sales| F[Metrics]
    C -->|flagged sales| D[Investigator agent<br/>web search + structured finding]
    D --> E[(findings/*.json<br/>cached, versionable)]
    W[Web app review<br/>include / exclude / units] --> G
    G[decisions.json + overrides.toml<br/>reviewer decisions] --> C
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

**3. Human in the loop.** Every flagged sale needs a person's answer before a report is built. The web app turns findings into suggested answers (include with 48 units; exclude, 85% likely related) and the reviewer accepts, changes or rejects them. Answers land in `data/decisions.json`. Hand-written decisions can also go in `config/overrides.toml`. Decisions beat findings, and findings beat raw filings. A reviewer can also overrule a hard rule and put a removed record back.

**4. Commentary agent with a guardrail.** The model writes the opening commentary from a facts sheet built from the computed metrics. Every number in its draft must appear verbatim in that sheet, otherwise the draft is rejected and retried once, then replaced by a deterministic template. The commentary can be worded by a model but cannot invent a figure.

**5. Outputs.** A two-to-three-page PDF (commentary, headline figures, size and municipality breakdowns, price-per-unit chart, every sale with footnotes) and an Excel audit workbook (every record, why it was kept or removed, the research behind each flag, and a summary tab of live formulas).

Without an API key the whole pipeline still runs offline: flagged sales are kept with footnotes and the commentary comes from the template. CI runs that way.

## Quick start

```bash
git clone https://github.com/jmehlberger/retr-market-report.git
cd retr-market-report
pip install -e ".[agents,dev]"
pytest

# the web app (opens a browser tab); upload tests/fixtures/sample_retr.csv to try it
retr-report serve

# or the command line, on synthetic data, no key needed
retr-report build tests/fixtures/sample_retr.csv --quarter 2026Q4 --no-agents --findings tests/fixtures/findings
```

## Quarterly runbook

1. On the [Wisconsin DOR site](https://tap.revenue.wi.gov/mta/_/), open *Search Wisconsin Property Data*, then Advanced. Filter County **Dane**, Number of Units **5-200**, and a Date Recorded range covering this quarter and the previous one. Select All, Generate Report, download the CSV into `data/raw/`.
2. Run `retr-report serve`, upload the CSV, answer the outlier questions (click *Research with AI* on any you're unsure of), fill in the details, build.
3. Send the PDF.

The same flow without the page: `retr-report run data/raw/*.csv --quarter 2027Q1`, then record answers in `config/overrides.toml` and rerun `retr-report build ...`.

| Command | What it does |
|---|---|
| `retr-report investigate CSV... --quarter Q` | Research new flagged sales and cache the findings |
| `retr-report build CSV... --quarter Q` | Build the PDF and workbook from rules, findings and overrides |
| `retr-report run CSV... --quarter Q` | Both, in order |
| `retr-report serve` | The web app (localhost only; `--port`, `--no-browser`, `--no-agents`) |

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
  findings.py        finding cache (JSON) and reviewer decisions (JSON from the app, TOML by hand)
  review.py          outlier questions and suggested answers for the reviewer
  web/               local web app: stdlib HTTP server + one HTML page, no build step
  agents/
    investigator.py  web-search research agent with a structured tool output
    commentator.py   commentary agent + numeric guardrail + template fallback
    llm.py           optional client; absent key means offline mode
  render/            PDF (reportlab) and audit workbook (openpyxl)
  cli.py
config/              report settings and reviewer overrides
tests/               rule, agent (fake client), web API and end-to-end tests on synthetic data
scripts/make_sample_data.py   regenerates the synthetic fixture
```

## The client report

The PDF is laid out like an editorial print piece rather than a spreadsheet export. A cover page carries one large tracked word over an inset panel with an accent bar; the panel's artwork is drawn from the data itself (one bar per recorded sale, last quarter in gray, this quarter in the accent), or a photo if one is configured. Inside: section titles hanging off an accent bar, two-tier tracked labels, large light figures against the prior quarter, a monthly volume chart, breakdowns by building size and municipality, price per unit against the median, and every recorded sale with buyer and seller. Footnotes explain any sale that was questioned, and a short methodology closes it out.

One type family runs through it (Jost, a geometric face in the Futura tradition, SIL Open Font License, embedded from `src/retr_report/render/fonts` with tabular digits baked in so every column of numbers lines up).

## Theming

The dashboard and the PDF read the same `[theme]` settings: accent colour, accent-as-text colour, the cover word, and optionally a cover photo, a PNG logo and a brokerage disclaimer. A real company's details go in `config/dane_multifamily.local.toml`, which is git-ignored and overrides the main config; see `config/dane_multifamily.local.example.toml`. The public repository stays generic.

## Data and privacy

Real RETR exports name private individuals, so `data/` (exports, findings, decisions) and `out/` are git-ignored. The web app binds to localhost only, and the API key stays in the server process, never in the page. Everything in the repo is synthetic. The state's data is informational and not guaranteed accurate; the report says so.

## Results on real data

On a Dane County export covering July 1 to December 17, 2026 (48 records), the rules removed 22 non-arm's-length transfers. Among them was a filing marked "no relationship" where buyer and seller shared an address and contact. The rules flagged 6 of the remaining 26 sales. Research resolved one unit count outright: a 24-unit filing actually covered two 24-unit buildings, which moved that sale from $200,000 to $100,000 per unit. The other five were kept with footnotes and their confidence recorded.

## License

MIT

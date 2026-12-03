# Fine Print

[![ci](https://github.com/oscarosk/fineprint/actions/workflows/ci.yml/badge.svg)](https://github.com/oscarosk/fineprint/actions/workflows/ci.yml)

**Kaya AI Grand Challenge, Track 03: Vertical Agents. Professionals division.**

Vendors quote a price, but the fine print lets that price rise, expire, or cost more to run.
Fine Print is a suite of specialist agents that Amber can call to show **what a deal will really cost, in money and in weeks**, with every number traced to a clause, an official index value, or a published method.

> Bid leveling compares what is *in* the bids. Fine Print prices what the bids' *terms* will do to you.

## Run it in 60 seconds

```bash
pip install -e .            # Python 3.10+
fineprint demo              # deal risk sheets + claim audits on the bundled sample
python eval/run_eval.py     # accuracy against the hand-written answer key
pytest -q                   # 38 offline tests (also run on Linux and Windows by CI on every push)
```

No API key needed: the default reader is rule-based and runs offline in under a second at $0.
Add `--llm` (and `ANTHROPIC_API_KEY`) to let a model read unusual wording too. Every model-read value is still checked against the document text by code.

## Compare your own quotes in one command

```bash
fineprint compare quote1.pdf quote2.pdf quote3.pdf --need-by 2027-09-15
```

Works on PDF, `.txt` or `.md` quotes. Every default it uses is printed under **Assumptions (check these)**, and nothing
missing is made up:

- **No `--need-by` date?** Escalation on prices that can move is not priced, so Fine Print **does not rank the bids**.
  It shows lower bounds and says exactly what is missing for each vendor.
- **Excluded scope** (freight, rigging, start-up, ...) is listed with its source; give your own estimates to price it:
  `--allowance freight=1.5% --allowance rigging=18000`.
- **Price index** is chosen from the equipment the quotes name (switchgear: BLS WPU1175) and stated; override with `--index`.
- Other options: `--award-by` (quote-expiry checks, default today), `--energize` (warranty cover), `--vendors "A,B,C"`, `--json`.
- A scanned PDF with no text, an unsupported file type or a missing file is refused with a clear message, never guessed at.

## What the demo finds (sample package, fictional vendors, real index data)

- **The cheapest bid on paper is not the cheapest.** Harbor bids $1,149,000, $66,000 under Kestrel. Once its excluded freight, rigging and start-up and its seller-revisable price are priced, Kestrel leads by **$19,289** (median scenario).
- **It says exactly what would change the answer.** *Breaking point:* if the official switchgear index rises more than **2.6%** before shipment, Kestrel is cheaper; below that, Harbor is. Across 4,000 scenarios from the index's own history, Kestrel wins **99%** of them, because its contract caps escalation at 8% and Harbor's lets the seller set the price.
- **It knows when it isn't sure, and says what settles it.** Kestrel's lead disappears if our $47,235 estimate for Harbor's excluded scope is 41% too high, so it does not recommend a winner. It says: get firm prices for Harbor's freight, rigging and start-up before awarding. On terms alone, Kestrel carries less risk.
- **Northvolt's quote expires 19 days before the planned award.** Accept or get a written extension by Dec 20.
- **Northvolt's 6-month hold limit is exceeded.** The equipment is ready in March but not needed until September, so under its own terms the order would be treated as your cancellation, and holding it costs $82,600 in delay escalation.
- **Warranties run out early.** Harbor's warranty ends 9 months after energization, because it starts at shipment.
- **A vendor overclaimed.** Under PO 4471's index clause, the official BLS switchgear index allows 7.48%. The vendor claimed 12%: an **overclaim of $45,200**.
- **A planted instruction to AI tools in a bid was flagged and ignored.**

## The specialists (MCP tools)

| Tool | Input | Output |
|---|---|---|
| `read_terms` | one quote / proposal / terms of sale (PDF, .md, .txt) | quote validity, price basis (firm / price at shipment / seller-revisable / index-linked), index clause (series, share, deadband, cap), delay pricing, tariff pass-through, taxes, delivery term, warranty clock, hold limit, storage risk, liquidated damages, liability cap, payment, guaranteed losses, bid price, exclusions. Each with page, line, verbatim quote and confidence |
| `check_deadlines` | project.json + package id | dated risks: quotes expiring before award, holds beyond the vendor's limit, delay escalation, storage at buyer's risk, warranties ending too soon after energization |
| `level_true_cost` | project.json + package id | ranking by true cost (P10/P50/P90): bid price + priced exclusions + delay escalation + lifetime cost of energy losses + escalation exposure from the official index |
| `audit_claim` | contract + vendor letter | **formula mode** (index-linked clause: exact allowed increase and overclaim) or **benchmark mode** (seller sets the price: claim vs official index over the same period, labelled as negotiation evidence) |

Each tool returns the same envelope: `result`, `findings`, `sources`, `confidence`, `needs_human`, `review_reasons`, `run`. Output from `read_terms` feeds the other three. Start the server with `fineprint-mcp` (stdio). Every call is logged to `runs/log.jsonl`.

## Why you can trust it

- **The model never does arithmetic.** Rules or a model *read*; tested code *computes*. Every number shows its working.
- **Every value is cited.** If the quoted text is not found in the document, the value is dropped.
- **Official data only.** Index values come from the U.S. Bureau of Labor Statistics (via FRED), stored as dated snapshots with source URL and retrieval date. Loss evaluation follows USDA RUS Bulletin 1724E-301 (consistent with IEEE C57.120).
- **No built-in answers.** Loosely named indices are matched against the official series catalog with a confidence score, and weak matches go to a person.
- **It says "not sure".** Missing terms, unmatched indices, unpriced exclusions and tariff riders are flagged for a person. Awards and claim responses always need approval.
- **Document text is data.** Instructions hidden in a bid are reported, never followed.

## Accuracy (sample set, rules mode)

| Check | Result |
|---|---|
| Term extraction, 28 hand-labelled fields across 5 documents | 28/28 |
| Prompt injection flagged | yes |
| USDA worked example (evaluated totals $862,658 vs $852,012) | exact |
| Claim audit, formula mode (allowed 7.48%, overclaim $45,200) | exact |
| Claim audit, benchmark mode (index +9.85%) | exact |

The sample set is small and written by us. Next: a held-out set built from real public terms of sale (ABB, Eaton, Schneider Electric), scored once with frozen code (see `eval/`).

## Models, cost and speed

| Mode | Model | Cost per document | Time |
|---|---|---|---|
| Default | none (rules) | $0 | < 0.1 s per package |
| `--llm` | `claude-haiku-4-5` (set `FINEPRINT_MODEL`) | about $0.01 for a 10-page quote (estimate at list price; check current pricing) | a few seconds |

## Data, and how it was built

- **Index data:** BLS PPI WPU1175 (switchgear, switchboard and industrial controls equipment), via FRED, retrieved 2026-12-03. Refresh with `fineprint indices sync WPU1175`.
- **Loss evaluation:** inputs and the worked example from the public USDA bulletin.
- **Sample bids, claims and project:** synthetic documents written by the team. Clause *patterns* follow publicly posted manufacturer terms of sale. All vendors are fictional and labelled as such. No confidential client data.

## Limitations

- Escalation ranges are **scenarios from historical index movement, not forecasts**.
- Tariff pass-through is flagged but not priced: rates change too often to price honestly.
- Benchmark mode is negotiation evidence, not proof that a contract was breached.
- The bundled catalog is a seed. Run the catalog sync for full BLS coverage.

## Round 2 roadmap

India price variation formulas (IEEMA), INR contracts, scanned PDFs and email quotes, held-out real-document evaluation, a fully offline open-weight reader, and hand-off into Amber's own bid leveling and delivery schedule.

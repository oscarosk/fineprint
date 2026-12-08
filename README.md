# Fine Print

[![ci](https://github.com/oscarosk/fineprint/actions/workflows/ci.yml/badge.svg)](https://github.com/oscarosk/fineprint/actions/workflows/ci.yml)

**Kaya AI Grand Challenge, Edition 2 · Track 03: Vertical Agents · Professionals division.**
**Challenge: bid leveling, deepest on the commercial conditions that decide the award.**

[![Fine Print: a quote marked up with the terms that change its real cost, each with page and line](docs/images/landing.png)](https://fineprint-r02i.onrender.com)

**Watch:** [4-minute demo video](https://youtu.be/5REBmYDWZUc) · **Try it:** [hosted page](https://fineprint-r02i.onrender.com) (first visit may take ~1 minute to wake) · **Evidence:** every accuracy number below is measured on real public bid documents (city and town records), not generated ones: 150 values, 147 right, 1 wrong, none invented.

Bids are in. Which one do you award, and what do you do before you sign? The lowest bid is often not the lowest: one
leaves out freight and start-up, another lets the seller reprice before delivery, a third expires before you can award
it, or its "14 weeks" starts only after drawing approval. Fine Print is a suite of specialist agents that Amber calls
to make that decision with a buyer:

1. **Read** every bid's terms and scope, each value cited to the bid's own page and line.
2. **Price** what the fine print does to cost and arrival: exclusions, escalation from the official index, tariffs, delay.
3. **Decide**: an award, or a provisional one with **the one question that settles it**, and a hand-off when it is close.
4. **Act**: what to ask each vendor for, ranked by the money at stake; the smallest concession that would change the
   award; a draft letter per vendor; and a calendar of every date to act on.

> Other agents say "negotiate before award". Fine Print says what to negotiate, what each ask is worth, and which
> concession would change the winner.

## For judges: two minutes

1. **Open [the hosted page](https://fineprint-r02i.onrender.com)**, press **Start the walkthrough**, or switch to
   **Your quotes** and drop in your own PDF, Excel, Word or scanned quotes (rupee quotes work too). Rules only, $0,
   files deleted after the answer.
2. **Or one command:** `pip install -e . && fineprint demo` (Python 3.10+, no API key). From your own bid files to an
   award memo (cost ranking, pre-qualification, spec check, what to settle): `fineprint award bid1.pdf bid2.pdf --award-by 2026-03-10`.
   **Attach it to an agent** (Claude Code shown; any MCP host works): `claude mcp add fineprint -- fineprint-mcp`
3. **Check the evidence:** three blind tests on real public bid sets, first runs reported as they came out, including one with wrong values
   ([Glenwood Springs](eval/blind/RESULTS.md), [Bluffton](eval/blind2/RESULTS.md), [Hamburg and Tupelo](eval/blind3/RESULTS.md); the
   second and third keyed by an agent that never saw the code); a [judge-style test](eval/judgesim/RESULTS.md) on four new quotes in four
   formats (first run 32 of 36 fields, 0 wrong) and a [second one](eval/judgesim2/RESULTS.md) on four more, including a rupee
   quote (first run 22 of 41, 0 wrong; 40 of 41 after general fixes); a [confidence check](eval/calibration/RESULTS.md) that says plainly
   the score does not yet separate right from wrong; the [scorecard](docs/SCORECARD.md) has every number and how to re-run it.

## The 30-second version, on real documents

The City of Glenwood Springs, Colorado, asked for 15 kV switchgear in 2026 and published the four quotes it received.
Fine Print reads them in about 3 seconds, offline, at $0:

- **Two quotes state two different prices** (Rexel by $60, Western United by $178,863 between its bid form and its own
  total). Neither price is used to rank until the vendor says which one binds.
- **Border States' quote had already lapsed** before the award date: hold, ask for a written extension.
- **Three quotes give lead times of 24–34 weeks, shorter than the public market range for 15 kV gear (52–80 weeks):**
  each of those vendors is asked to confirm its slot in writing. Rexel gives none and is asked for one.
- **Provisional award: Wesco**, with the one question that would change it. **Wesco is the vendor the city actually chose.**

Every one of those statements links to the page and line it came from. The same happened on a second real package
(Bluffton, SC): the provisional leader was the bid the town approved.

## What it looks like

| | |
|---|---|
| [![Read: every term cited to its page and line](docs/images/step1_read.png)](docs/images/step1_read.png) **1 · Read.** Every term in every quote, highlighted in the quote itself, with page and line. | [![Price: the official index moves and the order changes](docs/images/step2_price.png)](docs/images/step2_price.png) **2 · Price.** The official BLS index, 110 real historical stretches, and the breaking point where the winner changes. |
| [![Decide: too close to call, handed to a person](docs/images/step3_decide.png)](docs/images/step3_decide.png) **3 · Decide.** An award, a provisional one with the question that settles it, or "too close to call" with a hand-off. | [![Act: asks ranked by money, draft letters, calendar](docs/images/step4_act.png)](docs/images/step4_act.png) **4 · Act.** What to ask each vendor for, ranked by money; the concession that flips the award; letters; a calendar. |
| [![Can each bidder be awarded: pass, flag or fail](docs/images/prequal_card.png)](docs/images/prequal_card.png) **Pre-qualification.** Pass, flag or fail per bidder, every cell cited; a sanctions list is screened only if you supply it. | [![When will it really arrive: quoted vs market lead time](docs/images/arrival_card.png)](docs/images/arrival_card.png) **Lead time.** Each quote against the public market range, P10/P50/P90 and arrival dates against the need-by date. |

## How Fine Print meets the brief

| The brief asks each specialist to… | Fine Print | Check it |
|---|---|---|
| Be callable by another agent and work on its own | 12 MCP tools (stdio or HTTP), each standalone; `award_package` runs them as one chain | `fineprint-mcp`, `python scripts/amber_demo.py` |
| Take structured input, return structured output | One envelope for every tool: result, findings, sources, confidence, needs_human, review reasons, run cost | `fineprint/schema.py` |
| Show its sources for every answer | Page, line and the exact words for every value; index series and URLs for every market figure | any `--json` output |
| Give a confidence score and hand off when unsure | Confidence per value and per answer; withheld rankings, "too close to call", "not stated", "not run" | the Decide step |
| Never make things up | A value whose quote is not in the document is dropped; silence is never filled in; 0 invented across 150 real values | [scorecard](docs/SCORECARD.md) |
| Contain no built-in answers, work on unseen inputs | Three blind tests on real public bids, keys written before the first run, first runs published | [blind tests](eval/blind/RESULTS.md) |
| Be easy to run; name models, cost and time | `pip install -e . && fineprint demo`; rules mode $0 and about 3 s for four quotes; Claude Haiku 5.5 optional at about $0.001 a quote | [Try it](#try-it) |
| Use shared data formats across the suite | Terms feed scope, deadlines, cost, pre-qualification and lead time; their outputs feed the award memo | [The suite](#the-suite-nine-specialists-one-data-format-one-call-from-bids-to-an-award-memo) |
| Private deployment | Rules mode runs offline, and every published accuracy number was measured that way; a local model through Ollama is optional | [Private deployment](#what-track-03-asks-for-and-what-fine-print-covers) |

### What Track 03 asks for, and what Fine Print covers

Fine Print goes deep on the commercial half of procurement rather than wide. Each tool is an MCP tool with the same
envelope (result, findings, sources, confidence, needs_human), so other specialists can sit beside it.

| Track 03 specialist | Fine Print | Tool |
|---|---|---|
| Bid leveling | **Yes, deepest**: true cost with exclusions, escalation from official indices, tariffs, delay and losses; provisional award and the one question that settles it | `level_true_cost`, `compare_quotes` |
| Schedule and delivery risk | **Partly**: quoted lead time (and when it starts) against the need-by date, quotes expiring before award, hold limits, storage risk, warranty ending before energization | `check_deadlines` |
| Spec and submittal compliance | **Yes, ratings and standards**: amperes by part, kA, kV class, BIL, kVA, phases, Hz, NEMA type, IEEE/ANSI/UL/IEC standards (UL 891 offered for UL 1558 is a deviation), bus material, named products; scope against the RFQ's list. A model number is never taken as a rating. Tested on a real scanned spec against four real quotes with an independent key: 0 wrong ([results](eval/compliance/RESULTS.md)) | `check_compliance`, `check_scope` |
| Lead time prediction | **Yes, as honest ranges**: each vendor's quoted lead time (and when its clock starts) against the public market range for that equipment (Wood Mackenzie surveys, contractor slot data and supplier tables, each with source, date and URL in `fineprint/data/lead_times.json`), a P10/P50/P90 planning range, arrival dates and the point at which each bid misses the need-by date. A quote shorter than the whole market is flagged for written confirmation. The points are planning points, not fitted probabilities: there is no delivery history behind them, and the result says so | `forecast_lead_time` |
| Vendor pre-qualification | **Yes, from the bid and the RFQ**: whose terms govern (its own, the buyer's, both, or neither), quote open at the award date, listed exceptions, insurance, bonding, licence, references, signature and contact, each cited; what the RFQ requires and whether each bid addresses it; a name screen against a sanctions or debarment list you supply (OFAC SDN, SAM.gov), with near matches sent to a person. Against the real OFAC SDN file as downloaded (21,968 names and aliases): 0 of 29 honest bidders flagged, 3 of 3 listed names caught ([results](eval/screening/RESULTS.md)). On 14 real bids: whose terms govern read right 14 of 14 (developer key, not blind: [results](eval/prequal/RESULTS.md)) | `prequalify_vendor` |
| Product, vendor discovery | No | |
| Private deployment | **Yes, two ways**: rules mode runs fully offline at $0, and **every accuracy number in this README was measured in that offline mode**, so the private version is the measured version, not an approximation of a cloud one (`docker build -t fineprint . && docker run -p 7860:7860 fineprint` is the one-command private deployment); or the model reader runs on a model on your own machine (`FINEPRINT_LLM_PROVIDER=local`: Ollama or any OpenAI-compatible server), with the same rule that a value whose quote is not in the document is dropped. Tested against a stand-in server; accuracy with a local model is not measured yet | `fineprint web`, Docker |
| Bids to an award memo, one call | Cost ranking, pre-qualification and spec check joined: who leads, whether that bidder can be awarded on what its bid shows, the next bidder if the leader is on hold, and what to settle first. The winner comes from the cost ranking, never a model | `award_package` |
| Beyond the list | Negotiation brief with letters; audit of a vendor's price-increase claim; draft letters never sent | `negotiation_brief`, `audit_claim` |

## Try it

- **Upload your own quotes, nothing to install:** [the hosted page](https://fineprint-r02i.onrender.com) (free hosting: the first visit after a quiet spell
  takes about a minute to wake). It reads files with rules only, no model, and deletes them when the answer is sent; use
  public or test documents there, and run it on your own machine for confidential quotes.
- **Nothing to install:** [the read-only demo](https://oscarosk.github.io/fineprint/demo/) walks through the bundled sample
  bids (fictional vendors) in four steps:
  1. **Read:** each quote's own text with the clauses Fine Print found highlighted, page and line.
  2. **Price:** a slider for how far the official price index moves before shipment. The bids re-rank as you drag,
     the winner flips at the breaking point, and dots show what the index really did over periods of the same length.
  3. **Decide:** the verdict, or the one question that settles it.
  4. **Act:** switch on the concession that would change the award and watch the order move, then read the letters.
  The curves are the engine's own; the page computes nothing of its own.
- **On your own quotes, in your browser:** `pip install -e .` then `fineprint web`, and drop in PDF, Excel, Word, CSV
  or text quotes. It runs on your machine, rules only: no model, no network, and the uploaded files are deleted when
  the answer is sent.
- **Hosted:** the page above runs on Render from `render.yaml`. The `Dockerfile` runs the same page anywhere: `docker build -t fineprint . && docker run -p 7860:7860 fineprint`.
  `render.yaml` deploys it as a free Render web service in one step, and `deploy/huggingface/` holds a Hugging Face Space
  version (Docker Spaces need a paid Hugging Face plan since July 2026). CI builds both images and uses the page on every push.

The page calls the same specialists as the MCP server; it is the buyer's view of what Amber gets.

## Run it in 60 seconds

```bash
pip install -e ".[dev]"     # Python 3.10+ (".[dev,llm]" to add the optional model reader)
fineprint demo              # deal risk sheets + claim audits on the bundled sample
python eval/run_eval.py     # accuracy against the hand-written answer key
pytest -q                   # 138 offline tests (also run on Linux and Windows by CI on every push)
```

No API key needed: the default reader is rule-based, runs offline and costs $0. Install `.[llm]` and add `--llm` (and `ANTHROPIC_API_KEY`)
to let a model read unusual wording too. Every model reading is checked against the document text by code, and a value
only the model found is shown for review, never priced.

## Re-run every test

Each test prints its score, so any number in this README can be checked. Three run straight from a clone:

```bash
python eval/run_eval.py              # sample bids against the hand-written answer key
python eval/judgesim/run.py          # judge-style test 1: email, Word, Excel and PDF quotes
python eval/judgesim2/run.py         # judge-style test 2: rupee proposal, generator, transformer, UPS
```

The others read real vendor documents from public records. Those belong to the suppliers and buyers, so they are not
committed. Each test's folder says where to download them:

```bash
python eval/judge/run.py             # Holland and Greencove proposals; links in eval/judge/key.json
python eval/blind/split.py && python eval/blind/run.py   # Glenwood Springs: downloads the city's PDF, then scores
python eval/blind2/run.py            # Bluffton quotes; see eval/blind2/README.txt
python eval/blind3/run.py            # Hamburg and Tupelo quotes; see eval/blind3/README.txt
python eval/calibration/run.py       # accuracy by confidence band, over the four tests above
python eval/screening/run.py sdn.csv # OFAC's SDN list, downloaded fresh from OFAC
```

## Compare your own quotes in one command

```bash
fineprint compare bids/ --rfq rfq.pdf --need-by 2027-09-15          # a folder of quotes, scope list read from the RFQ
fineprint compare a.pdf b.xlsx c.docx --scope "freight,start-up,training" --delay-cost 50000
fineprint compare bids/ --xlsx leveling.xlsx                       # the leveling as an Excel workbook
```

Works on PDF, Excel (`.xlsx`), CSV, Word (`.docx`), `.txt` or `.md` quotes, given one by one or as a folder. Every
default it uses is printed under **Assumptions (check these)**, and nothing missing is made up:

- ****An Excel workbook an estimator can keep working in** (`--xlsx`, or the download on the web page): bids side by side, every
cost component as a blue input cell with its source in a note, totals, ranks and gaps as live formulas (change an allowance
and the bids re-level), plus the scope, every term with its exact words, the asks and the findings.

It always answers.** When costs are still unknown it gives a **provisional award**: the bid that leads on every
  cost that can be priced, what could still change that, and **the one question that settles it**. An open cost on a
  bid that already trails can only make it costlier, so only the leader's own open costs, a price that could still
  fall, or a bid whose price is in doubt can change the award. When none can, it says so and ranks.
- **Arrival is part of the decision.** Every bid gets an arrival date from its own lead time or ship date. With
  `--need-by`, late arrivals are flagged; with `--delay-cost` (what a week of lateness costs you), they are priced.

- **What each bid leaves out** is shown side by side: *left out*, *extra cost* (priced as an option, with the bid's own
  price when it gives one), *your job* (the bid makes it the buyer's responsibility), *included* or *not said*.
  "Not said" is never guessed: the vendor is asked.
- **Excluded scope is priced** from your estimate (`--allowance freight=1.5% --allowance rigging=18000`), else from the
  bid's own price for it, else from what the other bidders priced it at (an estimate, each cited). Items every bid
  leaves out do not change the order and are not priced.
- **No `--need-by` date?** Prices that can move are priced up to each vendor's own quoted shipment (award plus its
  lead time, or a stated ship date). A bid with neither keeps its escalation open, and that is said.
- **Price index** is chosen from the equipment the quotes name (switchgear: BLS WPU1175) and stated; override with `--index`.
- Other options: `--award-by` (quote-expiry checks, default today), `--energize` (warranty cover), `--vendors "A,B,C"`, `--json`.
- A scanned PDF is read with OCR (Tesseract; included in the Docker image) and every reading from it is marked for checking
  against the page; without OCR tools, scanned pages are reported, never silently empty. An unsupported file type or a
  missing file is refused with a clear message, never guessed at.
- Quotes in rupees are compared in rupees (₹, lakh/crore, GST, FOR / Ex-works, IEEMA price variation ceilings, day-first
  dates). Bids far apart in price are flagged: summed alternates, other quantities or missing scope.

## What the demo finds (sample package, fictional vendors, real index data)

- **It says what to negotiate.** If Harbor agrees to include its freight, rigging and start-up at no extra charge, it
  becomes cheapest: worth about $47,235 against a $19,289 gap. That is the smallest concession that changes the award.
  Each vendor gets a draft letter that quotes its own clauses, never the buyer's estimates.
- **The cheapest bid on paper is not the cheapest.** Harbor bids $1,149,000, $66,000 under Kestrel. Once its excluded
  freight, rigging and start-up and its seller-revisable price are priced, Kestrel leads by **$19,289** (median scenario).
- **It says what would change the answer, in money.** *Kestrel is cheapest only if switchgear prices rise more than 2.6%
  before shipment.* In the official record, switchgear prices rose that much in 70 of 110 real 11-month periods since
  2016 (64%); simulated from the last 36 months, Kestrel is cheaper in 99% of scenarios, because its contract caps
  escalation at 8% and Harbor's lets the seller set the price.
- **It knows when it isn't sure, and says what settles it.** Kestrel's lead disappears if the $47,235 estimate for
  Harbor's excluded scope is 41% too high, so it does not recommend a winner: get firm prices for Harbor's freight,
  rigging and start-up before awarding. On terms alone, Kestrel carries less risk.
- **Tariffs, in dollars.** Harbor passes new duties to the buyer and ships from Monterrey (Mexico): each 10 points of
  new duty would add about $114,900. Not forecast, not added to the true cost; shown so the buyer can ask for a cap.
- **Northvolt's quote expires 19 days before the planned award**, and its 6-month hold limit is exceeded: holding the
  order until it is needed costs $82,600 in delay escalation.
- **Warranties run out early.** Harbor's warranty ends 9 months after energization, because it starts at shipment.
- **After award, a vendor overclaimed.** Under PO 4471's index clause, the official BLS index allows 7.48%. The vendor
  claimed 12%: an **overclaim of $45,200**.
- **A planted instruction to AI tools in a bid was flagged and ignored.**

## The suite: nine specialists, one data format, one call from bids to an award memo

Each specialist works standalone and is a Model Context Protocol (MCP) tool (`fineprint-mcp`, stdio). Each returns the
same envelope: `result`, `findings`, `sources`, `confidence`, `needs_human`, `review_reasons`, `run`. One specialist's
output feeds the next.

```
            read                 price                     decide                       act
quote files ─► read_terms ─┬─► check_scope ──────┐
                           ├─► check_deadlines ──┼─► level_true_cost ─► negotiation_brief ─► letters, calendar
                           └─► official index ───┘    (award, or provisional + the question that settles it)
                           ├─► forecast_lead_time ─┐
                           └─► prequalify_vendor ──┴─► award_package: one call, bids to award memo
everything at once: compare_quotes          after award, the same engine: audit_claim
```

| Tool | Question it answers | Output |
|---|---|---|
| `read_terms` | What does this quote commit to? | validity, price basis (firm / price at shipment / seller-revisable / index-linked), index clause (series, share, deadband, cap), delay pricing, tariff pass-through, origin, taxes, delivery term, warranty clock, hold limit, storage risk, liquidated damages, liability cap, payment, lead time, bid price, exclusions. Each with page, line, verbatim quote and confidence; proposal pages win over attached boilerplate, and contradictions are flagged |
| `check_scope` | What does each bid leave out? | item-by-bid matrix (your checklist, or every item any bid mentions), each cell cited; scope gaps; items the vendor says are "not needed" sent to an engineer; bonds and samples not offered |
| `check_compliance` | Does each bid meet the specification? | requirement-by-bid matrix: meets / does not meet / unclear / not said, each cell citing the spec line and the bid's own words; lines no rule can compare listed for a person; also run by `fineprint compare --rfq` or `--spec`, `fineprint comply`, and the page when an RFQ is added |
| `check_deadlines` | Which terms will cost time? | quotes expiring before award, lead time vs need-by, holds beyond the vendor's limit, delay escalation, storage at buyer's risk, warranties ending too soon after energization |
| `level_true_cost` | Which bid is really cheapest? | ranking by true cost (P10/P50/P90): bid price + priced exclusions + delay escalation + lifetime cost of energy losses + escalation exposure from the official index; breaking point; too-close-to-call hand-off; tariff sensitivity |
| `audit_claim` | Is this price increase allowed? | **formula mode** (index-linked clause: exact allowed increase and overclaim) or **benchmark mode** (seller sets the price: claim vs official index over the same period, labelled as negotiation evidence) |
| `negotiation_brief` | What do we ask for before signing? | every ask ranked by the money at stake (median and P90), the smallest concession that would change the award, each term against seven manufacturers' standard terms, a draft letter per vendor that quotes only its own words (never sent), and an `.ics` calendar of every date to act on |
| `prequalify_vendor` | Can we award to this bidder, on what its bid shows? | per bidder, cited: whose terms govern, quote open at award, exceptions, insurance, bonding, licence, references, signature, contact; the RFQ's requirements and whether each bid addresses them; a name screen against a list you supply. Status: hold, conditional (what to settle), or clear on what the bid shows. Never "passed" on a list it was not given |
| `compare_quotes` | All of the above from raw files | the leveling result plus the scope matrix, in one call |
| `forecast_lead_time` | How long will it really take, and how sure can we be? | per bid: quoted lead time (cited, with its start), the public market range for the equipment (cited, dated), P10/P50/P90 planning weeks, arrival dates from award (plus approval and transit weeks), and which point misses the need-by date |
| `award_package` | Bids to an award memo | `compare_quotes` + `prequalify_vendor` + `forecast_lead_time` + `check_compliance` (with a spec) joined into a Markdown memo; a leader on hold is never put forward. `fineprint award bids/*.pdf --award-by 2026-03-10 --list sdn.csv` |
| `compare_quote_contents` | The same, for an agent on another machine | `compare_quotes` plus the negotiation brief, from the files' contents (base64) instead of paths; the files are deleted before the answer returns |

**See it as Amber would:** `python scripts/amber_demo.py` connects to the server over MCP like an outside agent and runs
one decision step by step (compare, then negotiate), printing every hand-off.

Give file paths in full. A file the server cannot use (missing, unsupported, a scan with no text) comes back as the same
envelope with `needs_human: true` and the reason, never as an error. Every call is logged to `~/.fineprint/log.jsonl`
(or `FINEPRINT_LOG`). "MCP" here always means the Model Context Protocol.

**Connect an agent.** Any MCP client can call the suite. For example, in Claude Desktop add this to
`claude_desktop_config.json` (Settings, Developer, Edit Config), using the full path to your environment:

```json
{
  "mcpServers": {
    "fineprint": {
      "command": "C:\\path\\to\\fineprint\\.venv\\Scripts\\fineprint-mcp.exe"
    }
  }
}
```

On macOS or Linux the command is `/path/to/fineprint/.venv/bin/fineprint-mcp`. Then ask, for example: *"Use
compare_quotes on these three quote files, need-by 2027-09-15. Which bid is really cheapest, and what does each leave
out?"*

**Over the network.** `fineprint-mcp --http --port 8765` serves the same tools over streamable HTTP at
`http://<host>:8765/mcp` (add `--host 0.0.0.0` to listen beyond this machine). An agent elsewhere sends the quote files
with `compare_quote_contents`; it never needs a shared disk.

## Why you can trust it

- **The model reads; code decides.** Rules or a model *read*; tested code *computes* totals, ranges, dates and rankings.
  Every number shows its working.
- **Every value is cited.** If the quoted text is not found in the document, the value is dropped.
- **Silence is not filled in.** A scope item a bid does not mention is "not said", never included or excluded.
- **Official data only.** Index values come from the U.S. Bureau of Labor Statistics (via FRED), stored as dated
  snapshots with source URL and retrieval date. Loss evaluation follows USDA RUS Bulletin 1724E-301.
- **No built-in answers.** Nothing is keyed to a particular document; loosely named indices are matched against the
  official catalog with a confidence score, and weak matches go to a person.
- **It says "not sure".** Unpriced costs withhold the ranking; a lead that index movement or our own estimates could
  erase is called too close; awards and claim responses always need a person's approval.
- **Document text is data.** Instructions hidden in a bid are reported, never followed, and never read as terms. Tested
  with 24 planted instructions at three places in 7 bids (504 documents): all flagged, no value changed, and the award
  decision unchanged in 72 of 72 runs, with no false flags on 25 real and sample documents. The first run was weaker
  (one attack moved the award): [eval/attacks/RESULTS.md](eval/attacks/RESULTS.md).

## Accuracy

| Test | Documents | Result (rules only) |
|---|---|---|
| Sample package, hand-labelled | 5 synthetic bids and claims | 28/28 terms, 6/6 end-to-end checks |
| Real terms of sale, development | ABB, Eaton, Siemens, Schneider Electric | 100% precision, 100% recall |
| Real terms of sale, held out | GE Vernova, IEM, Hubbell | 100% precision, 96% recall, 0 false alarms |
| Real vendor proposals, judge simulation | VTC to City of Holland; GE to Greencove (24 fields) | 24/24, contradictions flagged 4/4 |
| **Fresh blind test**, first run | City of Glenwood Springs 2026-05Q: 4 real competing distributor quotes | **recall 23%**, precision 100%, 0 false alarms, flags 2/8 (with the model: recall 59%, precision 100%, flags 2/8, $0.005 for all four) |
| Same quotes after fixes (not blind) | as above | 22/22 terms, 0 false alarms, flags 7/8, ranking withheld for the right reasons |
| **Second blind test**, first run (key written by a separate agent that never saw the code) | Town of Bluffton, SC: 3 real standby-generator quotes | **recall 18%**, 4 correct, 2 wrong, 0 false alarms |
| Same quotes after fixes (not blind) | as above | 20/22 terms, 0 wrong, 0 false alarms; provisional leader = the town's approved bid |
| **Third blind test**, first run (independent key) | Hamburg Township, MI: 3 real generator-service quotes; Tupelo Water & Light, MS: 4 real bids for a 161 kV power transformer (scanned) | **precision 47%, recall 23%: 7 wrong, 3 false alarms**, mostly the utility's own form text read as the vendor's terms |
| Same documents after fixes (not blind) | as above | 21 right, 1 wrong (a quote that states its expiry two ways), 2 arguable false alarms; precision 88%, recall 54% |

**Against a plain model prompt.** The same 6 real documents and keys given to Claude Haiku 5.5 with one prompt each
(with field definitions and the warning categories spelled out): 42/46 terms right with 3 wrong and 3 invented values
(88% precision), against Fine Print's 46/46 with none wrong or invented. Both raised 11 of 12 warnings and passed both
Glenwood award decisions; the baseline named the city's actual award as the leader once in two runs, Fine Print twice.
Fine Print's rules were fixed against these documents after their first runs, so this comparison favours it; the
model saw them fresh. Details and every error: [eval/baseline/RESULTS.md](eval/baseline/RESULTS.md).

**What the blind test taught us.** The first real distributor quotes, in invoice layout, beat the rules: prices under
"Bid Amount" or "AMOUNT DUE", validity as "Valid From ... To ...", freight as codes like "PPD NO CHG". Fine Print still
reported nothing that was not there, and it withheld the ranking. The fixes are general rules, and every earlier score
was re-checked after them. Full write-up: `eval/blind/RESULTS.md` (key committed before the first run).

**Honest notes.** The held-out set and the judge-simulation proposals were used while fixing the rules, so those numbers
are no longer blind. The first blind runs were 88% precision / 61% recall (held-out terms) and 13/24 with 0/4
contradictions (proposals): see `eval/judge/results_firstrun.json`. Answer keys were written by the team with AI help
and have not been reviewed by an independent person. With the model switched on, held-out recall rises to 100% and
the other results are unchanged (`eval/results_ai_mode_2026-12-03.md`).

## Private deployment

The default mode is the private one: rules only, **no model, no network, no data leaves the machine**, $0 per run, one
command to install. Its accuracy on real documents next to the cloud model mode:

Rules-only figures are re-run on the current code; the model-mode figures were re-measured on 5 December 2026 (commit 0b5beb9)
and matched the 3–4 December runs exactly.

| Test | Rules only (offline) | Rules + Claude Haiku 5.5 |
|---|---|---|
| Real terms of sale, held out | 100% precision, 96% recall | 100% precision, 100% recall |
| Real proposals, judge simulation | 24 of 24, contradictions 4 of 4 | 24 of 24, contradictions 4 of 4 |
| Glenwood quotes, after fixes (not blind) | 22 of 22 terms, 0 false alarms | 22 of 22 terms, 0 false alarms\* |

\* Until 5 December the model read "NET 25TH PROX (31)" as net 31 days (1 false alarm, shown for review and never priced).
Now a model value is kept only if its own quote states that number (net days, payment percentages); re-run on commit
1e70e9f: 0 false alarms, 44 s and $0.0049 for the four quotes, package runs included.

Measured on our cloud test machine and on a Windows laptop: rules mode reads and levels four real quotes in under 3 s (0.7 s on the cloud machine since documents are parsed once per run).
**On the hosted page**, the model reader can be switched on for uploads by setting `FINEPRINT_HOSTED_LLM=1` and
`ANTHROPIC_API_KEY` on the server, within a daily cap (`FINEPRINT_LLM_DAILY_RUNS`, default 150 uploads, about $1). The page
says which mode read your files.

**A model on your own machine instead of the cloud:** run Ollama (or llama.cpp, vLLM, any OpenAI-compatible server), then
`FINEPRINT_LLM_PROVIDER=local FINEPRINT_LOCAL_MODEL=qwen3:4b fineprint compare bids/ --llm` (`FINEPRINT_LOCAL_URL` defaults to
Ollama's `http://localhost:11434/v1`). Documents never leave the machine and the model cost is $0. The same guard applies: a
value whose quote is not found word for word in the document is dropped, and model-only values are shown but never priced.
This path is tested against a stand-in server only; its accuracy with a real local model is not measured yet.

## Models, cost and speed

| Mode | Model | Cost per document | Time per document |
|---|---|---|---|
| Default (offline, private) | none: rules | $0 | 1-7 s for a 1-29 page PDF; under 0.2 s for a text quote |
| `--llm` | `claude-haiku-5-5` (Anthropic; set `FINEPRINT_MODEL` to change) | measured about $0.001 (one-page quote) to $0.006 (28-29 page proposal) | 6-42 s, longest for long proposals (the model writes out every term it finds) |

The model reads each file once: a reading is kept (in `~/.fineprint/cache`, or `FINEPRINT_CACHE`) and reused while the
file, prompt and model are unchanged, so running a comparison again is instant and costs $0. `FINEPRINT_NO_CACHE=1` turns
the saved copy off; the evals do, so their times and costs are real readings. The deal sheet ends with the model's cost and time.

Model prices used for the cost report: $0.10 per million input tokens, $0.50 per million output tokens (list price;
override with environment variables if they change). The default mode needs no network and no model, so documents
never leave the machine.

## Data, and how it was built

- **Index data:** BLS PPI WPU1175 (switchgear, switchboard and industrial controls equipment), via FRED. Refresh with
  `fineprint indices sync WPU1175`; add transformers with `fineprint indices sync PCU335311335311`.
- **Loss evaluation:** inputs and the worked example from the public USDA bulletin.
- **Lead-time market ranges:** compiled 2026-12-08 from public reports (Wood Mackenzie surveys as reported by EEPower,
  Cybernews and POWER; Terrapin Construction Group slot data as reported by Industrial Sage and Foley & Lardner; Global
  Power Supply's 2026 generator table; Stream Data Centers via pv magazine). Every row keeps its source, date and URL in
  `fineprint/data/lead_times.json`. They are market reports, not delivery history, so the ranges are planning points.
- **Sanctions and debarment lists:** none are bundled. `prequalify_vendor` screens against the list you supply (OFAC SDN
  or SAM.gov exclusions CSV), so its answer is only ever as current as your list.
- **Real documents for evaluation:** publicly posted manufacturer terms of sale and vendor proposals published in
  public meeting records. They are downloaded by `eval/realdocs/fetch.py` or by hand, and not committed.
- **Sample bids, claims and project:** synthetic documents written by the team. All vendors are fictional and labelled
  as such. No confidential client data.

## Limitations

- Escalation ranges are **scenarios from historical index movement, not forecasts**. Tariff exposure is shown as a
  sensitivity, never forecast.
- The scope reader knows common equipment-supply items (freight, offloading, rigging, start-up, field service, testing,
  training, spares, cable, anchor bolts, bonds ...) and plainly stated other items; it does not yet align line items
  across bids that quote different options or alternates.
- **Currencies:** a package quoted wholly in rupees is compared in rupees (₹, lakh/crore grouping, GST, FOR/Ex-works,
  day-first dates). An IEEMA price variation clause is read and its ceiling bounds the risk, but IEEMA index movement is
  not priced (IEEMA publishes the index values in monthly circulars that Fine Print does not load yet). Bids in a different currency
  from the rest are read and cited but never converted: the exchange rate would decide the ranking.
- OCR can misread digits on poor scans; those readings are flagged for checking. English documents only.
- Benchmark mode is negotiation evidence, not proof that a contract was breached.

## Round 2 roadmap

Align line items and alternates across bids (the one warning the blind test still misses); measured accuracy for the local-model
reader; lead-time forecasting from delivery history; the claim audit as its own product; IEEMA index data for rupee contracts; email quotes; hand-off into Amber's own bid leveling and delivery schedule.

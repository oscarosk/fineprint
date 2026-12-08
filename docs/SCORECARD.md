# Fine Print against the judging criteria

Each criterion of the Kaya AI Grand Challenge, Track 03, with the evidence a judge can check and the gaps we know of.
It gives no score: that is for the judges.

## Accuracy (40%): "Does it get the job right on realistic examples?"

| Evidence | Where | Result |
|---|---|---|
| Real manufacturer terms of sale, held out (GE Vernova, IEM, Hubbell) | `python eval/realdocs/run.py` | 100% precision, 96% recall, 0 false alarms |
| Real vendor proposals from public meeting records (VTC, GE) | `python eval/judge/run.py` | 24 of 24 fields, contradictions 4 of 4 |
| **Blind test**: four real competing distributor quotes and the city's actual award (Glenwood Springs 2026-05Q); key committed before the first run | `python eval/blind/run.py`, `eval/blind/RESULTS.md` | first run 23% recall, 0 wrong values; after general fixes (not blind) 22 of 22, 7 of 8 warnings; provisional award **Wesco = the city's award** |
| **Second blind test**: three real standby-generator quotes (Town of Bluffton, SC); answer key written by a separate agent that never saw the code, committed with the scorer before the run | `python eval/blind2/run.py`, `eval/blind2/RESULTS.md` | first run 18% recall, 2 wrong, 0 false alarms; after general fixes (not blind) 20 of 22, 0 wrong; provisional leader **= the town's approved bid** |
| **Third blind test**: Hamburg Township, MI (3 generator-service quotes, board award) and Tupelo Water & Light, MS (4 scanned bids for a 161 kV transformer, engineer's recommendation); independent key committed with the scorer before the run | `python eval/blind3/run.py`, `eval/blind3/RESULTS.md` | first run **precision 47%, recall 23%, 7 wrong**; after general fixes (not blind) 21 right, 1 wrong, precision 88% |
| Second judge-style test: four new quotes (Indian rupee proposal, generator, transformer, UPS); key committed (SHA 1daa18fc) before the first run | `python eval/judgesim2/run.py`, `eval/judgesim2/RESULTS.md` | first run 22 of 41 fields, **0 wrong**; after general fixes 40 of 41 |
| Confidence calibration on the four scored real-document tests | `python eval/calibration/run.py`, `eval/calibration/RESULTS.md` | 90 values reported: 96% right at 0.85+, 97% at 0.75–0.84, 4 of 4 below 0.75. The score does **not** yet separate right from wrong (2 of 3 errors at 0.85+); the quote, not the score, is the check |
| Sanctions screening against the real OFAC SDN file (19,600 records, 21,968 names and aliases; file not committed) | `python eval/screening/run.py sdn.csv`, `eval/screening/RESULTS.md` | 0 of 29 honest bidders flagged; 3 of 3 listed names caught; about 0.15 s per bidder |
| Pre-qualification, whose terms govern, on the same 14 real bids; developer key written before the code (**not blind**) | `python eval/prequal/run.py`, `eval/prequal/RESULTS.md` | 14 of 14 first run; 2 of 2 on two real proposals not used to write the rules |
| Sample package, hand-labelled | `python eval/run_eval.py` | 28 of 28 terms, 6 of 6 checks |
| Eight bids in four formats (PDF, Excel, Word, text) | `pytest tests/test_formats.py` | every bid shown, no silent drop |

Today's code reports 150 values on real documents: **147 right, 1 wrong** (a quote that prints one expiry date and
implies another), and 2 arguable false alarms; **none invented** (every value is quoted from its page). The third blind
test's first run had 7 wrong values, all fixed by general rules and published. Terms the rules could not read were left
to a person, never guessed.

## Customer value (30%): "Would a procurement manager use it tomorrow, as a product?"

| What a buyer gets | Command |
|---|---|
| **An Excel workbook to keep working in**: bids side by side, totals as live formulas that re-level when an allowance changes, every source | `fineprint compare … --xlsx leveling.xlsx` |
| **A page to use it**: read the quotes' highlighted clauses, move the market and watch the award flip, switch on a concession, take the letters; upload your own quotes on the [hosted page](https://fineprint-r02i.onrender.com), or open the [read-only demo](https://oscarosk.github.io/fineprint/demo/), nothing to install | `fineprint web` |
| The award, or a provisional one with **the one question that settles it** | `fineprint compare bids/ --rfq rfq.pdf` |
| What each bid leaves out, side by side, with the bid's own prices for extras | same deal sheet |
| True cost as a range, and the index rise at which the winner changes, in plain money | same deal sheet |
| Arrival date per bid, lateness priced with your cost of delay | `--need-by 2027-09-15 --delay-cost 50000` |
| **What to negotiate**, ranked by money, and the smallest concession that changes the award | "Negotiate before you sign" section |
| **Can each bidder be awarded?** Whose terms govern, quote open at award, exceptions, insurance, bonding, licence, signature, the RFQ's requirements, and a name screen against a sanctions list you supply | `fineprint prequal bids/*.pdf --award-by 2026-03-10 --list sdn.csv` |
| **When will it really arrive?** Each quoted lead time against the public market range (cited), P10/P50/P90 planning weeks, arrival dates, which point misses the need-by date | `fineprint leadtime bids/*.pdf --award-by 2026-03-10 --need-by 2027-01-15` |
| **Bids to an award memo in one call**: cost leader, whether it can be awarded, the next bidder if it is on hold, what to settle | `fineprint award bids/*.pdf --award-by 2026-03-10` |
| A draft letter per vendor (quotes only its own words) and a calendar of action dates | `--letters out/ --calendar dates.ics` |
| Works on the files buyers actually have: PDF, Excel, CSV, Word, a folder, an RFQ | `fineprint compare bids/` |

## Trustworthiness (20%): "Sources cited, sensible confidence scores, nothing made up"

- Every value carries the page, line and exact quote; a quote not found in the document drops the value.
- The model reads; tested code computes every total, range, date and ranking. A value only the model found is shown for
  review and never priced.
- Silence is never filled in: an item a bid does not mention is "not said".
- It withholds a final ranking when an open cost could change it, says which one, and asks the right vendor.
- Letters never reveal the buyer's estimates or another bidder's terms, and are never sent by Fine Print.
- A bad input over MCP (missing file, scan with no text) returns a structured hand-off, never a crash.
- Against one plain prompt to Claude Haiku 5.5 on the same real documents and keys: 46/46 terms, 0 wrong, 0 invented vs 42/46, 3 wrong, 3 invented ([eval/baseline/RESULTS.md](../eval/baseline/RESULTS.md)).
- Planted instructions: 24 attacks x 3 places x 7 bids, all flagged, no value or award changed; first run published ([eval/attacks/RESULTS.md](../eval/attacks/RESULTS.md)).
- Confidence: on today's evaluation sets every reported value was right at every confidence level, so these sets cannot
  yet show that lower confidence means less reliable. More blind sets are the Round 2 way to test that.

## Build quality (10%): "Easy to run, cost and speed per run, code quality"

- `pip install -e ".[dev]"` then `fineprint demo`; CI on Linux and Windows, Python 3.10 and 3.12; 122 tests.
- Rules mode: $0, offline, under 3 s for four real quotes (0.7 s on our cloud test machine). With the model: about $0.001 per short quote and 6 to 13 s;
  about $0.006 and 40 s for a 29-page proposal. Each file is read by the model once; a re-run is free.
- The buyer's page runs locally (`fineprint web`) or in the container (`Dockerfile`), which CI builds and uses on every push.
- Seven specialists as MCP tools with one shared envelope, over stdio or HTTP (`fineprint-mcp --http`); an agent on another machine sends the files themselves (`compare_quote_contents`). `python scripts/amber_demo.py` shows them called as Amber would.

## Why a judge might rank another entry higher

- **Breadth.** Fine Print is deep on one decision. It does not check submittals against specs, discover vendors or
  forecast lead times from delivery history, as some suites do.
- **All three blind first runs were weak** (23%, 18% and 23% recall) on layouts the rules had not seen; the third also
  had 7 wrong values, from an owner's proposal form whose printed text was read as the vendor's terms. The fixes are general, but the later scores on those quotes are not blind: on a new layout, expect
  missed terms (left blank and sent to a person), not wrong ones.
- **Alternatives named only by catalog number** (Rexel's quote) are still not recognised as alternative product sets.
- **The hosted page is on free hosting**: the first visit after 15 quiet minutes takes about a minute to wake.
- **The web page is deliberately simple**: one comparison at a time, no accounts or saved projects. The read-only demo
  shows the bundled sample bids, not the real distributor quotes we tested on (those are not ours to republish).
- **Answer keys are our own**, written with AI help and checked against the documents, not reviewed by an independent person.

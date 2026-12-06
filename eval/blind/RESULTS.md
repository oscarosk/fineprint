# Blind test results: Glenwood Springs 2026-05Q (four real switchgear quotes)

Key and scorer committed first (83eddec, 2026-12-04 15:15 UTC). Then one scored run, with no code changes in between.

## First blind run, rules only (2026-12-04)

| Measure | Result |
|---|---|
| Terms stated in the quotes | 5 of 22 found (recall 23%) |
| Terms reported | 5, all correct (precision 100%), 0 false alarms, 22 correct abstentions |
| Contradictions and warnings | 2 of 8 flagged |
| Scope (Wesco leaves out elbows and inserts) | 1 of 1 |
| Package decisions | 2 of 2 "pass", **for the wrong reason**: no bid price was found in any quote, so nothing could be ranked |
| Time / cost | 2.4 s for four quotes, $0 |

What it got right: tariff pass-through (3 of 4), Western United's expiry date and lead time, both "TBD" placeholders
(Border States' flag fired first on a separator line, a noisy reason), Wesco's excluded elbows and inserts, and it
never reported a term that is not there.

What it missed, and why: these are distributor quotes in invoice layout, a format the rules had not seen.
- Prices sit under "Bid Amount:", "Grand Total", "Net Amount", "AMOUNT DUE:" or alone, not "total price".
- Validity is written "Valid From: 02/25/2026 To: 03/04/2026", "Expiration Date : Mar 28, 2026", "valid until 3/20/26".
- Price changes are worded "reserves the exclusive right to change its pricing at the time of shipping", "subject to
  price increases through time of shipment", "reserve the right to update our pricing at the time of order".
- Freight is written as codes: "PPA prepaid & allow freight", "PPD NO CHG", "PRE-PAID and ADD".
- Lead time is "Delivery: 31 Weeks" per line, or "32-34 Weeks" in a table column.
- Not built yet: checking a bid form amount against the quote's own total, and spotting alternative product sets
  summed into one total (Rexel and Western United quote AIS, PME and PSE for the same three positions).

Any later score on these files is no longer blind and is reported separately below.

## First blind run, rules + model (2026-12-04, run by the team on commit 76ddf8a, before the fixes below)

Model `claude-haiku-5-5`, Windows, 94 s for four quotes, model cost $0.0049 in total.

| Measure | Rules only | Rules + model |
|---|---|---|
| Terms | 5 of 22 (recall 23%) | 13 of 22 (recall 59%) |
| Precision / false alarms | 100% / 0 | 100% / 0 |
| Contradictions and warnings | 2 of 8 | 2 of 8 (the scorer printed 3: its "alternates summed" hit for Rexel matched the word "options" in an unrelated model note, so it is counted as a miss here) |
| Package decisions | 2 of 2, wrong reason | 2 of 2, wrong reason: the prices the model found are model-only, which by design are never priced, so nothing was ranked |

The model added the bid prices, Border States' and Western United's price-at-shipment clauses and Western United's
expiry, and still never reported a term that is not there. It did not find the "Valid From ... To ..." and
"valid until 3/20/26" dates, the freight codes, or the per-line lead times.

## After fixes, rules only (2026-12-04, NOT blind: the code was changed after seeing these quotes)

| Measure | First blind run | After fixes |
|---|---|---|
| Terms | 5 of 22 (recall 23%), precision 100% | 22 of 22 (recall 100%), precision 100%, 0 false alarms |
| Contradictions and warnings | 2 of 8 | 7 of 8 |
| Scope | 1 of 1 | 1 of 1 |
| Package decisions | 2 of 2, for the wrong reason | 2 of 2, for the right reason: ranking withheld because Western United's price covers alternative product sets and Rexel's price is stated two ways |

What changed (general rules, none keyed to these vendors): invoice price labels (bid amount, grand total, net amount,
amount due, also when the PDF puts the number before its label); validity written "Valid From ... To ...",
"Expiration Date", "valid until 3/20/26" and "valid for 24 hours"; distributor price-change wording; freight codes
("prepaid & allow", "PPD NO CHG", "pre-paid and add") used only when no Incoterm is stated; per-line lead times; a
price stated two ways now withholds the ranking; a new check for several product families quoted in the same sizes.
Long underscore runs are no longer read as blanks. The re-run also exposed a crash (a need-by date with zero months
of escalation to simulate), now fixed with a test.

Still missed: Rexel's three product sets, because its own pages name them only by catalog number (A060A2H, 65122R1).
All development and held-out scores were re-checked after these changes and are unchanged.
Files: results_firstrun_rules.json (blind), results_afterfix_rules.json (not blind).

## After fixes, rules + model (2026-12-04, NOT blind; run by the team on commit 3350d8c)

22 of 22 terms, 1 false alarm (precision 96%): the model read Border States' "NET 25TH PROX (31)" as net 31 days; it
means the 25th of the following month (the trap noted in the key). Model-only readings are shown for review and never
priced, so it cannot change a ranking. Flags 7 of 8 (the run printed 8: the scorer's "alternates" check had matched the
word "options" in an unrelated model note; the scorer now accepts only the dedicated check). Scope 1 of 1, both package
decisions right for the right reasons. 102 s and $0.0047 for the four quotes.

## Re-run, rules + model (2026-12-05, NOT blind; run by the team on commit 0b5beb9)

Identical to the run above: 22 of 22 terms, the same 1 false alarm (Border States' "NET 25TH PROX (31)" read as net 31
days), flags 7 of 8, scope 1 of 1, package decisions 2 of 2. 102 s. The run's cost line ($0.0045) counted only the
first reading of each quote; the two package runs read all four quotes with the model again (about 65 s of the 102 s).

Fixed after this run: (1) a model value is kept only if its own quote states that number (net days, payment
percentages), so "NET 25TH PROX (31)" is no longer net 31; (2) a file already read with the same prompt and model is not
sent again, within a run and across runs; (3) the cost line includes the package runs. Re-run with the model pending.

## After the model fixes, rules + model (2026-12-05, NOT blind; run by the team on commit 1e70e9f)

22 of 22 terms, **0 false alarms** (precision 100%, recall 100%), 22 correct abstentions; flags 7 of 8 (Rexel's
alternates still missed); scope 1 of 1; package decisions 2 of 2, provisional award Wesco. 43.9 s (was 102 s: each quote
is now read by the model once) and $0.0049 for everything, package runs included.

## Provisional award (2026-12-04, NOT blind: added after these quotes were seen)

With no need-by date and no allowances, Fine Print now gives a provisional award instead of only "not ranked": **Wesco,
the vendor the city awarded**, leading on every cost that can be priced by $29,133 over Border States. It says that
Western United and Rexel cannot be placed until each confirms which of its two stated prices is binding and what it
covers. The final ranking is still withheld, as the key requires.

## After the blind runs (not blind): bids far apart (2026-12-06)

The one warning still missed at document level is Rexel's alternates: its three product sets are written as
manufacturer part numbers (A060A2H, 65122R1, PSE-6-43212), not as family-and-size codes. A rule for those part numbers
would be fitted to this one document, so none was written. Instead a general package check was added: when the highest
bid is at least twice the lowest, Fine Print warns that the bids are rarely the same scope and names the high bids. On
this package it names Western United and Rexel (4.2 times Wesco), the two quotes that add alternative sets. It blocks
nothing: the provisional award is still Wesco, the city's actual award. The document-level score stays 7 of 8, because
the scorer counts only the dedicated alternates check, and the scorer was not changed.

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

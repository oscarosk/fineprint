# Pre-qualification on 14 real bids: results

**Not a blind test.** The key (`key.json`, SHA-256 `c9e9d4cd…4c59`, written 2026-12-08 13:04 UTC) was written by the
developer before the pre-qualification code existed, but by reading the same bids the rules were then written for.
It shows the rules read these real bids correctly. It does not estimate accuracy on bids they have not seen.

Documents: the real public bids from the three blind tests (Glenwood Springs CO switchgear, Bluffton SC generators,
Hamburg Township MI generator maintenance, Tupelo MS 161 kV transformer). They are not in the repository; their public
sources are in the blind tests' RESULTS.md files. Re-run with `python eval/prequal/run.py`.

## First run, as it came out

Whose terms govern each bid: `own` (the seller's terms of sale apply), `accepts_buyer` (it agrees to the buyer's
contract), `both` (a conflict a person settles), `silent`.

| Bid | Key | Read | Cited line |
|---|---|---|---|
| Border States | own | own | p.2 "To access Border States Terms and Conditions of Sale, please go to" |
| Rexel | own | own | p.7 "All sales are subject to Rexel's Terms & Conditions of Sale…" |
| Wesco | own | own | p.1 "By accepting this quotation and/or placing an order, you agree that the…" |
| Western United | silent | silent | |
| Blanchard | own | own | p.4 "Terms and Conditions" (its own section) |
| EPS | silent | silent | (a blank buyer acceptance line is not the seller's terms) |
| PowerSecure | silent | silent | |
| Total Energy Systems (H1) | own | own | p.7 "…Terms & Conditions can be found…" (and "supersede any other terms") |
| Cummins (H2) | own | own | p.4 "These planned maintenance agreement terms and conditions…" |
| Wolverine (H3) | own | own | p.1 "This agreement is subject to our full Terms and Conditions…" |
| Howard (T1) | both | both | p.3 own terms "shall apply"; p.6 agrees to the owner's Document 00531 |
| T2 | both | both | agrees to Document 00531; p.5 lists "GE Standard terms-PGE2023" |
| T3 | both | both | agrees to Document 00531 "*per attached" (a qualified acceptance) |
| T4 | accepts_buyer | accepts_buyer | p.3 "The Materialman agrees to the terms and conditions of the Document 00531" |

**14 of 14.** Two real proposals not used to write the rules (GE and VTC, in `eval/judge/docs`) were read afterwards:
both `own`, which their cited lines confirm (GE "Commercial Terms of Sale"; VTC "the Proposal will be governed by
VTC/GTC Standard Terms & Conditions").

## What was learned building it

- The Tupelo bids are written on the owner's proposal form, so the owner's instructions ("All items or exceptions not
  listed on this BID FORM will be deemed in full compliance") appear inside every bid. They are not the bidder's
  exceptions and are skipped; only the bidder's own exception headings or statements count.
- A blank acceptance line for the buyer ("I,______ accept the above terms") is not the seller invoking its terms.
- An acceptance of the buyer's contract with an asterisk or "per attached" is a qualified acceptance: `both`.

## Not measured

Insurance, bonding, licence, references, signature and contact are reported with their cited lines, but have no key.
The name screen is tested on constructed lists only (`tests/test_prequal.py`); no real sanctions list was available
in the build environment.

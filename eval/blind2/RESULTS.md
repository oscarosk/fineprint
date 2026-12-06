# Second blind test results: Town of Bluffton, SC (three real standby-generator quotes, 2023)

Key written by a separate agent that never saw the code (committed 4c5e180), scorer and page split fixed before the run
(5118ca1). Then one scored run, with no Fine Print code changed in between. Reported as it came out.

## First blind run, rules only (2026-12-06)

| Measure | Result |
|---|---|
| Terms stated in the quotes | 4 of 22 found correctly (recall 18%) |
| Terms reported | 6: 4 correct, 2 wrong, **0 false alarms** (precision 67%); 11 correct abstentions |
| Package | no recommendation (pass by the pre-set rule), but for a weak reason: two of the three prices were not read, so the provisional leader (Blanchard) was the only bid it could price. The town's approved amount matches EPS. |
| Warnings | the useful issues in the key (EPS install contradiction, PowerSecure adders, unit size, expiry before award, Blanchard install contradiction) were **not** raised. The only warnings were blank signature lines read as unfilled placeholders: noise. |

What it got right: Blanchard's total ($158,609, despite the "$158,609.00.00" typo), PowerSecure's firm price, net 30
on both, and it invented nothing: every term it could not find was left blank, never guessed.

What it missed, and why: these are generator quotes in contractor and dealer layouts the rules had not seen.
- Totals written as a bare "Total $154,802.20" or "Total $ 179,974.85" are not read as the bid price, so two of three
  bids could not be priced.
- Validity written "Pricing good for 30 days", "Proposal price is firm for 30 days", "Validity: 30 days" with dates like
  "28-Apr-23" and "5/16/23"; "Net 0"; warranty as "5 year warr", "5-year parts and 1-year labor", "5 Year warranty".
- Taxes: "Estimated taxes are NOT included", "applicable taxes not included"; and "Tax $6,302.20" (tax included).
- Freight: "includes all freight", "shipping to Savannah Branch for Customer pick up", freight lines inside the total.
- Lead times listed per component (generator, ATS, breaker): Fine Print took the first; the key takes the full span.
- Blank signature lines ("______") are flagged as unfilled placeholders: a false warning to fix.

Any later score on these files is no longer blind and is reported separately below.

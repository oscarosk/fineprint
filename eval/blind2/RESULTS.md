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

## After fixes (not blind), rules only (2026-12-06)

General patterns added, each with a test, and every earlier evaluation re-run unchanged (realdocs dev 100/100,
held-out 100/96, judge 24/24, Glenwood 22/22 with flags 7/8 and provisional award Wesco, attacks 504/504):
a bare "Total $X" line read as the price when nothing better is found (the last one, so pre-tax totals are skipped);
dates like 28-Apr-23 and "Issue Date:"; validity as "good for / guaranteed for / firm for N days"; Net 0; warranty
periods with no start ("5 year warranty"); "taxes are not included"; "includes all freight" and a priced freight-to-site
line; lead times per component (the span; the slowest component sets delivery); exclusions read only from their own
bullet; buyer signature blanks no longer reported as unfilled template text; and a package warning when bids state tax
differently.

| Measure | First blind run | After fixes (not blind) |
|---|---|---|
| Terms found | 4 of 22 (18%) | 20 of 22 (91%) |
| Wrong / false alarms | 2 / 0 | 0 / 0 |
| Provisional leader | Blanchard (two prices unread) | **EPS, whose total equals the town's approved amount** |
| Warnings | blank signature lines (noise) | tax basis differs (EPS's total includes tax; the others exclude it) |

Still missed: EPS's freight (shipping to the vendor's branch for pickup, keyed "not extra") and EPS's "tax included"
(the key's false; Fine Print reports tax only when it is excluded). Most of the key's warnings (EPS's install
contradiction, PowerSecure's adders and smaller unit, expiry before the award date) are still not raised.

## Warnings, after general checks (not blind), 2026-12-06

Five checks added, each general and each tested, then run over every real and sample document: only the Bluffton
quotes and one true Glenwood case (Rexel states no lead time, as the Glenwood key also says) raise them. Two false
alarms on the Holland proposal (freight given as a separate estimate; an optional adder) were fixed before commit.

| Key issue | Raised? |
|---|---|
| EPS: no lead time while the others state one | yes (`silent_where_others_state`) |
| EPS: shipping to the vendor's branch for customer pick-up | yes (`buyer_collects`) |
| EPS and PowerSecure: quote expires before the award date | yes (`quote_expires_before_award`) |
| PowerSecure: priced adders, unclear whether in the total | yes (`adders_outside_total`) |
| Tax included in one total, excluded in the others | yes (`tax_basis_differs`) |
| Blanchard: installation excluded yet priced ($66,824) | yes (`excluded_but_priced`) |
| Blanchard: total written "$158,609.00.00" | yes (`malformed_amount`) |
| EPS: "no installation" yet "installed" and a turnkey line | no |
| PowerSecure: 151 kW against 175 kW from the others | no |
| Deposit 50%, 18% finance charge, restocking fee, rental generator, unnamed customer, two freight legs, Net 0 | no |

8 of the key's 19 issues are raised (hand-matched), up from 3 before these checks.

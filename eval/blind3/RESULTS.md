# Third blind test results: Hamburg Township, MI and Tupelo Water & Light, MS

Key by a separate agent that never saw the code (8374b0a); page split checked against the PDFs and scorer fixed
before the run (4a2cad6); one scored run, no Fine Print code changed in between. Reported as it came out.

## First blind run, rules only (2026-12-06)

| Measure | Result |
|---|---|
| Terms stated in the documents (per key) | 39 |
| Correct | 9 (recall 23%) |
| **Wrong** | **7** |
| Missed | 23 |
| **False alarms** | **3** (precision 47%) |
| Correct abstentions | 35 |
| Packages | no recommendation in either (pass by the pre-set rule). Tupelo's provisional leader was GE-Prolec, the lowest bid; the engineer recommended Howard. Hamburg: nothing could be priced. |

**This is the first blind run with wrong values.** Every earlier evaluation had none. What went wrong:

- **Owner's form text read as the vendor's terms (6 of the 10 errors).** The Tupelo bids are the utility's own proposal
  form filled in by each bidder. Its printed text asks for "an adder for a 4-year extension to the warranty", which a
  rule added the same day read as a 48-month warranty (3 wrong or false), and its liquidated-damages paragraph ("not
  as a penalty") was read as "no liquidated damages" (3 wrong).
- **Shop-drawing time read as lead time** (GE-Prolec: "shop drawings 34-38 weeks after receipt of order"; the
  delivery, "124-126 weeks", was on the "Field Assembly Completion Date" line).
- **"F.O.B. its factory" inside Howard's warranty-repair clause read as freight extra** (the proposal includes
  delivery to the job site).
- **Duties passed to the buyer read as tariff pass-through** for Howard (scored false alarm; the key has no tariff
  clause; arguably the same thing), and **Cummins' exclusion of liquidated damages** read as "none" (key: absent).

What it missed: totals written on a line below "TOTAL BID PRICE" or in a column ("Proposal Total"), per-unit price
tables, "wks" abbreviations and "Field Assembly Completion Date" lead times, and validity wording in service quotes.

Notes on the key (scored as written): Hamburg's Total Energy total ($17,388) appears only in the township's memo,
not in the vendor's pages (it is the sum of six per-unit prices x 3 years); Howard's 75-80 weeks appears only in the
engineer's tabulation (Howard's own pages say "Delivery will be September 2024").

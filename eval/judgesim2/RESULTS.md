# Judge-style test 2: rupees, a generator, a transformer with loss guarantees, a UPS

The second rehearsal of a judge trying their own examples: four new quotes, each for different equipment and in
wording the rules had never been developed on. They are an Indian supplier's offer in lakh with GST and an IEEMA price
variation clause, a plain-text generator proposal with a dot-leader price, a transformer bid with its price in a Markdown
table and guaranteed losses, and a UPS quote with "Grand Total" and "ARO". All four vendors are fictional.

**Not independent:** the same developer wrote the quotes and the key. The key (`key.json`, SHA-256 `1daa18fc…409f`) was
written before the first run. Re-run with `python eval/judgesim2/run.py`.

| | Fields right | Wrong | Missed |
|---|---|---|---|
| **First run, as it came out** ([firstrun_scored.txt](firstrun_scored.txt)) | **22 of 41** | **0** | 19 |
| After general fixes (not blind) ([afterfix_scored.txt](afterfix_scored.txt)) | 40 of 41 | 0 | 1 (see below) |

The first run is the honest picture of new layouts: Fine Print said "not stated" rather than guess, and gave no wrong
value. The 19 misses came from 13 wording patterns. Each was fixed with a general rule; none names a vendor or a value:

- "Total Ex-works price: Rs. 48,75,000/-": a price label with words between "total" and "price".
- A single priced line with dot leaders or in a table, and no label: read as the bid price only when it is the one such amount.
- Lead time "from the date of receipt of techno-commercially clear PO", "after receipt of an acceptable purchase order",
  "after approval of drawings".
- Validity "may be accepted within ninety (90) days" and "Bid valid thirty (30) days".
- "This proposal is firm (no escalation)": a firm price.
- "Applicable sales tax is not included."
- Warranty with words between the period and its start ("12 months parts and labor from start-up"), a "Guarantee:" clause,
  and "date of supply" as shipment.
- Exclusions written as "not in our scope" or "Owner to furnish", and fuel, batteries and oil filling as excluded items.

**The one field still marked wrong is the key's ambiguity, not a misreading.** The Indian offer gives "18 months from
the date of supply or 12 months from commissioning, whichever is earlier". Fine Print reads both periods correctly; the
key recorded only the first (18), and the scorer compares the commissioning period (12). We left the key as written.

Every real-document test was re-run after these fixes with no change (held-out terms 22 correct and 0 wrong; judge
simulation 24/24; blind tests 22/22, 20/22, 21 right and 1 wrong; judge-style test 1 36/36; pre-qualification 14/14).

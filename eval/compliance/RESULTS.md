# Spec-compliance test: Glenwood Springs 2026-05Q (real spec, four real quotes)

The city's one-page switchgear specification is a scanned page, read by OCR. The key was written by a separate agent
that never saw Fine Print's code (key.json); the key and the scoring rules (run.py) were committed (4bc9863) before
check_compliance first read these quotes. The code was written before the key was seen.

## First run (2026-12-06)

| Measure | Result |
|---|---|
| Vendor x requirement checks the rules can read (7 requirements x 4 quotes) | 28 |
| Right | 24 |
| Sent to a person where the key says the bid complies | 4 |
| Wrong (passed a bid the key does not, or failed one it passes) | **0** |
| Not ratings (dead-front construction, PME configurations): left to a person | 8 |
| Extra requirements read that the key does not have | 4: three labels from the OCR'd wiring drawing, and "15 KVA" (the spec's own typo for 15 kV) |

Most cells are "not stated": these are distributor quotes that list model numbers, and a model number is never taken
as a rating. Rexel's quote says "see BOM attached" with no BOM in the file.

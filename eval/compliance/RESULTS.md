# Spec-compliance test: Glenwood Springs 2026-05Q (real spec, four real quotes)

Source (public record, City of Glenwood Springs, CO): https://www.cogs.us/DocumentCenter/View/10653/32526_Haga_CORA_2026-05Q
(RFQ and spec pages 1-7; the quotes are split from the same file by eval/blind/split.py).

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

## After fixes (not blind), 2026-12-06

Three general changes, each found on this spec and each with a test:
- Drawing pages are not requirements: on a page where fewer than 40% of lines read as words (a wiring diagram, OCR
  fragments), ratings label one example, so they go to a person. The 40% was set after seeing this spec's drawing page.
  A first version of this rule also dropped the spec page itself (its bullets are in Title Case); that run read no
  requirement at all, which the scorer's "not read" counted as right where the key says "not stated". Caught by reading
  the output, fixed, and the scorer now prints how many requirements were read.
- A kVA figure on switchgear is not a rating ("Dead front 15 KVA Pad Mount Switch Gear", the spec's typo for 15 kV): a
  person checks it, nothing is assumed.
- A named product ("SMU-20") counts wherever the bid names it, not only when followed by "style".

| Measure | First run | After fixes (not blind) |
|---|---|---|
| Requirements read | 11 (7 real + 4 noise) | 7, all real |
| Right | 24 | 24 |
| Sent to a person (key: complies) | 4 | 4 |
| Wrong | 0 | 0 |
| Extra requirements (noise) | 4 | 0 |

Still sent to a person: the 15 kV voltage class (the spec's only statement of it says "15 KVA"), Western United's bus
rating ("AMPERES: 600" does not say bus), and Wesco's switch rating.

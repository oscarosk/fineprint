# Screening against the real OFAC SDN list

`python eval/screening/run.py sdn.csv`, run on OFAC's SDN list as downloaded on 2026-12-08: 19,600 records, which load as
21,968 names and aliases. Vessels and aircraft are left out; a.k.a. names are kept.

| Check | Result |
|---|---|
| Honest bidders flagged: every bidder name in our tests, plus large real equipment makers | **0 of 29** |
| Listed names caught, written the way a bid might write them (suffix added, case changed) | **3 of 3** |
| Time | 0.08 s to load, about 0.15 s per bidder |

Pass the file to Fine Print as it comes from OFAC; no header and no editing are needed:

- `fineprint award … --list sdn.csv`
- `prequalify_vendor(…, screening_list="sdn.csv")`

## What this does not show

- **A match is a lead, not a finding.** A person confirms it against the full record (address, ID numbers).
  Fine Print never clears or blocks a bidder on a name alone.
- **A clear result covers only the list you gave it.** It says nothing about lists you did not give: the
  Consolidated list, BIS Entity List, SAM.gov exclusions, or state debarment lists.
- **The list is not committed.** It changes every few days, so use a fresh copy.
- **Three planted names are a check, not a recall rate.** Transliterated names and deliberate misspellings are not
  measured here.

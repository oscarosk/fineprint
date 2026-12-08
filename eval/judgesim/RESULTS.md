# Judge-style test: four new quotes in four formats

A judge tries Fine Print on realistic examples of their own. To rehearse that, on 8 December we wrote a new
15 kV switchgear package in layouts the rules had not been developed on: an **email** quote (`.md`), a **Word** proposal
whose terms sit in a table, an **Excel** quotation with a line-item total, and a two-page **PDF** whose price uses dot
leaders and whose terms are in footnotes and a "scope clarifications" page. All four vendors are fictional.

**Not independent:** the same developer wrote the quotes and the key. The key (`key.json`, SHA-256 `f3640a72…9cf5`) was
written before the first run. Re-run: `python eval/judgesim/run.py`.

| | Fields right | Wrong | Missed |
|---|---|---|---|
| **First run, as it came out** ([firstrun_scored.txt](firstrun_scored.txt)) | **32 of 36** | **0** | 4 |
| After general fixes (not blind) ([afterfix_scored.txt](afterfix_scored.txt)) | 36 of 36 | 0 | 0 |

Fields per bid: price, validity, price basis, lead time (with when it starts), liquidated damages, deposit, taxes,
exclusions, warranty.

**The four misses, and the general fix for each** (none names a vendor or a value):

- Excel total on a row whose label cell is just "Total" (`3  Total  1,243,750`): now read as the bid price when nothing
  better is found.
- A PDF price line with dot leaders (`Base bid, 7-section lineup as specified ........ $1,158,200`): the leaders split the
  sentence, so "base bid" and "lump sum" prices are now also read from the raw line, and only with a currency sign.
- "Taxes | Excluded" in a spreadsheet and "Taxes and duties are excluded." in a PDF: both now read as taxes not included.
- A quote date after the quote number on one line (`Quotation HG-4471   Date: November 30, 2026`): now read.

**The decision on this package** (`fineprint award eval/judgesim/docs/* --award-by 2026-12-20 --need-by 2027-12-01`):
the lowest paper bid (Halcyon) is put on hold, because its quote closes before the award date, and the memo lists its
excluded scope, seller-revisable price and the longest lead time. Vantage leads provisionally, with the one question that
settles it (its freight). The memo also warns that Vantage arrives after the need-by date at its own quoted lead time,
and names Orion and Meridia as on time.

The real-document tests were re-run after these fixes with no change: held-out terms 22 correct, 0 wrong; judge
simulation 24/24; the three blind tests unchanged (22/22, 20/22, 21 right and 1 wrong).

# Baseline: Fine Print against one plain prompt to a model

Run by the team on 6 December 2026 (commit fbf1078), `python eval/baseline/run.py`, model `claude-haiku-5-5` (the
model Fine Print's optional `--llm` mode uses). Same documents, same answer keys, same scorers. Fine Print ran rules
only. Recorded as it came out.

One thing favours Fine Print here: these six documents are the judge-simulation proposals and the Glenwood quotes,
which Fine Print's rules were fixed against after their first runs (both are reported as "not blind" elsewhere). The
model saw them fresh. Fine Print's blind first runs on the same documents were weaker (13/24 on the proposals, 23% recall
on the Glenwood quotes), though with no wrong or invented values on the Glenwood quotes.

The baseline was given more help than a real user would give: the same document text Fine Print reads, a definition of
every field, the warning categories by name, and permission to decline an award.

| | Fine Print (rules only) | One prompt, Claude Haiku 5.5 |
|---|---|---|
| Terms right (2 vendor proposals, 4 city quotes) | **46 / 46** | 42 / 46 |
| Wrong values | **0** | 3 |
| Invented values (a term the document does not state) | **0** | 3 |
| Missed | 0 | 1 |
| Precision | **100%** | 88% |
| Warnings a buyer must see | 11 / 12 | 11 / 12 |
| Glenwood award decisions (withhold or Wesco) | 2 / 2 | 2 / 2 |
| Names the city's actual award (Wesco) as the leader | **2 / 2** | 1 / 2 |
| Cost and time | **$0**, offline, under 1 s | $0.0185, 95 s |

The baseline's errors:
- GE Vernova proposal: a **firm** price read as able to move; the delivery term (Incoterm) missed.
- Border States: prepaid, absorbed freight ("PPA prepaid & allow") read as extra; **invented** net 31 days from
  "NET 25TH PROX (31)" and **invented** "taxes excluded".
- Rexel: **invented** a statement on liquidated damages the quote does not make.
- Western United: lead time merged across three product sets (24 to 34 weeks) instead of read per set.

What this shows, honestly: a capable model reads most terms well when it is told exactly what to look for. Fine Print's
advantage in reading is that it reports nothing it cannot quote (0 invented, 0 wrong); the errors above are the kind
that change money in a leveling (a firm price treated as movable, prepaid freight priced as extra). Everything after
reading (true cost from the official index, the breaking point, the provisional award with the question that settles
it, the negotiation brief) is computed by tested code, not asked of a model.

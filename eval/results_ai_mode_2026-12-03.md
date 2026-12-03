# AI reading mode: measured results (2026-12-03)

Run on the team's Windows machine, Python 3.11, pypdf 7.2.0, model `claude-haiku-5-5`, after commit 7a87a63.
Rules-only runs on the same commit are shown for comparison.

| Test | Rules only (offline, $0) | Rules + model |
|---|---|---|
| Real terms of sale, development (4 docs) | 100% precision, 100% recall | 100% precision, 100% recall |
| Real terms of sale, held-out (3 docs) | 100% precision, 96% recall | 100% precision, 100% recall (model caught GE's storage clause) |
| False alarms (terms of sale) | 0 | 0 |
| Real vendor proposals, judge simulation (2 docs, 24 fields) | 24/24, contradictions 4/4 | 24/24, contradictions 4/4 |
| Bundled sample package, end to end | 28/28 terms, 6/6 checks | 28/28 terms, 6/6 checks |
| Cost per document | $0 | about $0.003 (terms of sale), $0.006 (28-29 page proposal) |
| Time per document | 1-7 s | 15-43 s |

Model agreement on the two real proposals: confirmed 14 and 12 rule readings; 4 and 8 readings were model-only
(shown for review, never priced); 6 and 6 readings differed from a cited rule value and were ignored.

Notes for honest reporting:
- The judge-simulation proposals and the held-out terms of sale were used while fixing the rules, so these are no longer
  blind numbers. The first blind runs were: held-out terms of sale 88% precision / 61% recall (rules only), and the
  proposals 13/24 with 0/4 contradictions flagged (eval/judge/results_firstrun.json).
- The first full model run exposed four merge errors (duplicated milestones, lead time, and a model-only exclusion that
  changed a ranking). Fixed in 7a87a63: money, rankings and dates now use only rule or rule-confirmed readings.

# Does confidence mean anything? (calibration check)

`python eval/calibration/run.py` re-runs the four scored real-document tests (judge, blind, blind2, blind3) with the
rules-only reader and records the confidence Fine Print gave each value it reported. 90 values were reported.

| Confidence | Values reported | Right | Wrong or false alarm | Share right |
|---|---|---|---|---|
| 0.85 and above | 52 | 50 | 2 | 96% |
| 0.75 to 0.84 | 34 | 33 | 1 | 97% |
| below 0.75 | 4 | 4 | 0 | 100% |

The three errors, all in blind3:

- an expiry date read wrong (0.90)
- liquidated damages reported where the key says none (0.85)
- a tariff pass-through reported where the key says none (0.75)

## What this shows, plainly

- **What a value is worth comes from its quote, not from its score.** Every value Fine Print reported was right about
  96% of the time, in every band.
- **The confidence score does not yet separate right values from wrong ones.** Two of the three errors carried 0.85 or
  more. The sample is also small: 3 errors in 90 values.
- **So confidence is not a safety gate, and we don't present it as one.** What protects the buyer is this:
  - each value carries the verbatim line it came from, one click away;
  - values with no quote are never priced;
  - every document in these tests was sent for a person's review (90 of 90 values).
- **The review flag is just as blunt.** It catches every error here, but only because it is raised on every
  document. Making confidence and review discriminate is open work. It needs more labelled errors than these
  tests have.

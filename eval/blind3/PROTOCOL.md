# Third blind test: two more real public bid sets

- **Key:** written by a separate agent that was told not to read Fine Print's code, tests or earlier keys. It found the
  documents on the public web and wrote `key.json` from their text alone. Committed here before Fine Print reads the
  documents; no Fine Print code changes between this commit and the first scored run, which is reported as it comes out.
- **Set 1, Hamburg Township, MI (2025):** three real quotes for a 3-year generator maintenance agreement (six
  generators); award: Total Energy Systems, $17,388, board vote 6-0 on 2025-09-02 (minutes linked in key.json).
  A service agreement, not equipment: most equipment terms are absent by design.
- **Set 2, Tupelo Water & Light, MS (2023):** four real bid proposals for a 161:15 kV, 22.5/30/37.5 MVA power
  transformer, scanned pages (read by OCR). The engineer's evaluation of 31 March 2023 recommends Howard at
  $1,098,300 (with a 5-year warranty) although GE-Prolec bid $972,551; the council's approval was not found, so this
  set's "award" is the engineer's recommendation.
- **Not tuned for:** a service agreement, a 161 kV power transformer, or scanned bid proposals.
- **Page ranges** came from the agent's text extraction and are checked against the PDFs before the run, without
  changing any expected value.

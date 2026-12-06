# Second blind test: Town of Bluffton, SC (three real standby-generator quotes, 2023)

- **Who wrote the key:** a separate agent that was told not to read Fine Print's code, tests or earlier keys. It found the
  document itself on the public web and wrote `key.json` from the document text alone.
- **When:** the key was committed (this commit) before Fine Print was run on the documents. No Fine Print code is
  changed between this commit and the first scored run. The first run is reported as it comes out, and any later run is
  reported separately as not blind.
- **Not tuned for:** generators. Every earlier document was switchgear, transformers or manufacturers' terms of sale.
- **Documents:** public records, not stored here (see README.txt for the URLs and the page split). The key's verbatim
  snippets came from the agent's text extraction; page boundaries are inferred and are checked against the PDF before
  the run, without changing any expected value.
- **Judgment calls the key-writer flagged itself:** PowerSecure's 50% deposit / balance 30 days after delivery is
  keyed as net 30; lead times are min-max across components; Emergency Power Systems ships to its own branch for pickup
  but is keyed as freight not extra. These are scored as written.

- **Page split checked against the PDF (8 pages) before the run:** EPS p.1, PowerSecure pp.2-4, Blanchard pp.5-8, as the
  key inferred. No expected value was changed. Scoring rules are fixed in run.py, committed with this note before the run.

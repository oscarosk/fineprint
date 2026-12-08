"""Screening against the real OFAC SDN list: do honest bidders stay clear, and do listed names get caught?

    python eval/screening/run.py path/to/sdn.csv

sdn.csv is OFAC's Specially Designated Nationals list (download it from OFAC's Sanctions List Service). It is not
committed: it changes often, and a stale copy would give stale answers.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fineprint.prequal import load_screening_list, screen  # noqa: E402

# Every bidder name in Fine Print's tests (real ones from public bid records, and the fictional sample suppliers),
# plus large real equipment makers. None of them is on the SDN list.
CLEAR = ["Border States", "Rexel", "Wesco", "Western United", "Emergency Power Systems", "Cummins Sales and Service",
         "Harbor Switchgear Co.", "Kestrel Power Systems", "Northvolt Electric", "Virginia Transformer Corp", "GE Vernova",
         "Bharat Electricals Pvt Ltd", "Northstar Generators", "Ridgeline Transformer", "Cobalt UPS Systems",
         "Hitachi Energy", "Siemens Energy", "ABB Inc.", "Eaton Corporation", "Schneider Electric", "WEG Transformers USA",
         "SPX Transformer Solutions", "Howard Industries", "Pennsylvania Transformer", "JST Power Equipment", "Ermco",
         "Generac Power Systems", "Caterpillar Inc.", "Kohler Power"]
# Names on the list, written the way a bid might write them (legal suffix added, case changed).
LISTED = ["Banco Nacional de Cuba S.A.", "Aerocaribbean Airlines Ltd", "Mahan Air"]

if __name__ == "__main__":
    t = time.time()
    names = load_screening_list(sys.argv[1])
    print(f"{len(names)} names and aliases loaded in {time.time() - t:.2f}s")
    t = time.time()
    fp = [(v, screen(v, names)) for v in CLEAR]
    fp = [(v, h) for v, h in fp if h]
    tp = [v for v in LISTED if screen(v, names)]
    print(f"honest bidders flagged: {len(fp)} of {len(CLEAR)}")
    for v, h in fp:
        print(f"  {v} -> {h[0]['listed_as']}")
    print(f"listed names caught: {len(tp)} of {len(LISTED)}")
    print(f"{len(CLEAR) + len(LISTED)} names screened in {time.time() - t:.1f}s")

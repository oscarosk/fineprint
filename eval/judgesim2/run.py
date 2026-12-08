"""Score read_terms on the judge-style package against key.json (written before the first run). Prints every field."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from fineprint.specialists import read_terms  # noqa: E402

key = json.loads((HERE / "key.json").read_text())["bids"]
right = total = 0
for f, k in key.items():
    T = {}
    for t in read_terms(str(HERE / "docs" / f), use_llm=False).result["terms"]:
        T.setdefault(t["type"], []).append(t["value"])
    first = lambda kind: (T.get(kind) or [{}])[0]  # noqa: E731
    deposit = next((v["milestone_pct"] for v in T.get("payment_terms", []) if v.get("milestone") == "order" and "milestone_pct" in v), 0)
    lt = first("lead_time")
    ld = first("liquidated_damages")
    norm = lambda x: {"off-loading": "unloading", "offloading": "unloading", "field testing": "field testing", "testing": "field testing"}.get(x, x)  # noqa: E731
    got = {
        "bid_price": first("bid_price").get("amount"),
        "currency": first("bid_price").get("currency"),
        "validity": first("quote_validity"),
        "price_basis": first("price_basis").get("basis"),
        "lead_time": {"min_weeks": lt.get("min_weeks"), "max_weeks": lt.get("max_weeks"), "from": lt.get("from")},
        "liquidated_damages": "present" if ld.get("present") else ("refused" if ld.get("present") is False else "not stated"),
        "payment_deposit_pct": deposit,
        "taxes_excluded": bool(T.get("taxes_excluded")),
        "exclusions": sorted({norm(x) for x in sum((v.get("items", []) for v in T.get("exclusion", [])), [])}),
        "warranty_months": first("warranty").get("from_install_months") or first("warranty").get("from_shipment_months") or first("warranty").get("months"),
    }
    if "losses_kw" in k:
        got["losses_kw"] = {v["kind"]: v["kw"] for v in T.get("guaranteed_losses", [])}
    want = {"bid_price": k["bid_price"], "currency": k["currency"], "validity": k["validity"], "price_basis": k["price_basis"],
            "lead_time": {"min_weeks": k["lead_time"]["min_weeks"], "max_weeks": k["lead_time"]["max_weeks"], "from": k["lead_time"]["from"]},
            "liquidated_damages": k["liquidated_damages"], "payment_deposit_pct": k["payment_deposit_pct"],
            "taxes_excluded": k["taxes_excluded"], "exclusions": sorted(norm(x) for x in k["exclusions"]), "warranty_months": k["warranty_months"]}
    if "losses_kw" in k:
        want["losses_kw"] = k["losses_kw"]
    for field, w in want.items():
        g = got[field]
        if field == "exclusions":
            ok = set(w) <= set(g) and all(x in w or x == "commissioning" for x in g)
        elif field == "validity":
            ok = all(g.get({"date": "expires"}.get(a, a)) == b for a, b in w.items())
        else:
            ok = g == w
        right += ok
        total += 1
        print(f"{'OK ' if ok else 'XX '} {f:20} {field:20} key={w}  got={g}")
print(f"\n{right} of {total} fields right")

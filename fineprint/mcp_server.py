"""Fine Print as a Model Context Protocol (MCP) server, so Amber (or any agent) can call each specialist directly,
or the whole chain at once with compare_quotes.

Run:  fineprint-mcp           (stdio transport)
Every call is appended to runs/log.jsonl.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from fineprint import specialists as sp

mcp = _Server("fineprint")
LOG = Path("runs") / "log.jsonl"


def _logged(name: str, fn, **kwargs) -> dict:
    t0 = time.time()
    env = fn(**kwargs)
    out = env.model_dump(mode="json")
    out["run"]["seconds_total"] = round(time.time() - t0, 3)
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "tool": name, "args": kwargs,
                            "confidence": out["confidence"], "needs_human": out["needs_human"],
                            "findings": [x["code"] for x in out["findings"]]}) + "\n")
    return out


@mcp.tool()
def read_terms(document_path: str, use_llm: bool = False) -> dict:
    """Read the commercial terms of one quote, proposal or terms-of-sale document (PDF, .md or .txt).
    Returns each term (validity, price basis, escalation clause, delay pricing, tariffs, taxes, delivery term,
    warranty clock, hold limit, storage, liquidated damages, liability cap, payment, guaranteed losses, bid price,
    exclusions) with the page, line and verbatim quote it came from, a confidence score, and what was not found."""
    return _logged("read_terms", sp.read_terms, path=document_path, use_llm=use_llm)


@mcp.tool()
def check_deadlines(project_path: str, package_id: str, use_llm: bool = False) -> dict:
    """For one package of bids, turn commercial terms into dated risks against the project schedule:
    quotes expiring before the award date, held orders that exceed the vendor's hold limit, delay escalation
    while equipment waits, storage at the buyer's risk, and warranties that end too soon after energization."""
    return _logged("check_deadlines", sp.check_deadlines, project_path=project_path, package_id=package_id, use_llm=use_llm)


@mcp.tool()
def level_true_cost(project_path: str, package_id: str, use_llm: bool = False) -> dict:
    """Rank the bids in a package by true cost: bid price plus priced exclusions, delay escalation, lifetime cost
    of energy losses (USDA/IEEE loss evaluation) and escalation exposure as a P10/P50/P90 range from the official
    price index. Flags when the cheapest bid on paper is not the cheapest. An award always needs a person's approval."""
    return _logged("level_true_cost", sp.level_true_cost, project_path=project_path, package_id=package_id, use_llm=use_llm)


@mcp.tool()
def audit_claim(contract_path: str, letter_path: str, contract_price: float | None = None) -> dict:
    """Check a vendor's price-increase claim. If the contract has an index-linked clause, recompute the allowed
    increase exactly from official index values (share, deadband, cap) and report any overclaim. If the seller sets
    prices at its discretion, benchmark the claim against the official index over the same period."""
    return _logged("audit_claim", sp.audit_claim, contract_path=contract_path, letter_path=letter_path, contract_price=contract_price)


@mcp.tool()
def check_scope(document_paths: list[str], scope_checklist: list[str] | None = None, vendors: list[str] | None = None) -> dict:
    """What each bid leaves out, side by side. For every item (your checklist, or every item any bid mentions) each bid
    is marked excluded, excluded but priced separately (with the bid's own price when it gives one), the buyer's
    responsibility, not offered (vendor says not needed), included, or not mentioned. Every status cites the bid's words.
    'Not mentioned' is never guessed: those items go to a person to ask the vendor."""
    return _logged("check_scope", sp.check_scope, paths=document_paths, checklist=scope_checklist, vendors=vendors)


@mcp.tool()
def compare_quotes(document_paths: list[str], need_by: str | None = None, award_by: str | None = None,
                   energize: str | None = None, allowances: dict[str, float] | None = None,
                   scope_checklist: list[str] | None = None, vendors: list[str] | None = None,
                   index_series: str | None = None, use_llm: bool = False) -> dict:
    """The whole suite in one call, from raw quote files: reads every bid's terms, what each leaves out, its deadlines
    and escalation risk, then ranks bids by true cost (or withholds the ranking and says what is missing).
    allowances: your estimates for excluded scope, e.g. {"freight_pct": 1.5, "rigging_usd": 18000}.
    Returns the leveling result plus the scope matrix. Anything not given is not invented; it is listed under assumptions."""
    t0 = time.time()
    proj, pkg = sp.quick_project(document_paths, need_by=need_by, award_by=award_by, energize=energize, index=index_series,
                                 allowances=allowances, vendors=vendors, scope=scope_checklist)
    out = _logged("compare_quotes", sp.level_true_cost, project_path=proj, package_id=pkg, use_llm=use_llm)
    names = [b["vendor"] for b in json.loads(Path(proj).read_text())["packages"][0]["bids"]]
    scope = sp.check_scope(document_paths, checklist=scope_checklist, vendors=names).model_dump(mode="json")
    out["result"]["scope"] = {"matrix": scope["result"]["matrix"], "excluded_by_every_bid": scope["result"]["excluded_by_every_bid"]}
    seen = {(f["code"], f["message"]) for f in out["findings"]}
    out["findings"] += [f for f in scope["findings"] if (f["code"], f["message"]) not in seen
                        and f["code"] != "excluded_by_every_bid"]  # the leveling already states it, with its pricing consequence
    out["review_reasons"] += [r for r in scope["review_reasons"] if r not in out["review_reasons"]]
    out["needs_human"] = out["needs_human"] or scope["needs_human"]
    out["run"]["seconds_total"] = round(time.time() - t0, 3)
    return out


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

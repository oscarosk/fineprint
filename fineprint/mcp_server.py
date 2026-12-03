"""Fine Print as an MCP server, so Amber (or any agent) can call each specialist directly.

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


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

"""A stand-in for Amber: connects to the Fine Print MCP server over stdio, exactly as an outside agent would, and runs
one bid decision step by step, printing each hand-off.

    python scripts/amber_demo.py                       # the bundled sample bids
    python scripts/amber_demo.py bids/ --need-by 2027-09-15 --award-by 2027-01-08

Nothing here is part of Fine Print itself: it only calls its tools.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample" / "bids"
SUPPORTED = (".pdf", ".txt", ".md", ".xlsx", ".xlsm", ".csv", ".docx")


def say(who: str, text: str) -> None:
    print(f"\n\033[1m{who}\033[0m  {text}")


async def call(s: ClientSession, tool: str, args: dict) -> dict:
    say("Amber ->", f"{tool}({', '.join(f'{k}={v!r}' for k, v in args.items() if k != 'document_paths')}"
                    f"{', ' if len(args) > 1 else ''}{len(args.get('document_paths', []))} files)")
    res = await s.call_tool(tool, args)
    out = json.loads(res.content[0].text)
    say("Fine Print ->", f"confidence {out['confidence']}, needs a person: {out['needs_human']}, "
                         f"{len(out['findings'])} findings, {len(out['sources'])} sources, {out['run'].get('seconds_total', 0)} s")
    return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--need-by")
    ap.add_argument("--award-by")
    ap.add_argument("--vendors")
    a = ap.parse_args()
    files = []
    for f in a.files or [str(SAMPLE / x) for x in ("bid_a_northvolt.md", "bid_b_kestrel.md", "bid_c_harbor.md")]:
        p = Path(f).resolve()
        files += sorted(str(x) for x in p.iterdir() if x.suffix.lower() in SUPPORTED) if p.is_dir() else [str(p)]
    vendors = [v.strip() for v in a.vendors.split(",")] if a.vendors else (None if a.files else ["Northvolt", "Kestrel", "Harbor"])
    need_by = a.need_by or (None if a.files else "2027-09-15")
    award_by = a.award_by or (None if a.files else "2027-01-08")
    server = StdioServerParameters(command=sys.executable, args=["-m", "fineprint.mcp_server"], cwd=str(ROOT))
    async with stdio_client(server) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = [t.name for t in (await s.list_tools()).tools]
            say("Amber", f"connected to Fine Print over MCP: {', '.join(tools)}")
            say("Amber", f"job: decide the award for {len(files)} bids" + (f", needed on site {need_by}" if need_by else ""))
            base = {"document_paths": files, **({"vendors": vendors} if vendors else {}),
                    **({"need_by": need_by} if need_by else {}), **({"award_by": award_by} if award_by else {})}
            lv = await call(s, "compare_quotes", base)
            res = lv["result"]
            if res.get("recommended"):
                say("Fine Print", f"recommended (a person approves): {res['recommended']}")
            elif res.get("provisional"):
                say("Fine Print", res["provisional"]["message"])
            for f in lv["findings"][:4]:
                print(f"     - {f['message'][:220]}")
            gaps = [row for row in res.get("scope", {}).get("matrix", []) if row.get("differs")]
            say("Amber", f"{len(gaps)} scope items differ between bids; asking for the negotiation brief")
            nb = await call(s, "negotiation_brief", {k: v for k, v in base.items() if k in ("document_paths", "vendors", "need_by", "award_by")})
            for f in nb["findings"][:3]:
                print(f"     - {f['message'][:240]}")
            letters = {v: t for v, t in nb["result"]["letters"].items() if t}
            say("Amber", f"{len(letters)} draft letters to review; nothing is sent without a person. First one:")
            if letters:
                v, t = next(iter(letters.items()))
                print("\n".join("     " + ln for ln in t.splitlines()[:12]))
            say("Amber", "hand-off to a person: " + "; ".join(lv["review_reasons"][:3]))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

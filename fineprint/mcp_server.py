"""Fine Print as a Model Context Protocol (MCP) server, so Amber (or any agent) can call each specialist directly,
or the whole chain at once with compare_quotes. Give file paths in full. A file that cannot be used (missing,
unsupported, no readable text) comes back as a structured hand-off to a person, never as an error.

Run:  fineprint-mcp           (stdio transport)
Every call is appended to ~/.fineprint/log.jsonl (or the file FINEPRINT_LOG names).
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from fineprint import specialists as sp

mcp = _Server("fineprint")
# The call log lives in the user's home folder (or FINEPRINT_LOG): an MCP client may start the server in a folder it
# cannot write to, and a log must never break a call.
LOG = Path(os.getenv("FINEPRINT_LOG") or (Path.home() / ".fineprint" / "log.jsonl"))
from fineprint.docs import SUPPORTED  # noqa: E402


def _check_files(paths: list[str]) -> list[str]:
    """Problems with input files, in words a person can act on. Empty when every file can be read."""
    from fineprint.docs import load
    out = []
    for f in paths:
        p = Path(f)
        if not p.is_absolute():
            out.append(f"{f}: give the full path to the file (the server may run in another folder)")
        elif not p.exists():
            out.append(f"{f}: file not found")
        elif p.suffix.lower() not in SUPPORTED:
            out.append(f"{f}: {p.suffix or 'this'} files are not supported yet; save it as PDF, Excel, Word or text")
        else:
            try:
                if len(load(p).text.strip()) < 40:
                    out.append(f"{f}: no readable text (a scanned image?); run OCR or save it as a text PDF")
            except Exception as e:  # noqa: BLE001
                out.append(f"{f}: could not be read ({type(e).__name__})")
    return out


def _refusal(name: str, problems: list[str]) -> dict:
    """The same envelope as a result, so a calling agent always gets structure, never a stack trace."""
    return {"schema_version": "fineprint/0.1", "specialist": name, "result": {"error": "input not usable", "problems": problems},
            "findings": [{"code": "input_not_usable", "severity": "critical", "message": m, "sources": []} for m in problems],
            "sources": [], "confidence": 0.0, "needs_human": True,
            "review_reasons": ["Nothing was analysed: " + "; ".join(problems)], "run": {"seconds_total": 0.0}}


def _logged(name: str, fn, files: list[str] | None = None, **kwargs) -> dict:
    t0 = time.time()
    problems = _check_files(files) if files else []
    if problems:
        out = _refusal(name, problems)
    else:
        try:
            out = fn(**kwargs).model_dump(mode="json")
            # the cost curves are for the buyer's page (fineprint web); an agent has the ranges and the breaking point
            if isinstance(out.get("result"), dict):
                out["result"].pop("what_if", None)
        except Exception as e:  # noqa: BLE001  (an agent gets a structured hand-off, not a crash)
            out = _refusal(name, [f"{name} could not finish: {type(e).__name__}: {str(e)[:200]}"])
    out.setdefault("run", {})["seconds_total"] = round(time.time() - t0, 3)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "tool": name, "args": kwargs,
                                "confidence": out["confidence"], "needs_human": out["needs_human"],
                                "findings": [x["code"] for x in out["findings"]]}, default=str) + "\n")
    except OSError:
        pass
    return out


@mcp.tool()
def read_terms(document_path: str, use_llm: bool = False) -> dict:
    """Read the commercial terms of one quote, proposal or terms-of-sale document (PDF, .md or .txt).
    Returns each term (validity, price basis, escalation clause, delay pricing, tariffs, taxes, delivery term,
    warranty clock, hold limit, storage, liquidated damages, liability cap, payment, guaranteed losses, bid price,
    exclusions) with the page, line and verbatim quote it came from, a confidence score, and what was not found."""
    return _logged("read_terms", sp.read_terms, files=[document_path], path=document_path, use_llm=use_llm)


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
    return _logged("audit_claim", sp.audit_claim, files=[contract_path, letter_path], contract_path=contract_path,
                   letter_path=letter_path, contract_price=contract_price)


@mcp.tool()
def check_scope(document_paths: list[str], scope_checklist: list[str] | None = None, vendors: list[str] | None = None) -> dict:
    """What each bid leaves out, side by side. For every item (your checklist, or every item any bid mentions) each bid
    is marked excluded, excluded but priced separately (with the bid's own price when it gives one), the buyer's
    responsibility, not offered (vendor says not needed), included, or not mentioned. Every status cites the bid's words.
    'Not mentioned' is never guessed: those items go to a person to ask the vendor."""
    return _logged("check_scope", sp.check_scope, files=document_paths, paths=document_paths, checklist=scope_checklist, vendors=vendors)


@mcp.tool()
def check_compliance(spec_path: str, document_paths: list[str], vendors: list[str] | None = None) -> dict:
    """Does each bid meet the specification? Reads the spec's (or RFQ's) ratings and standards: voltage class, BIL,
    amperes by part (bus, switch, fuse, main, breaker), interrupting kA, kVA, phases, frequency, NEMA type, named
    standards (IEEE, ANSI, UL, IEC), bus material, named product styles, minimum dimensions. Each bid is marked meets /
    does not meet / unclear / not stated per requirement, citing the spec line and the bid's own words. A model number
    is never taken as a rating; 'not stated' goes to a person. Scanned specs are read by OCR."""
    from fineprint.compliance import check_compliance as _cc
    return _logged("check_compliance", _cc, files=[spec_path, *document_paths], spec_path=spec_path,
                   document_paths=document_paths, vendors=vendors)


@mcp.tool()
def prequalify_vendor(document_paths: list[str], vendors: list[str] | None = None, award_date: str | None = None,
                      rfq_path: str | None = None, screening_list_path: str | None = None) -> dict:
    """Can we award to each bidder, on what its bid shows? Per bid, cited to page and line: whose terms govern (its own
    terms of sale, the buyer's contract, both, or neither), whether the quote is still open at award_date, listed
    exceptions, what it says about insurance, bonding, licences and references, a visible signature and a contact.
    With rfq_path: what the RFQ requires and whether each bid addresses it. With screening_list_path (an OFAC SDN or
    SAM.gov exclusions CSV, or a text list of names): a name screen with legal suffixes normalised; near matches go to a
    person. Status per bidder: hold (possible list match, or quote closed before award), conditional (what to settle),
    or clear on what the bid shows. Never 'passed' on a list it was not given; a person approves every award."""
    from fineprint.prequal import prequalify_vendor as _pq
    files = [*document_paths] + ([rfq_path] if rfq_path else [])
    return _logged("prequalify_vendor", _pq, files=files, document_paths=document_paths, vendors=vendors,
                   award_date=award_date, rfq_path=rfq_path, screening_list=screening_list_path)


@mcp.tool()
def forecast_lead_time(document_paths: list[str], vendors: list[str] | None = None, award_date: str | None = None,
                       need_by: str | None = None, approval_weeks: float | None = None, transit_weeks: float | None = None,
                       category: str | None = None) -> dict:
    """How long will the equipment really take, and how sure can we be? Per bid: the vendor's quoted lead time (cited,
    with when the clock starts) against the public market range for that equipment (Wood Mackenzie surveys, contractor
    slot data, supplier tables; each with its source, date and URL), a P10/P50/P90 planning range in weeks, arrival
    dates from award_date (plus approval_weeks when the clock starts at approved drawings, plus transit_weeks), and
    whether each point misses need_by. A quote shorter than every public reference is flagged for written confirmation.
    The points are planning points, not fitted probabilities: no delivery history is behind them, and the result says so.
    category (optional): lv_switchgear, mv_switchgear, distribution_transformer, power_transformer, generator_small,
    generator_large or hv_breaker; otherwise it is read from the bids."""
    from fineprint.leadtime import forecast_lead_time as _fl
    return _logged("forecast_lead_time", _fl, files=document_paths, document_paths=document_paths, vendors=vendors,
                   award_date=award_date, need_by=need_by, approval_weeks=approval_weeks, transit_weeks=transit_weeks,
                   category=category)


@mcp.tool()
def award_package(document_paths: list[str], vendors: list[str] | None = None, need_by: str | None = None,
                  award_by: str | None = None, rfq_path: str | None = None, spec_path: str | None = None,
                  screening_list_path: str | None = None, allowances: dict[str, float] | None = None,
                  delay_cost_per_week: float | None = None, use_llm: bool = False) -> dict:
    """From bid files to an award memo in one call: compare_quotes (terms, scope, true-cost ranking), prequalify_vendor,
    and check_compliance when spec_path is given, joined into a Markdown memo: who leads on cost, whether that bidder
    can be awarded on what its bid shows, the next bidder if the leader is on hold, and what to settle first. The
    winner comes from the cost ranking, never from a model; a person approves the award."""
    from fineprint.award import award_package as _ap
    files = [*document_paths] + [p for p in (rfq_path, spec_path) if p]
    return _logged("award_package", _ap, files=files, document_paths=document_paths, vendors=vendors, need_by=need_by,
                   award_by=award_by, rfq_path=rfq_path, spec_path=spec_path, screening_list=screening_list_path,
                   allowances=allowances, delay_cost_per_week=delay_cost_per_week, use_llm=use_llm)


@mcp.tool()
def compare_quotes(document_paths: list[str], need_by: str | None = None, award_by: str | None = None,
                   energize: str | None = None, allowances: dict[str, float] | None = None,
                   scope_checklist: list[str] | None = None, vendors: list[str] | None = None,
                   index_series: str | None = None, delay_cost_per_week: float | None = None, use_llm: bool = False) -> dict:
    """The whole suite in one call, from raw quote files: reads every bid's terms, what each leaves out, its deadlines
    and escalation risk, then ranks bids by true cost (or withholds the ranking and says what is missing).
    allowances: your estimates for excluded scope, e.g. {"freight_pct": 1.5, "rigging_usd": 18000}.
    delay_cost_per_week: what each week of late arrival after need_by costs you; lateness is then priced into the ranking.
    Returns the leveling result plus the scope matrix. Anything not given is not invented; it is listed under assumptions."""
    t0 = time.time()
    problems = _check_files(document_paths)
    if vendors and len(vendors) != len(document_paths):
        problems.append(f"{len(vendors)} vendor names for {len(document_paths)} files")
    if problems:
        return _refusal("compare_quotes", problems)
    proj, pkg = sp.quick_project(document_paths, need_by=need_by, award_by=award_by, energize=energize, index=index_series,
                                 allowances=allowances, vendors=vendors, scope=scope_checklist, delay_cost_per_week=delay_cost_per_week)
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


@mcp.tool()
def negotiation_brief(document_paths: list[str], need_by: str | None = None, award_by: str | None = None,
                      allowances: dict[str, float] | None = None, vendors: list[str] | None = None,
                      delay_cost_per_week: float | None = None, use_llm: bool = False) -> dict:
    """What to ask each vendor for before signing, ranked by the money at stake (median and P90 from the official index),
    the smallest concession that would change the award, how each term compares with seven manufacturers' standard
    terms, a draft letter per vendor (never sent; it quotes only the vendor's own words) and an .ics calendar of every
    date to act on."""
    problems = _check_files(document_paths)
    if problems:
        return _refusal("negotiation_brief", problems)
    proj, pkg = sp.quick_project(document_paths, need_by=need_by, award_by=award_by, allowances=allowances, vendors=vendors,
                                 delay_cost_per_week=delay_cost_per_week)
    return _logged("negotiation_brief", sp.negotiation_brief, project_path=proj, package_id=pkg, use_llm=use_llm)


@mcp.tool()
def compare_quote_contents(quotes: list[dict], need_by: str | None = None, award_by: str | None = None,
                           allowances: dict[str, float] | None = None, scope_checklist: list[str] | None = None,
                           vendors: list[str] | None = None, delay_cost_per_week: float | None = None,
                           with_negotiation: bool = True) -> dict:
    """compare_quotes for an agent that is not on the same machine (for example over HTTP): send the quote files
    themselves. quotes: [{"name": "acme_quote.pdf", "content_base64": "..."}], one per bid (PDF, Excel, Word, CSV or
    text, at most 12 files and 30 MB). Returns the compare_quotes result; with_negotiation adds the negotiation brief
    under result.negotiation. The files are written to a temporary folder, read, and deleted before the answer returns."""
    import base64
    import re as _re
    import shutil
    import tempfile
    if not quotes or len(quotes) > 12:
        return _refusal("compare_quote_contents", ["Send between 1 and 12 quote files."])
    work = Path(tempfile.mkdtemp(prefix="fineprint_mcp_"))
    try:
        paths, total = [], 0
        for i, q in enumerate(quotes):
            try:
                data = base64.b64decode(q.get("content_base64") or "", validate=True)
            except Exception:  # noqa: BLE001
                return _refusal("compare_quote_contents", [f"Quote {i + 1}: content_base64 is not valid base64."])
            total += len(data)
            if total > 30 * 1024 * 1024:
                return _refusal("compare_quote_contents", ["The files are larger than 30 MB together."])
            name = _re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(str(q.get("name") or f"quote{i + 1}.txt")).name) or f"quote{i + 1}.txt"
            p = work / (name if not (work / name).exists() else f"{i + 1}_{name}")
            p.write_bytes(data)
            paths.append(str(p))
        out = compare_quotes(paths, need_by=need_by, award_by=award_by, allowances=allowances, scope_checklist=scope_checklist,
                             vendors=vendors, delay_cost_per_week=delay_cost_per_week)
        if with_negotiation and out.get("result") and "ranking" in out["result"]:
            out["result"]["negotiation"] = negotiation_brief(paths, need_by=need_by, award_by=award_by, allowances=allowances,
                                                             vendors=vendors, delay_cost_per_week=delay_cost_per_week).get("result")
        text = json.dumps(out, default=str)
        for h in (str(work) + os.sep, str(work) + "/", str(work)):  # the server's temporary folder is never shown
            text = text.replace(json.dumps(h)[1:-1], "")
        return json.loads(text)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    """fineprint-mcp                    stdio, for a local client such as Claude Desktop
    fineprint-mcp --http [--host H] [--port P]   streamable HTTP at http://H:P/mcp, for an agent on the network"""
    import sys
    args = sys.argv[1:]
    if "--http" not in args:
        mcp.run()
        return
    opt = lambda k, d: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d  # noqa: E731
    host, port = opt("--host", "127.0.0.1"), int(opt("--port", "8765"))
    print(f"Fine Print MCP over HTTP at http://{host}:{port}/mcp", file=sys.stderr)
    try:  # MCP Python SDK 2.x
        mcp.run(transport="streamable-http", host=host, port=port)
    except TypeError:  # MCP Python SDK 1.x keeps host and port in settings
        mcp.settings.host, mcp.settings.port = host, port
        mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()

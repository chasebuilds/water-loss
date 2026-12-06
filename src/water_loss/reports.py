"""Text, JSON and CSV outputs. Volumes stay in whole gallons and money in cents until printed."""

from __future__ import annotations

import csv
import io
import json
from fractions import Fraction
from typing import Any

from water_loss import __version__
from water_loss.analysis import Analysis, rule_counts
from water_loss.measures import UARL_FORMULA
from water_loss.model import Finding
from water_loss.policy import Policy
from water_loss.rules import RULES
from water_loss.values import dollars, fixed, gal, kgal, mg, money, num

FRAMING = "modeled on the AWWA M36 / IWA water balance"
NOTE = (f"The water balance is {FRAMING}; this is a review tool, not an official AWWA audit "
        "or validation, and it makes no compliance claim. Every finding is a pattern in the "
        "records to review, not a conclusion about anyone. Thresholds and loss assumptions "
        "are local policy examples.")


def note(pol: Policy) -> str:
    """The framing note, opening with the synthetic-data notice only when the policy says the
    records are synthetic, so a utility's own records are never labelled as invented."""
    if not pol.synthetic:
        return NOTE
    who = f"{pol.utility}, its" if pol.utility else "Its"
    return f"All data is synthetic: {who} districts and its sources are invented. {NOTE}"

# (key, label, indent): the balance in the order it is built.
BALANCE_LINES = (
    ("siv_raw", "Production as metered", 0),
    ("master_adjustment", "Master meter adjustment", 1),
    ("siv", "System input volume", 0),
    ("billed_metered", "Billed metered consumption", 1),
    ("billed_exported", "of which wholesale (water exported)", 2),
    ("billed_unmetered", "Billed unmetered consumption", 1),
    ("billed_authorized", "Billed authorized consumption", 0),
    ("unbilled_metered", "Unbilled metered consumption", 1),
    ("unbilled_unmetered", "Unbilled unmetered consumption", 1),
    ("unbilled_authorized", "Unbilled authorized consumption", 0),
    ("authorized", "Authorized consumption", 0),
    ("water_losses", "Water losses", 0),
    ("unauthorized", "Unauthorized consumption", 1),
    ("meter_under", "Customer metering inaccuracies", 1),
    ("data_handling", "Systematic data handling errors", 1),
    ("apparent", "Apparent losses", 0),
    ("real", "Real losses", 0),
    ("nrw", "Non-revenue water", 0),
)
COSTS = {"apparent": "apparent_cost", "real": "real_cost",
         "unbilled_authorized": "unbilled_cost", "nrw": "nrw_cost"}

# Keys whose integer values are cents; JSON prints them as dollars with at most two decimals.
MONEY_KEYS = frozenset(("apparent_cost", "real_cost", "unbilled_cost", "nrw_cost",
                        "retail_rate", "production_cost"))


def all_findings(an: Analysis) -> list[Finding]:
    return sorted(an.inputs.issues + an.findings, key=lambda f: (f.file, f.line, f.rule))


def findings_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["file", "line", "rule", "severity", "subject", "field", "gallons", "text"])
    for f in all_findings(an):
        w.writerow([f.file, f.line, f.rule, f.severity, f.subject, f.field, f.gallons, f.text])
    return buf.getvalue()


def to_plain(v: Any, key: str = "") -> Any:
    """Cents to dollars under the money keys and fractions to two decimals, recursively."""
    if isinstance(v, dict):
        return {k: to_plain(x, k) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_plain(x, key) for x in v]
    if isinstance(v, Fraction):
        return fixed(v, 2)
    if key in MONEY_KEYS and isinstance(v, int) and not isinstance(v, bool):
        return dollars(v)
    return v


def uarl_inputs(an: Analysis) -> dict[str, Any]:
    p = an.policy
    return {"formula": UARL_FORMULA, "mains_miles": fixed(p.mains_miles, 2),
            "service_connections": p.connections,
            "avg_service_length_ft": fixed(p.service_length_ft, 1),
            "lp_miles": an.balance["lp_miles"], "avg_pressure_psi": fixed(p.pressure_psi, 1)}


def to_json(an: Analysis) -> str:
    counts = rule_counts(an)
    p = an.policy
    data: dict[str, Any] = {
        "tool": "water-loss", "version": __version__, "note": note(an.policy), "framing": FRAMING,
        "policy": p.name, "period": {"start": an.totals["start"], "end": an.totals["end"],
                                     "days": p.days},
        "units": {"volumes": "gallons", "flows": "gallons per minute",
                  "money": "dollars"},
        "rates": {"retail_rate": p.retail_rate, "production_cost": p.production_cost,
                  "per": "1,000 gallons"},
        "totals": an.totals, "balance": an.balance, "uarl": uarl_inputs(an),
        "sources": an.sources, "master_meters": an.masters, "meter_age_bands": an.bands,
        "districts": an.districts, "night_flow": an.nights, "monthly": an.monthly,
        "story": an.story,
        "rules": {r: {"severity": RULES[r].severity, "title": RULES[r].title,
                      "count": counts[r]} for r in RULES},
        "findings": [{"file": f.file, "line": f.line, "rule": f.rule, "severity": f.severity,
                      "subject": f.subject, "field": f.field, "gallons": f.gallons,
                      "text": f.text} for f in all_findings(an)],
    }
    return json.dumps(to_plain(data), indent=2, ensure_ascii=False) + "\n"


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]
    out = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    for r in cells:
        out.append("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())
    return out


def ili_text(b: dict[str, Any]) -> str:
    cav = b["ili_caveats"]
    note = ("; the UARL formula was fit on systems with at least 3,000 connections, 32 per "
            "mile and 35 psi, and this system has " + " and ".join(cav) if cav else "")
    return (f"ILI {b['ili']:.2f}: CARL {b['carl_gpd']:,.0f} gal/day (real losses over "
            f"{b['days']} days) over UARL {b['uarl_gpd']:,.0f} gal/day{note}")


def to_text(an: Analysis) -> str:
    t, b, pol = an.totals, an.balance, an.policy
    out = [f"water-loss {__version__}", note(pol), "",
           *([f"Utility: {pol.utility}"] if pol.utility else []), f"Policy: {pol.name}",
           f"Audit period {t['start']} to {t['end']} ({t['days']} days)",
           f"Rows: {t['production_rows']} production rows from {t['sources']} sources, "
           f"{t['master_tests']} master meter tests, {t['accounts']:,} accounts, "
           f"{t['read_rows']:,} reads, {t['unbilled_rows']} unbilled rows, {t['flow_rows']:,} "
           f"district flow readings; data-quality errors {t['data_issues']} (rows left out), "
           f"review findings {t['review_findings']}",
           f"Billing: {t['cycles']:,} billing cycles closed in the period, "
           f"{t['estimated_cycles']:,} on an estimated read",
           "", "Water balance (whole gallons; MG = million gallons)"]
    out += _table(["line", "gallons", "MG", "cost"],
                  [["  " * ind + label, f"{b[k]:,}", mg(b[k]),
                    money(b[COSTS[k]]) if k in COSTS else ""]
                   for k, label, ind in BALANCE_LINES])
    out += ["",
            f"Non-revenue water {num(b['nrw_pct'])}% of system input volume by volume "
            f"({num(b['nrw_pct_supplied'])}% of water supplied, system input volume less "
            f"{b['billed_exported']:,} gal exported), "
            f"{money(b['nrw_cost'])} by cost (apparent losses at the retail rate "
            f"{money(pol.retail_rate)} per 1,000 gal, real losses and unbilled authorized use "
            f"at the variable production cost {money(pol.production_cost)} per 1,000 gal)",
            ili_text(b), UARL_FORMULA + ", with Lm miles of main, Nc service connections, Lp "
            "miles of private service line (curb stop to meter) and P average pressure in psi",
            f"Real losses {b['real_per_connection_day']:.1f} gal per connection per day, "
            f"{b['real_per_mile_day']:,.0f} gal per mile of main per day", ""]
    if an.story:
        out += ["Story: " + an.story["text"], ""]
    out.append("Districts (billed metered consumption in thousand gallons)")
    out += _table(["district", "accounts", "metered", "billed kgal", "estimated kgal",
                   "under-registration kgal", "under %", "meters 15+ yrs"],
                  [[d["district"], d["accounts"], d["metered"], kgal(d["billed"]),
                    kgal(d["estimated"]), kgal(d["under"]), f"{num(d['under_pct'], 2)}%",
                    d["aged"]] for d in an.districts])
    out.append("")
    out.append("Net minimum night flow by district (gpm; step = largest rise between weeks)")
    out += _table(["district", "interval", "weeks", "before", "after", "rise", "step"],
                  [[n["district"], f"{n['interval']} min", len(n["weeks"]),
                    num(n["step"]["before"]) if n["step"] else "-",
                    num(n["step"]["after"]) if n["step"] else "-",
                    num(n["step"]["rise"]) if n["step"] else "-",
                    ("yes, week of " + n["step"]["week"]) if n["step"] and n["step"]["step"]
                    else "no"] for n in an.nights])
    out.append("")
    out.append("Master meters (latest test)")
    out += _table(["meter", "source", "last test", "accuracy", "status"],
                  [[m["meter"], m["source"], m["last_test"], f"{m['last_accuracy']:.2f}%",
                    m["status"]] for m in an.masters])
    out.append("")
    out.append("Production by source")
    out += _table(["source", "meter", "days", "as metered", "corrected"],
                  [[s["source"], s["meter"], s["days"], gal(s["raw"]), gal(s["corrected"])]
                   for s in an.sources])
    out.append("")
    out.append("Findings by rule (a record can carry more than one)")
    counts = rule_counts(an)
    out += _table(["rule", "severity", "count", "title"],
                  [[r, RULES[r].severity, counts[r], RULES[r].title] for r in RULES])
    return "\n".join(out) + "\n"

"""Run everything on loaded inputs: billing cycles, balance, meters, night flow, rules, story."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from water_loss.billing import Billing, billing
from water_loss.checks import review
from water_loss.measures import age_bands, balance, districts, masters, monthly, production
from water_loss.model import Finding, Inputs
from water_loss.night import night
from water_loss.policy import Policy
from water_loss.rules import RULES
from water_loss.story import find_story


@dataclass
class Analysis:
    inputs: Inputs
    policy: Policy
    bill: Billing
    findings: list[Finding]
    balance: dict[str, Any]
    sources: list[dict[str, Any]]
    masters: list[dict[str, Any]]
    bands: list[dict[str, Any]]
    districts: list[dict[str, Any]]
    nights: list[dict[str, Any]]
    monthly: list[dict[str, Any]]
    story: dict[str, Any] | None
    totals: dict[str, Any]

    @property
    def issues(self) -> list[Finding]:
        return sorted(self.inputs.issues, key=lambda f: (f.file, f.line, f.rule))


def rule_counts(an: Analysis) -> dict[str, int]:
    c = Counter(f.rule for f in an.inputs.issues) + Counter(f.rule for f in an.findings)
    return {r: c.get(r, 0) for r in RULES}


def analyze(inp: Inputs, pol: Policy) -> Analysis:
    bill = billing(inp, pol)
    prod = production(inp, pol)
    bal = balance(inp, pol, bill, prod)
    dist = districts(inp, pol, bill)
    nights = night(inp, pol)
    findings = review(inp, pol, bill)
    story = find_story(nights, dist, bal, bill, pol)
    cycles = [c for cs in bill.cycles.values() for c in cs]
    in_period = [c for c in cycles if pol.start < c.end <= pol.end]
    totals: dict[str, Any] = {
        "start": pol.start.isoformat(), "end": pol.end.isoformat(), "days": pol.days,
        "production_rows": len(inp.production), "master_tests": len(inp.tests),
        "accounts": len(inp.customers),
        "metered_accounts": sum(c.metered for c in inp.customers.values()),
        "active_accounts": sum(c.active for c in inp.customers.values()),
        "read_rows": len(inp.reads), "unbilled_rows": len(inp.unbilled),
        "flow_rows": len(inp.flows), "sources": len(prod["sources"]),
        "cycles": len(in_period), "estimated_cycles": sum(c.estimated for c in in_period),
        "data_issues": len(inp.issues), "review_findings": len(findings),
        "subjects_with_findings": len({f.subject for f in findings if f.subject}),
        "dma_districts": len(nights),
    }
    return Analysis(inp, pol, bill, findings, bal, prod["sources"], masters(inp, pol),
                    age_bands(inp, pol, bill), dist, nights, monthly(pol, bill, prod), story,
                    totals)

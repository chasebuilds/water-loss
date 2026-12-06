"""Review rules WL001 to WL010 on rows that passed the data-quality checks.

Each finding is a pattern in the records worth a second look: a misread, a stuck or aging
meter, a gap in a file. None of them removes a row from the balance.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

from water_loss.billing import Billing, Cycle, reads_by_account
from water_loss.measures import meter_age
from water_loss.model import Finding, Inputs
from water_loss.policy import Policy
from water_loss.values import fixed, round_half_up


def _f(file: str, line: int, rule: str, subject: str, field: str, text: str,
       gallons: int = 0) -> Finding:
    return Finding(file, line, rule, "review", subject, field, text, gallons)


def _median(vs: list[Fraction]) -> Fraction:
    s = sorted(vs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def backwards(bill: Billing) -> list[Finding]:
    return [_f("reads.csv", c.line, "WL001", c.account, "read",
               f"read on {c.end} is {-c.gallons:,} gal below the read on {c.start}, with no "
               "meter change and no rollover", -c.gallons)
            for cs in bill.cycles.values() for c in cs if c.kind == "backwards"]


def estimated_runs(inp: Inputs, pol: Policy) -> list[Finding]:
    out = []
    for rows in reads_by_account(inp).values():
        days: list[Any] = []
        run: list[Any] = []
        for r in rows:
            if days and r.day == days[-1]:
                continue
            days.append(r.day)
            if r.estimated:
                run.append(r)
                continue
            if len(run) >= pol.estimated_run:
                out.append(run)
            run = []
        if len(run) >= pol.estimated_run:
            out.append(run)
    return [_f("reads.csv", run[0].line, "WL002", run[0].account, "estimated",
               f"{len(run)} estimated reads in a row from {run[0].day} to {run[-1].day}")
            for run in out]


def zero_runs(inp: Inputs, pol: Policy, bill: Billing) -> list[Finding]:
    out = []
    for acct, cs in bill.cycles.items():
        c = inp.customers[acct]
        if not c.active or not c.metered or c.cls == "irrigation":
            continue
        runs: list[list[Cycle]] = [[]]
        for x in cs:
            if x.gallons == 0:
                runs[-1].append(x)
            elif runs[-1]:
                runs.append([])
        for run in runs:
            if len(run) >= pol.zero_cycles:
                out.append(_f("reads.csv", run[0].line, "WL003", acct, "read",
                              f"zero consumption for {len(run)} billing cycles in a row, "
                              f"{run[0].start + timedelta(days=1)} to {run[-1].end}, on an "
                              f"active {c.cls} account"))
    return out


def spikes(inp: Inputs, pol: Policy, bill: Billing) -> list[Finding]:
    out = []
    for acct, cs in bill.cycles.items():
        ok = [c for c in cs if c.kind in ("normal", "rollover") and not c.after_odd
              and c.days >= 7]
        for c in ok:
            others = [x.per_day for x in ok if x is not c and x.gallons > 0]
            if len(others) < pol.spike_min_history:
                continue
            med = _median(others)
            if c.per_day >= pol.spike_multiple * med and \
                    c.per_day - med >= pol.spike_min_increase_gpd:
                out.append(_f("reads.csv", c.line, "WL004", acct, "read",
                              f"{fixed(c.per_day, 0):,.0f} gal a day from {c.start} to "
                              f"{c.end} against a median of {fixed(med, 0):,.0f} gal a day "
                              "in its other cycles",
                              round_half_up((c.per_day - med) * c.days)))
    return out


def old_meters(inp: Inputs, pol: Policy) -> list[Finding]:
    out = []
    for c in inp.customers.values():
        age = meter_age(pol, c.install_year)
        if c.metered and age is not None and age > pol.meter_max_age:
            out.append(_f("customers.csv", c.line, "WL005", c.account, "meter_install_year",
                          f"meter installed {c.install_year} is {age} years old at the period "
                          f"end, over the {pol.meter_max_age}-year policy"))
    return out


def master_meters(inp: Inputs, pol: Policy) -> list[Finding]:
    last: dict[str, Any] = {}
    for t in sorted(inp.tests, key=lambda t: (t.day, t.line)):
        last[t.meter] = t
    out = []
    for meter in sorted(last):
        t = last[meter]
        days = (pol.end - t.day).days
        if days > pol.master_interval_days:
            out.append(_f("master_meters.csv", t.line, "WL006", meter, "test_date",
                          f"latest test of {meter} ({t.source}) was {t.day}, {days} days "
                          f"before the period end, over the {pol.master_interval_days}-day "
                          "interval"))
        if not pol.master_low <= t.accuracy <= pol.master_high:
            out.append(_f("master_meters.csv", t.line, "WL006", meter, "accuracy_pct",
                          f"latest test of {meter} ({t.source}) read {fixed(t.accuracy, 2)}%, "
                          f"outside the {fixed(pol.master_low, 1)}% to "
                          f"{fixed(pol.master_high, 1)}% band"))
    return out


def production_gaps(inp: Inputs, pol: Policy) -> list[Finding]:
    days: dict[str, set[date]] = defaultdict(set)
    for p in inp.production:
        if pol.start <= p.day <= pol.end:
            days[p.source].add(p.day)
    out = []
    for source in sorted(days):
        have = days[source]
        d = min(have)
        while d < max(have):
            d += timedelta(days=1)
            if d not in have:
                out.append(_f("production.csv", 0, "WL007", source, "date",
                              f"no production row for {source} on {d}; the balance does not "
                              "fill the day"))
    return out


def unbilled_no_method(inp: Inputs) -> list[Finding]:
    return [_f("unbilled.csv", u.line, "WL008", u.district, "method",
               f"{u.use} use of {round_half_up(u.volume):,} gal on {u.day} has no method "
               "(measured or estimated); counted as unbilled unmetered",
               round_half_up(u.volume)) for u in inp.unbilled if not u.method]


def unknown_districts(inp: Inputs, pol: Policy) -> list[Finding]:
    return [_f("customers.csv", c.line, "WL009", c.account, "district",
               f"district {c.district!r} is not in the policy's districts; the account counts "
               "in the system balance but in no district")
            for c in inp.customers.values() if c.district not in pol.districts]


def duplicate_reads(inp: Inputs) -> list[Finding]:
    out = []
    for acct, rows in reads_by_account(inp).items():
        for a, b in zip(rows, rows[1:], strict=False):
            if a.day == b.day:
                out.append(_f("reads.csv", b.line, "WL010", acct, "read_date",
                              f"second read on {b.day} (reads.csv line {a.line} has the same "
                              "date); it adds no billing cycle"))
    return out


def review(inp: Inputs, pol: Policy, bill: Billing) -> list[Finding]:
    found = (backwards(bill) + estimated_runs(inp, pol) + zero_runs(inp, pol, bill)
             + spikes(inp, pol, bill) + old_meters(inp, pol) + master_meters(inp, pol)
             + production_gaps(inp, pol) + unbilled_no_method(inp)
             + unknown_districts(inp, pol) + duplicate_reads(inp))
    return sorted(found, key=lambda f: (f.file, f.line, f.rule, f.subject, f.text))

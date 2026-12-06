"""Billing cycles from customer reads, and billed metered consumption in the audit period.

A cycle runs from the day after one read to the next read of the same account. Its gallons are
the new read less the last one, with three exceptions: a read marked as a meter change starts a
new meter from zero (gallons = the new read); a read below the last one, with the last one in
the top tenth of the register and the new one in the bottom tenth, is a rollover (gallons = the
register size less the last read plus the new read); any other read below the last one is kept
as a negative cycle (WL001), so the next good read restores the total. A second read on the
same date adds no cycle (WL010). A cycle that ends on an estimated read is estimated.

A cycle's gallons are spread evenly over its days, and the days inside the audit period count.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

from water_loss.model import Customer, Inputs, Read
from water_loss.policy import Policy


@dataclass(frozen=True)
class Cycle:
    account: str
    start: date  # the earlier read date; the cycle covers the days after it
    end: date
    gallons: int
    kind: str  # normal, rollover, meter_change or backwards
    estimated: bool
    line: int  # reads.csv line of the read that closes the cycle
    after_odd: bool  # follows a backwards, meter change or estimated read

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def per_day(self) -> Fraction:
        return Fraction(self.gallons, self.days)


def reads_by_account(inp: Inputs) -> dict[str, list[Read]]:
    out: dict[str, list[Read]] = defaultdict(list)
    for r in inp.reads:
        out[r.account].append(r)
    for rows in out.values():
        rows.sort(key=lambda r: (r.day, r.line))
    return dict(out)


def make_cycles(reads: list[Read], rollover: int) -> list[Cycle]:
    out: list[Cycle] = []
    prev: Read | None = None
    odd = False
    for r in reads:
        if prev is None:
            prev = r
            continue
        if r.day == prev.day:
            continue
        if r.meter_change:
            g, kind = r.read, "meter_change"
        elif r.read >= prev.read:
            g, kind = r.read - prev.read, "normal"
        elif prev.read * 10 >= rollover * 9 and r.read * 10 < rollover:
            g, kind = rollover - prev.read + r.read, "rollover"
        else:
            g, kind = r.read - prev.read, "backwards"
        out.append(Cycle(r.account, prev.day, r.day, g, kind, r.estimated, r.line, odd))
        odd = kind in ("backwards", "meter_change") or r.estimated
        prev = r
    return out


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def months(start: date, end: date) -> list[str]:
    out, d = [], date(start.year, start.month, 1)
    while d <= end:
        out.append(month_key(d))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def _spread(c: Cycle, lo: date, hi: date) -> list[tuple[str, int]]:
    """Days of the cycle inside [lo, hi], split by calendar month."""
    a, b = max(c.start + timedelta(days=1), lo), min(c.end, hi)
    out: list[tuple[str, int]] = []
    while a <= b:
        nxt = date(a.year + (a.month == 12), a.month % 12 + 1, 1)
        stop = min(b, nxt - timedelta(days=1))
        out.append((month_key(a), (stop - a).days + 1))
        a = nxt
    return out


@dataclass
class Billing:
    cycles: dict[str, list[Cycle]]
    account_gallons: dict[str, Fraction]  # billed metered in the period, by account
    account_estimated: dict[str, Fraction]
    month: dict[tuple[str, str], list[Fraction]]  # (district, month) -> [actual, estimated]

    def district_total(self, district: str) -> Fraction:
        return sum((a + e for (d, _), (a, e) in self.month.items() if d == district),
                   Fraction(0))


def billing(inp: Inputs, pol: Policy) -> Billing:
    by = reads_by_account(inp)
    cycles = {a: make_cycles(rows, pol.rollover_gal) for a, rows in by.items()}
    gallons: dict[str, Fraction] = {}
    est: dict[str, Fraction] = {}
    month: dict[tuple[str, str], list[Fraction]] = defaultdict(lambda: [Fraction(0),
                                                                        Fraction(0)])
    customers: dict[str, Customer] = inp.customers
    for acct, cs in cycles.items():
        cust = customers[acct]
        if not cust.metered:
            continue
        g, e = Fraction(0), Fraction(0)
        for c in cs:
            for key, n in _spread(c, pol.start, pol.end):
                v = Fraction(c.gallons * n, c.days)
                g += v
                month[(cust.district, key)][1 if c.estimated else 0] += v
                if c.estimated:
                    e += v
        gallons[acct], est[acct] = g, e
    return Billing(cycles, gallons, est, dict(month))

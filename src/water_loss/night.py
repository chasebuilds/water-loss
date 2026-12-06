"""District metered area flows: inflow volume and minimum night flow by district.

A timestamp marks the start of its interval, and the interval (hourly or 15 minutes) is the
most common gap between a district's timestamps. Inflow volume is each reading's gpm times
its interval in minutes. Minimum night flow (MNF) for a day is the lowest hourly average among
the clock hours from the policy's start hour up to its end hour (2 to 4 am: the 02:00 and 03:00
hours); an hour counts when at least half its readings are there. Legitimate night use is the
policy's gallons an hour for each active account in the district, by class (irrigation only in
irrigation months), shown in gpm. Net night flow is MNF less legitimate night use. Weeks start
on Monday; a week with fewer than four measured nights is left out.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

from water_loss.model import Flow, Inputs
from water_loss.policy import Policy
from water_loss.values import fixed, pct, round_half_up


def legit_gpm(inp: Inputs, pol: Policy, district: str, month: int) -> Fraction:
    total = Fraction(0)
    for c in inp.customers.values():
        if c.district == district and c.active:
            if c.cls == "irrigation" and month not in pol.irrigation_months:
                continue
            total += pol.night_use_gph[c.cls]
    return total / 60


def interval_minutes(flows: list[Flow]) -> int:
    stamps = sorted({f.at for f in flows})
    gaps = Counter(int((b - a).total_seconds() // 60) for a, b in zip(stamps, stamps[1:],
                                                                       strict=False))
    gaps.pop(0, None)
    return gaps.most_common(1)[0][0] if gaps else 60


def find_step(values: list[Fraction], min_weeks: int) -> dict[str, Any] | None:
    """The split with the largest rise from the mean before it to the mean after it."""
    best: dict[str, Any] | None = None
    n = len(values)
    for k in range(min_weeks, n - min_weeks + 1):
        before = sum(values[:k], Fraction(0)) / k
        after = sum(values[k:], Fraction(0)) / (n - k)
        if best is None or after - before > best["rise"]:
            mid = (before + after) / 2
            above = sum(v > mid for v in values[k:])
            best = {"k": k, "before": before, "after": after, "rise": after - before,
                    "above": above, "weeks_after": n - k}
    return best


def night(inp: Inputs, pol: Policy) -> list[dict[str, Any]]:
    by: dict[str, list[Flow]] = defaultdict(list)
    for f in inp.flows:
        if pol.start <= f.at.date() <= pol.end:
            by[f.district].append(f)
    hours = range(pol.night_start, pol.night_end)
    out = []
    order = {d: i for i, d in enumerate(pol.districts)}
    for district in sorted(by, key=lambda d: (order.get(d, len(order)), d)):
        flows = by[district]
        step = interval_minutes(flows)
        need = max(1, (60 // step + 1) // 2)
        inflow = sum(f.milli_gpm for f in flows) * step
        slots: dict[tuple[date, int], list[int]] = defaultdict(list)
        for f in flows:
            if f.at.hour in hours:
                slots[(f.at.date(), f.at.hour)].append(f.milli_gpm)
        daily: dict[date, Fraction] = {}
        for (d, _h), vs in slots.items():
            if len(vs) >= need:
                m = Fraction(sum(vs), 1000 * len(vs))
                daily[d] = min(daily.get(d, m), m)
        legit = {m: legit_gpm(inp, pol, district, m) for m in range(1, 13)}
        weeks: dict[date, list[date]] = defaultdict(list)
        for d in daily:
            weeks[d - timedelta(days=d.weekday())].append(d)
        rows = []
        for w in sorted(weeks):
            ds = weeks[w]
            if len(ds) < 4:
                continue
            mnf = sum((daily[d] for d in ds), Fraction(0)) / len(ds)
            lg = sum((legit[d.month] for d in ds), Fraction(0)) / len(ds)
            rows.append({"week": w.isoformat(), "nights": len(ds), "mnf": mnf, "legit": lg,
                         "net": mnf - lg})
        s = find_step([r["net"] for r in rows], pol.mnf_min_weeks)
        found = None
        if s:
            sustain = pct(s["above"], s["weeks_after"])
            found = {"week": rows[s["k"]]["week"], "before": fixed(s["before"], 1),
                     "after": fixed(s["after"], 1), "rise": fixed(s["rise"], 1),
                     "weeks_after": s["weeks_after"], "above": s["above"],
                     "sustain_pct": sustain,
                     "step": s["rise"] >= pol.mnf_step_gpm and sustain >= pol.mnf_sustain_pct,
                     "rise_gpd": round_half_up(s["rise"] * 1440)}
        out.append({
            "district": district, "known": district in pol.districts, "interval": step,
            "readings": len(flows), "inflow": round_half_up(Fraction(inflow, 1000)),
            "nights": len(daily),
            "weeks": [{"week": r["week"], "nights": r["nights"], "mnf": fixed(r["mnf"], 1),
                       "legit": fixed(r["legit"], 1), "net": fixed(r["net"], 1)}
                      for r in rows],
            "step": found})
    return out

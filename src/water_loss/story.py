"""The story finder: patterns the measures show, found by plain rules, never named in advance.

1. Night flow step: the known district whose weekly net minimum night flow rose most between
   the weeks before and after a split, by at least mnf_step_gpm, with at least mnf_sustain_pct
   percent of the later weeks above the midpoint (it stepped up and stayed up), while its share
   of system billed consumption moved by less than billed_flat_pct percent of itself across
   the same split (the customers did not start using more).
2. Aging meters: the known district whose estimated customer meter under-registration, as a
   percent of its billed metered consumption, is highest and at least aging_ratio times the
   system rate (both on retail meters; water exported is left out), other than the district
   in part 1.
"""

from __future__ import annotations

from datetime import date
from fractions import Fraction
from typing import Any

from water_loss.billing import Billing, months
from water_loss.policy import Policy
from water_loss.values import fixed, kgal, num, pct

LEAK_NEXT = ("To investigate: a leak detection survey in that district, recent main or "
             "service breaks, and valves between zones.")
AGING_NEXT = "To investigate: meter testing and a replacement plan for the oldest meters."


def billed_share(bill: Billing, pol: Policy, district: str, split: date) -> tuple[float, float]:
    """The district's percent of system billed metered use in whole months before the split
    and in whole months from it on."""
    before: list[Fraction] = [Fraction(0), Fraction(0)]
    after: list[Fraction] = [Fraction(0), Fraction(0)]
    split_key = f"{split.year:04d}-{split.month:02d}"
    keys = months(pol.start, pol.end)
    for (d, m), (a, e) in bill.month.items():
        if m not in keys:
            continue
        side = before if m < split_key else after if (m > split_key or split.day == 1) \
            else None
        if side is None:
            continue
        side[1] += a + e
        if d == district:
            side[0] += a + e
    return pct(before[0], before[1], 2), pct(after[0], after[1], 2)


def find_story(nights: list[dict[str, Any]], districts: list[dict[str, Any]],
               bal: dict[str, Any], bill: Billing, pol: Policy) -> dict[str, Any] | None:
    leak = None
    for n in sorted(nights, key=lambda n: -(n["step"]["rise"] if n["step"] else 0)):
        s = n["step"]
        if not n["known"] or not s or not s["step"]:
            continue
        b, a = billed_share(bill, pol, n["district"], date.fromisoformat(s["week"]))
        change = pct(Fraction(str(a)) - Fraction(str(b)), Fraction(str(b)))
        if abs(change) < pol.billed_flat_pct:
            leak = {"district": n["district"], **s, "share_before": b, "share_after": a,
                    "share_change_pct": change}
            break
    system = pct(bal["meter_under"], bal["billed_retail_metered"], 2)
    aging = None
    taken = leak["district"] if leak else ""
    for d in sorted(districts, key=lambda d: -d["under_pct"]):
        if d["district"] == taken or not d["metered"]:
            continue
        if Fraction(str(d["under_pct"])) >= pol.aging_ratio * Fraction(str(system)):
            step = next((n["step"] for n in nights if n["district"] == d["district"]), None)
            aging = {**{k: d[k] for k in ("district", "metered", "aged", "aged_pct",
                                          "median_age", "under", "under_pct", "billed")},
                     "system_under_pct": system,
                     "night_step": bool(step and step["step"])}
        break
    if not leak and not aging:
        return None
    parts = []
    if leak:
        x = leak
        parts.append(
            f"Net minimum night flow in {x['district']} stepped up from {num(x['before'])} "
            f"gpm to {num(x['after'])} gpm from the week of {x['week']} and stayed up: "
            f"{x['above']} of the {x['weeks_after']} weeks since sat above the midpoint. That "
            f"is about {x['rise_gpd']:,} gallons a day more water entering the district at "
            f"night, while billed consumption there held flat (its share of system billed "
            f"use was {num(x['share_before'], 2)}% before and {num(x['share_after'], 2)}% "
            f"after). {LEAK_NEXT}")
    if aging:
        y = aging
        lead = "Separately, apparent" if leak else "Apparent"
        quiet = ("Its net night flow shows no step." if not y["night_step"]
                 else "Its night flow also stepped up.")
        parts.append(
            f"{lead} losses in {y['district']} come mostly from an aging meter population: "
            f"{y['aged']} of its {y['metered']} customer meters are {pol.aging_years} years "
            f"or older (median age {y['median_age']} years), and estimated under-registration "
            f"is {kgal(y['under'])} thousand gallons, {num(y['under_pct'], 2)}% of its billed "
            f"metered consumption against {num(y['system_under_pct'], 2)}% across the "
            f"system. {quiet} {AGING_NEXT}")
    return {"leak": leak, "aging": aging, "text": " ".join(parts),
            "under_pct_system": fixed(Fraction(str(system)), 2)}

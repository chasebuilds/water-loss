"""The water balance, modeled on the AWWA M36 / IWA water balance, and the meter measures.

Every volume is summed in exact gallons and rounded to whole gallons once per balance line.
Lines that follow from others (water losses, real losses, non-revenue water) are worked out
from the rounded lines, so the published balance adds up to the gallon.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from fractions import Fraction
from typing import Any

from water_loss.billing import Billing, month_key, months
from water_loss.model import Customer, Inputs, MasterTest
from water_loss.policy import Policy
from water_loss.values import cost, fixed, pct, round_half_up

UARL_FORMULA = "UARL (gallons/day) = (5.41 x Lm + 0.15 x Nc + 7.5 x Lp) x P"


def accuracy_on(tests: list[MasterTest], day: date) -> Fraction:
    """A master meter's accuracy on a day: straight-line between the tests either side of it,
    the nearest test's figure before the first test or after the last."""
    ts = sorted(tests, key=lambda t: (t.day, t.line))
    if day <= ts[0].day:
        return ts[0].accuracy
    if day >= ts[-1].day:
        return ts[-1].accuracy
    for a, b in zip(ts, ts[1:], strict=False):
        if a.day <= day <= b.day:
            if b.day == a.day:
                return b.accuracy
            return a.accuracy + (b.accuracy - a.accuracy) * Fraction(
                (day - a.day).days, (b.day - a.day).days)
    return ts[-1].accuracy  # not reached: the days are sorted


def production(inp: Inputs, pol: Policy) -> dict[str, Any]:
    tests: dict[str, list[MasterTest]] = defaultdict(list)
    for t in inp.tests:
        tests[t.meter].append(t)
    raw: dict[str, Fraction] = defaultdict(Fraction)
    corrected: dict[str, Fraction] = defaultdict(Fraction)
    by_month: dict[str, Fraction] = defaultdict(Fraction)
    days: dict[str, int] = defaultdict(int)
    meter_of: dict[str, str] = {}
    for p in inp.production:
        if not pol.start <= p.day <= pol.end:
            continue
        acc = accuracy_on(tests[p.meter], p.day)
        c = p.volume * 100 / acc
        raw[p.source] += p.volume
        corrected[p.source] += c
        by_month[month_key(p.day)] += c
        days[p.source] += 1
        meter_of[p.source] = p.meter
    sources = [{"source": s, "meter": meter_of[s], "days": days[s],
                "raw": round_half_up(raw[s]), "corrected": round_half_up(corrected[s]),
                "adjustment": round_half_up(corrected[s]) - round_half_up(raw[s])}
               for s in sorted(raw)]
    return {"sources": sources, "raw": sum(raw.values(), Fraction(0)),
            "corrected": sum(corrected.values(), Fraction(0)), "by_month": dict(by_month)}


def meter_age(pol: Policy, year: int | None) -> int | None:
    return None if year is None else pol.end.year - year


def under_registration(gallons: Fraction, accuracy: Fraction) -> Fraction:
    """Gallons a meter at this accuracy failed to register, given what it did register."""
    return gallons * (100 - accuracy) / accuracy


def is_export(c: Customer) -> bool:
    """A wholesale account is water exported through a bulk meter, not a retail customer."""
    return c.cls == "wholesale"


def balance(inp: Inputs, pol: Policy, bill: Billing, prod: dict[str, Any]) -> dict[str, Any]:
    siv_raw = round_half_up(prod["raw"])
    siv = round_half_up(prod["corrected"])
    wholesale, under = Fraction(0), Fraction(0)
    for acct, g in bill.account_gallons.items():
        c = inp.customers[acct]
        if is_export(c):
            # The export meter's error would correct the exported volume (as a master meter
            # test corrects production); it is not a retail apparent loss at the retail rate.
            wholesale += g
            continue
        under += under_registration(g, pol.band(meter_age(pol, c.install_year) or 0)[1])
    billed_metered = round_half_up(sum(bill.account_gallons.values(), Fraction(0)))
    exported = round_half_up(wholesale)
    flat = [c for c in inp.customers.values() if not c.metered and c.active]
    billed_unmetered = round_half_up(pol.unmetered_gpd * pol.days * len(flat))
    period = [u for u in inp.unbilled if pol.start <= u.day <= pol.end]
    unbilled_metered = round_half_up(sum((u.volume for u in period if u.method == "measured"),
                                         Fraction(0)))
    unbilled_unmetered = round_half_up(sum((u.volume for u in period
                                            if u.method != "measured"), Fraction(0)))
    billed = billed_metered + billed_unmetered
    unbilled = unbilled_metered + unbilled_unmetered
    authorized = billed + unbilled
    losses = siv - authorized
    unauthorized = round_half_up(siv * pol.unauthorized_pct / 100)
    meter_under = round_half_up(under)
    data_handling = round_half_up(billed_metered * pol.data_handling_pct / 100)
    apparent = unauthorized + meter_under + data_handling
    real = losses - apparent
    nrw = siv - billed
    apparent_cost = cost(apparent, pol.retail_rate)
    real_cost = cost(real, pol.production_cost)
    unbilled_cost = cost(unbilled, pol.production_cost)
    lp = pol.connections * pol.service_length_ft / 5280
    uarl = (Fraction("5.41") * pol.mains_miles + Fraction("0.15") * pol.connections
            + Fraction("7.5") * lp) * pol.pressure_psi
    carl = Fraction(real, pol.days)
    density = pol.connections / pol.mains_miles
    caveats = []
    if pol.connections < 3000:
        caveats.append("fewer than 3,000 service connections")
    if density < 32:
        caveats.append("fewer than 32 connections per mile of main")
    if pol.pressure_psi < 35:
        caveats.append("average pressure under 35 psi")
    return {
        "siv_raw": siv_raw, "master_adjustment": siv - siv_raw, "siv": siv,
        "billed_metered": billed_metered, "billed_exported": exported,
        "billed_retail_metered": billed_metered - exported,
        "billed_unmetered": billed_unmetered, "unmetered_accounts": len(flat),
        "billed_authorized": billed,
        "unbilled_metered": unbilled_metered, "unbilled_unmetered": unbilled_unmetered,
        "unbilled_authorized": unbilled, "authorized": authorized,
        "water_losses": losses, "unauthorized": unauthorized, "meter_under": meter_under,
        "data_handling": data_handling, "apparent": apparent, "real": real, "nrw": nrw,
        "nrw_pct": pct(nrw, siv), "losses_pct": pct(losses, siv),
        "water_supplied": siv - exported, "nrw_pct_supplied": pct(nrw, siv - exported),
        "apparent_cost": apparent_cost, "real_cost": real_cost, "unbilled_cost": unbilled_cost,
        "nrw_cost": apparent_cost + real_cost + unbilled_cost,
        "days": pol.days,
        "carl_gpd": fixed(carl, 0), "uarl_gpd": fixed(uarl, 0),
        "ili": fixed(carl / uarl, 2) if uarl else 0.0,
        "lp_miles": fixed(lp, 2), "density": fixed(density, 1),
        "real_per_connection_day": fixed(Fraction(real, pol.connections * pol.days), 1),
        "real_per_mile_day": fixed(Fraction(real) / (pol.mains_miles * pol.days), 0),
        "ili_caveats": caveats,
    }


def age_bands(inp: Inputs, pol: Policy, bill: Billing) -> list[dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for lo, acc in pol.bands:
        rows[lo] = {"band": pol.band_label(lo), "accuracy": fixed(acc, 1), "meters": 0,
                    "billed": Fraction(0), "under": Fraction(0)}
    for c in inp.customers.values():
        if not c.metered or is_export(c):
            continue
        lo, acc = pol.band(meter_age(pol, c.install_year) or 0)
        g = bill.account_gallons.get(c.account, Fraction(0))
        r = rows[lo]
        r["meters"] += 1
        r["billed"] += g
        r["under"] += under_registration(g, acc)
    return [{**r, "billed": round_half_up(r["billed"]), "under": round_half_up(r["under"])}
            for r in rows.values()]


def districts(inp: Inputs, pol: Policy, bill: Billing) -> list[dict[str, Any]]:
    out = []
    for d in pol.districts:
        accts = [c for c in inp.customers.values() if c.district == d]
        metered = [c for c in accts if c.metered]
        retail = [c for c in metered if not is_export(c)]
        g = sum((bill.account_gallons.get(c.account, Fraction(0)) for c in metered),
                Fraction(0))
        e = sum((bill.account_estimated.get(c.account, Fraction(0)) for c in metered),
                Fraction(0))
        under = sum((under_registration(bill.account_gallons.get(c.account, Fraction(0)),
                                        pol.band(meter_age(pol, c.install_year) or 0)[1])
                     for c in retail), Fraction(0))
        g_retail = sum((bill.account_gallons.get(c.account, Fraction(0)) for c in retail),
                       Fraction(0))
        ages = [meter_age(pol, c.install_year) or 0 for c in metered]
        aged = sum(a >= pol.aging_years for a in ages)
        out.append({
            "district": d, "accounts": len(accts), "active": sum(c.active for c in accts),
            "metered": len(metered), "billed": round_half_up(g), "estimated": round_half_up(e),
            "estimated_pct": pct(e, g), "under": round_half_up(under),
            "under_pct": pct(under, g_retail, 2), "aged": aged, "aged_pct": pct(aged, len(metered)),
            "median_age": sorted(ages)[len(ages) // 2] if ages else None})
    return out


def masters(inp: Inputs, pol: Policy) -> list[dict[str, Any]]:
    by: dict[str, list[MasterTest]] = defaultdict(list)
    for t in inp.tests:
        by[t.meter].append(t)
    out = []
    for meter in sorted(by):
        ts = sorted(by[meter], key=lambda t: (t.day, t.line))
        last = ts[-1]
        overdue = (pol.end - last.day).days > pol.master_interval_days
        outside = not pol.master_low <= last.accuracy <= pol.master_high
        out.append({"meter": meter, "source": last.source,
                    "tests": [{"date": t.day.isoformat(), "accuracy": fixed(t.accuracy, 2)}
                              for t in ts],
                    "last_test": last.day.isoformat(), "last_accuracy": fixed(last.accuracy, 2),
                    "days_since": (pol.end - last.day).days, "overdue": overdue,
                    "outside": outside,
                    "status": ", ".join(s for s, on in (("test overdue", overdue),
                                                        ("outside band", outside)) if on)
                    or "ok"})
    return out


def monthly(pol: Policy, bill: Billing, prod: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for m in months(pol.start, pol.end):
        a = sum((v[0] for (_, k), v in bill.month.items() if k == m), Fraction(0))
        e = sum((v[1] for (_, k), v in bill.month.items() if k == m), Fraction(0))
        out.append({"month": m, "production": round_half_up(prod["by_month"].get(m, 0)),
                    "billed_actual": round_half_up(a), "billed_estimated": round_half_up(e)})
    return out

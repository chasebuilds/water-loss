"""The local policy: audit period, costs, apparent loss assumptions, UARL inputs, rule limits.

Every number here is an example a made-up utility might choose. The balance is modeled on the
AWWA M36 / IWA water balance, but this policy is not an official AWWA audit, not a validation
and not a compliance statement. A record outside one of these limits is a finding to review.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import Any

from water_loss.model import CLASSES
from water_loss.values import ValueParseError, parse_cents, parse_date

POLICY_TOML = """\
# water-loss policy. These are LOCAL POLICY EXAMPLES for Synthetic Water District (fictional).
# Every number is a choice a utility might make, not a standard. The balance is modeled on the
# AWWA M36 / IWA water balance; this is not an official AWWA audit or validation.

[audit]
name = "Example water loss review policy"
# The utility named in the report header. synthetic = true opens every report with a notice
# that the records are invented; set it to false (or leave it out) for a utility's own records.
utility = "Synthetic Water District (fictional)"
synthetic = true
period_start = "2025-07-01"
period_end = "2026-06-30"
# Districts the utility knows. A customer in any other district is WL009. Districts with
# rows in dma_flows.csv get a minimum night flow trend.
districts = ["North zone", "East zone", "South zone", "West zone", "Central zone",
             "Transmission main"]

[costs]
# Dollars per 1,000 gallons. Apparent losses are valued at the retail rate (water that
# reached a customer but was not billed); real losses and unbilled authorized use at the
# variable production cost (power and chemicals to produce the water that was lost).
retail_rate_per_kgal = "6.85"
variable_production_cost_per_kgal = "1.42"

[apparent]
# Unauthorized consumption as a percent of system input volume, and systematic data handling
# error as a percent of billed metered consumption. Both are default assumptions, not
# measurements.
unauthorized_pct_of_siv = 0.25
data_handling_pct_of_billed = 0.25

# Customer meter accuracy by meter age in whole years (period end year less install year):
# each band starts at min_years and runs to the next band. Billed metered consumption on a
# meter in a band is taken to be accuracy_pct of the true volume.
[[meter_age_band]]
min_years = 0
accuracy_pct = 99.5
[[meter_age_band]]
min_years = 5
accuracy_pct = 99.0
[[meter_age_band]]
min_years = 10
accuracy_pct = 98.0
[[meter_age_band]]
min_years = 15
accuracy_pct = 96.0
[[meter_age_band]]
min_years = 20
accuracy_pct = 94.5

[billing]
# Gallons a day billed to an active account with meter_size none (flat rate).
unmetered_gpd = 160

[uarl]
# Unavoidable annual real losses inputs. avg_service_length_ft is the private part of a
# service line, from the curb stop to the meter (0 when meters sit at the curb).
mains_miles = 62.4
service_connections = 3091
avg_service_length_ft = 22
avg_pressure_psi = 64

[night]
# Minimum night flow: the lowest hourly average inflow among the clock hours from start_hour
# up to end_hour (2 to 4 am), less legitimate night use.
start_hour = 2
end_hour = 4
irrigation_months = [5, 6, 7, 8, 9]

[night_use_gph]
# Legitimate night use per active account, gallons per hour. Irrigation counts only in
# irrigation_months.
residential = 0.8
commercial = 2.5
irrigation = 40
wholesale = 0

[rules]
# A register this size rolls over to zero: a read below the last one, with the last one in
# the top tenth of the register and the new one in the bottom tenth, is a rollover.
rollover_gal = 10000000
# WL002: this many estimated reads in a row.
estimated_run = 3
# WL003: this many billing cycles in a row with zero consumption on an active account that is
# not irrigation (irrigation meters sit idle all winter).
zero_cycles = 3
# WL004: gallons a day in a cycle at least spike_multiple times the account's median of its
# other cycles and at least spike_min_increase_gpd above it, with spike_min_history cycles
# to compare against.
spike_multiple = 4
spike_min_increase_gpd = 300
spike_min_history = 4
# WL005: a customer meter older than this many years.
meter_max_age_years = 25
# WL006: the latest master meter test more than this many days before the period end, or
# outside the accuracy band.
master_test_interval_days = 365
master_accuracy_low = 98.0
master_accuracy_high = 102.0

[story]
# Night flow step: weekly net minimum night flow rising by at least mnf_step_gpm between the
# weeks before and after a split, at least mnf_min_weeks weeks on each side, with at least
# mnf_sustain_pct percent of the later weeks above the midpoint. Billed consumption is flat
# when the district's share of system billed use moved by less than billed_flat_pct percent
# of itself across the same split.
mnf_step_gpm = 12
mnf_min_weeks = 6
mnf_sustain_pct = 80
billed_flat_pct = 10
# Aging meters: the district whose estimated meter under-registration, as a percent of its
# billed metered use, is at least aging_ratio times the system rate.
aging_years = 15
aging_ratio = 1.5
"""


class PolicyError(ValueError):
    """The policy file is unreadable or inconsistent."""


@dataclass(frozen=True)
class Policy:
    name: str
    utility: str
    synthetic: bool
    start: date
    end: date
    districts: tuple[str, ...]
    retail_rate: int  # cents per 1,000 gal
    production_cost: int  # cents per 1,000 gal
    unauthorized_pct: Fraction
    data_handling_pct: Fraction
    bands: tuple[tuple[int, Fraction], ...]  # (min years, accuracy percent), ascending
    unmetered_gpd: Fraction
    mains_miles: Fraction
    connections: int
    service_length_ft: Fraction
    pressure_psi: Fraction
    night_start: int
    night_end: int
    irrigation_months: tuple[int, ...]
    night_use_gph: dict[str, Fraction]
    rollover_gal: int
    estimated_run: int
    zero_cycles: int
    spike_multiple: Fraction
    spike_min_increase_gpd: Fraction
    spike_min_history: int
    meter_max_age: int
    master_interval_days: int
    master_low: Fraction
    master_high: Fraction
    mnf_step_gpm: Fraction
    mnf_min_weeks: int
    mnf_sustain_pct: Fraction
    billed_flat_pct: Fraction
    aging_years: int
    aging_ratio: Fraction

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def band(self, age: int) -> tuple[int, Fraction]:
        """The band (min years, accuracy) a meter of this age falls in."""
        found = self.bands[0]
        for b in self.bands:
            if age >= b[0]:
                found = b
        return found

    def band_label(self, age: int) -> str:
        lo = self.band(age)[0]
        nxt = [b[0] for b in self.bands if b[0] > lo]
        return f"{lo}-{nxt[0] - 1} years" if nxt else f"{lo}+ years"


def _frac(t: dict[str, Any], key: str, default: float | int, lo: float = 0,
          hi: float | None = None, where: str = "policy") -> Fraction:
    v = t.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < lo or (
            hi is not None and v > hi):
        top = f" and at most {hi:g}" if hi is not None else ""
        raise PolicyError(f"{where}.{key} must be a number of at least {lo:g}{top}")
    return Fraction(str(v))


def _int(t: dict[str, Any], key: str, default: int, lo: int = 1, where: str = "policy",
         hi: int | None = None) -> int:
    v = t.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or v < lo or (hi is not None and v > hi):
        raise PolicyError(f"{where}.{key} must be a whole number of at least {lo}")
    return v


def _cents(t: dict[str, Any], key: str, default: str) -> int:
    v = t.get(key, default)
    if not isinstance(v, str):
        raise PolicyError(f"costs.{key} must be text like \"6.85\" (dollars per 1,000 gal)")
    try:
        c = parse_cents(v)
    except ValueParseError as e:
        raise PolicyError(f"costs.{key}: {e}") from e
    if c <= 0:
        raise PolicyError(f"costs.{key} must be more than zero")
    return c


def _table(data: dict[str, Any], name: str) -> dict[str, Any]:
    t = data.get(name, {})
    if not isinstance(t, dict):
        raise PolicyError(f"[{name}] must be a table")
    return t


def _bands(raw: Any) -> tuple[tuple[int, Fraction], ...]:
    if raw is None:
        raw = [{"min_years": 0, "accuracy_pct": 99.5}, {"min_years": 5, "accuracy_pct": 99.0},
               {"min_years": 10, "accuracy_pct": 98.0}, {"min_years": 15, "accuracy_pct": 96.0},
               {"min_years": 20, "accuracy_pct": 94.5}]
    if not isinstance(raw, list) or not raw or not all(isinstance(b, dict) for b in raw):
        raise PolicyError("[[meter_age_band]] must be one or more tables")
    out = sorted((_int(b, "min_years", -1, 0, "meter_age_band"),
                  _frac(b, "accuracy_pct", 0, 50, 110, "meter_age_band")) for b in raw)
    if out[0][0] != 0:
        raise PolicyError("the first meter_age_band must start at min_years = 0")
    if len({b[0] for b in out}) != len(out):
        raise PolicyError("two meter_age_band tables start at the same min_years")
    return tuple(out)


def _bool(t: dict[str, Any], key: str, default: bool) -> bool:
    v = t.get(key, default)
    if not isinstance(v, bool):
        raise PolicyError(f"audit.{key} must be true or false")
    return v


def parse_policy(data: dict[str, Any]) -> Policy:
    au, co, ap = _table(data, "audit"), _table(data, "costs"), _table(data, "apparent")
    bi, ua, ni = _table(data, "billing"), _table(data, "uarl"), _table(data, "night")
    nu, ru, st = _table(data, "night_use_gph"), _table(data, "rules"), _table(data, "story")
    try:
        start = parse_date(str(au.get("period_start", "2025-07-01")))
        end = parse_date(str(au.get("period_end", "2026-06-30")))
    except ValueParseError as e:
        raise PolicyError(f"audit period: {e}") from e
    if end < start:
        raise PolicyError("audit.period_end is before audit.period_start")
    districts = au.get("districts", [])
    if not isinstance(districts, list) or not districts or not all(
            isinstance(d, str) and d for d in districts):
        raise PolicyError("audit.districts must be a list of district names")
    months = ni.get("irrigation_months", [5, 6, 7, 8, 9])
    if not isinstance(months, list) or not all(
            isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 12 for m in months):
        raise PolicyError("night.irrigation_months must be a list of month numbers 1 to 12")
    unknown = sorted(set(nu) - set(CLASSES))
    if unknown:
        raise PolicyError("night_use_gph has unknown classes: " + ", ".join(unknown))
    ns, ne = _int(ni, "start_hour", 2, 0, "night", 23), _int(ni, "end_hour", 4, 1, "night", 24)
    if ne <= ns:
        raise PolicyError("night.end_hour must be after night.start_hour")
    low = _frac(ru, "master_accuracy_low", 98.0, 50, 150)
    high = _frac(ru, "master_accuracy_high", 102.0, 50, 150)
    if high <= low:
        raise PolicyError("policy.master_accuracy_high must be above master_accuracy_low")
    return Policy(
        name=str(au.get("name", "local policy")),
        utility=str(au.get("utility", "")), synthetic=_bool(au, "synthetic", False),
        start=start, end=end, districts=tuple(districts),
        retail_rate=_cents(co, "retail_rate_per_kgal", "6.85"),
        production_cost=_cents(co, "variable_production_cost_per_kgal", "1.42"),
        unauthorized_pct=_frac(ap, "unauthorized_pct_of_siv", 0.25, 0, 100, "apparent"),
        data_handling_pct=_frac(ap, "data_handling_pct_of_billed", 0.25, 0, 100, "apparent"),
        bands=_bands(data.get("meter_age_band")),
        unmetered_gpd=_frac(bi, "unmetered_gpd", 160, 0, None, "billing"),
        mains_miles=_frac(ua, "mains_miles", 62.4, 0.1, None, "uarl"),
        connections=_int(ua, "service_connections", 3091, 1, "uarl"),
        service_length_ft=_frac(ua, "avg_service_length_ft", 22, 0, None, "uarl"),
        pressure_psi=_frac(ua, "avg_pressure_psi", 64, 1, None, "uarl"),
        night_start=ns, night_end=ne, irrigation_months=tuple(months),
        night_use_gph={c: _frac(nu, c, 0, 0, None, "night_use_gph") for c in CLASSES},
        rollover_gal=_int(ru, "rollover_gal", 10_000_000, 1000),
        estimated_run=_int(ru, "estimated_run", 3, 2),
        zero_cycles=_int(ru, "zero_cycles", 3, 2),
        spike_multiple=_frac(ru, "spike_multiple", 4, 1.1),
        spike_min_increase_gpd=_frac(ru, "spike_min_increase_gpd", 300, 0),
        spike_min_history=_int(ru, "spike_min_history", 4, 2),
        meter_max_age=_int(ru, "meter_max_age_years", 25, 1),
        master_interval_days=_int(ru, "master_test_interval_days", 365, 1),
        master_low=low, master_high=high,
        mnf_step_gpm=_frac(st, "mnf_step_gpm", 12, 0.1, None, "story"),
        mnf_min_weeks=_int(st, "mnf_min_weeks", 6, 2, "story"),
        mnf_sustain_pct=_frac(st, "mnf_sustain_pct", 80, 1, 100, "story"),
        billed_flat_pct=_frac(st, "billed_flat_pct", 10, 0, 100, "story"),
        aging_years=_int(st, "aging_years", 15, 1, "story"),
        aging_ratio=_frac(st, "aging_ratio", 1.5, 1, None, "story"),
    )


def load_policy_text(text: str) -> Policy:
    try:
        return parse_policy(tomllib.loads(text))
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise PolicyError(f"cannot read policy {path}: {e}") from e
    return load_policy_text(text)


def default_policy() -> Policy:
    return load_policy_text(POLICY_TOML)

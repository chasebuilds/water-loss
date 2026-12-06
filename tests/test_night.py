"""Minimum night flow: intervals, hourly averages, legitimate use, weeks and the step finder."""

from datetime import date, timedelta
from fractions import Fraction

import pytest
from helpers import POLICY, flow, load, run

from water_loss.night import find_step, interval_minutes, legit_gpm, night

LEGIT_NORTH = Fraction(33, 600)  # (0.8 + 2.5) gal an hour / 60


def nights(values, district="North zone", start=date(2025, 7, 7)):
    """Hours 2 and 3 of each day, both at the day's value in gpm."""
    out = []
    for k, v in enumerate(values):
        d = (start + timedelta(days=k)).isoformat()
        out += [flow(district, f"{d}T02:00", str(v)), flow(district, f"{d}T03:00", str(v))]
    return out


def one(an, district="North zone"):
    return next(n for n in an.nights if n["district"] == district)


def test_clean_world_two_nights_no_weeks():
    n = one(run())
    assert n["interval"] == 60 and n["nights"] == 2 and n["weeks"] == [] and n["step"] is None
    assert n["inflow"] == 2 * (22 * 60 + 2 * 20) * 60 and n["readings"] == 48


def test_mnf_is_the_lowest_hour():
    rows = [flow("North zone", "2025-07-07T02:00", "30"), flow("North zone",
                                                             "2025-07-07T03:00", "12.5")]
    rows += nights([20] * 6, start=date(2025, 7, 8))
    n = one(run(flows=rows))
    assert n["weeks"][0]["mnf"] == round((12.5 + 20 * 6) / 7, 1)


def test_hours_outside_the_window_do_not_count():
    rows = nights([20] * 7) + [flow("North zone", "2025-07-07T04:00", "1")]
    assert one(run(flows=rows))["weeks"][0]["mnf"] == 20.0


def test_quarter_hour_readings_are_averaged_per_hour():
    rows = []
    for d in range(7, 14):
        day = f"2025-07-{d:02d}"
        rows += [flow("Central zone", f"{day}T02:{m:02d}", v)
                 for m, v in ((0, "10"), (15, "20"), (30, "30"), (45, "40"))]
        rows += [flow("Central zone", f"{day}T03:{m:02d}", "30") for m in (0, 15, 30, 45)]
    n = one(run(flows=rows), "Central zone")
    assert n["interval"] == 15 and n["weeks"][0]["mnf"] == 25.0


def test_an_hour_needs_half_its_readings():
    rows = []
    for d in range(7, 14):
        day = f"2025-07-{d:02d}"
        rows += [flow("Central zone", f"{day}T02:00", "5")]
        rows += [flow("Central zone", f"{day}T03:{m:02d}", "30") for m in (0, 15, 30, 45)]
        rows += [flow("Central zone", f"{day}T04:{m:02d}", "30") for m in (0, 15)]
    assert one(run(flows=rows), "Central zone")["weeks"][0]["mnf"] == 30.0


def test_net_is_mnf_less_legitimate_use():
    w = one(run(flows=nights([20] * 7)))["weeks"][0]
    assert w["legit"] == 0.1 and w["net"] == 19.9


def test_legit_gpm_by_class_and_month():
    inp = load()
    assert legit_gpm(inp, POLICY, "North zone", 1) == LEGIT_NORTH
    assert legit_gpm(inp, POLICY, "South zone", 1) == Fraction(8, 600)  # irrigation off
    assert legit_gpm(inp, POLICY, "South zone", 7) == Fraction(40, 60) + Fraction(8, 600)


def test_inactive_accounts_have_no_night_use():
    inp = load()
    assert all(c.status == "inactive" for c in inp.customers.values() if c.account == "A-6")
    assert legit_gpm(inp, POLICY, "South zone", 1) == Fraction(8, 600)


def test_week_needs_four_nights():
    rows = nights([20] * 3)
    assert one(run(flows=rows))["weeks"] == []


def test_weeks_start_on_monday():
    rows = nights([20] * 14, start=date(2025, 7, 9))
    weeks = one(run(flows=rows))["weeks"]
    assert [w["week"] for w in weeks] == ["2025-07-07", "2025-07-14"]
    assert [w["nights"] for w in weeks] == [5, 7]


def test_step_found_and_sustained():
    rows = nights([10] * 56 + [30] * 56)
    s = one(run(flows=rows))["step"]
    assert s["week"] == "2025-09-01" and s["rise"] == 20.0 and s["step"]
    assert s["sustain_pct"] == 100.0 and s["weeks_after"] == 8 and s["rise_gpd"] == 28800


def test_short_bump_is_not_a_step():
    rows = nights([10] * 49 + [40] * 14 + [10] * 49)
    s = one(run(flows=rows))["step"]
    assert not s["step"]


def test_small_rise_is_not_a_step():
    rows = nights([10] * 56 + [15] * 56)
    s = one(run(flows=rows))["step"]
    assert s["rise"] == 5.0 and not s["step"]


def test_flows_outside_the_period_are_left_out():
    rows = nights([20] * 7) + nights([99] * 7, start=date(2026, 7, 6))
    assert len(one(run(flows=rows))["weeks"]) == 1


def test_unknown_district_flows_sort_last():
    rows = nights([20] * 7) + nights([20] * 7, "Zone Z")
    an = run(flows=rows)
    assert [n["district"] for n in an.nights] == ["North zone", "Zone Z"]
    assert not one(an, "Zone Z")["known"]


def test_interval_minutes():
    inp = load(flows=nights([1] * 3))
    assert interval_minutes(inp.flows) == 60
    assert interval_minutes([]) == 60


@pytest.mark.parametrize("vals,k", [([1] * 6 + [9] * 6, 6), ([1] * 8 + [9] * 4, 6),
                                    ([5] * 12, 2)])
def test_find_step_split(vals, k):
    s = find_step([Fraction(v) for v in vals], 2 if k == 2 else 6)
    assert s["k"] == k


def test_find_step_too_short():
    assert find_step([Fraction(1)] * 5, 3) is None


def test_no_flows_no_night_rows():
    assert night(load(flows=[]), POLICY) == []

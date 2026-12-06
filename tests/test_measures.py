"""The water balance worked by hand on the small world, and the meter measures."""

from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest
from helpers import CUSTOMERS, POLICY, PRODUCTION, READS, UNBILLED, cust, mtest, prod, run, unb

from water_loss.measures import UARL_FORMULA, accuracy_on, under_registration
from water_loss.model import MasterTest
from water_loss.values import fixed, round_half_up

AN = run()
B = AN.balance


def T(day, acc, line=2):
    return MasterTest(line, "M", "S", date.fromisoformat(day), Fraction(acc))


TESTS = [T("2025-08-01", "100"), T("2026-03-01", "99")]


@pytest.mark.parametrize("day,acc", [("2025-07-01", "100"), ("2025-08-01", "100"),
                                     ("2026-03-01", "99"), ("2026-06-30", "99")])
def test_accuracy_held_outside_the_tests(day, acc):
    assert accuracy_on(TESTS, date.fromisoformat(day)) == Fraction(acc)


def test_accuracy_straight_line_between_tests():
    mid = accuracy_on(TESTS, date(2025, 11, 15))
    days = (date(2025, 11, 15) - date(2025, 8, 1)).days
    assert mid == 100 - Fraction(days, (date(2026, 3, 1) - date(2025, 8, 1)).days)


def test_accuracy_tests_in_any_order():
    assert accuracy_on(list(reversed(TESTS)), date(2025, 12, 1)) == accuracy_on(
        TESTS, date(2025, 12, 1))


def test_accuracy_single_test():
    assert accuracy_on([T("2026-01-01", "98.5")], date(2025, 7, 1)) == Fraction("98.5")


def test_under_registration():
    assert under_registration(Fraction(99), Fraction(99)) == 1
    assert under_registration(Fraction(1000), Fraction(100)) == 0


def test_siv_raw_and_correction():
    assert B["siv_raw"] == 3_650_000 and B["siv"] > B["siv_raw"]
    assert B["master_adjustment"] == B["siv"] - B["siv_raw"]
    assert AN.sources[0]["days"] == 365 and AN.sources[0]["raw"] == 3_650_000


def test_correction_at_exactly_one_hundred_is_zero():
    an = run(tests=[mtest(test_date="2025-08-01", accuracy="100")])
    assert an.balance["master_adjustment"] == 0


def test_correction_below_one_hundred_raises_volume():
    an = run(tests=[mtest(test_date="2025-08-01", accuracy="98")])
    assert an.balance["siv"] == round_half_up(Fraction(3_650_000 * 100, 98))


def test_billed_lines():
    assert B["billed_metered"] == 708_000 and B["billed_exported"] == 240_000
    assert B["billed_retail_metered"] == 468_000
    assert B["billed_unmetered"] == 160 * 365 and B["unmetered_accounts"] == 1
    assert B["billed_authorized"] == 708_000 + 58_400


def test_unbilled_split_by_method():
    assert B["unbilled_metered"] == 25_000 and B["unbilled_unmetered"] == 8_000
    an = run(unbilled=UNBILLED + [unb(method="")])
    assert an.balance["unbilled_unmetered"] == 33_000


def test_unbilled_outside_the_period_is_left_out():
    an = run(unbilled=UNBILLED + [unb("2026-07-02")])
    assert an.balance["unbilled_metered"] == 25_000


def test_apparent_components():
    assert B["data_handling"] == 1770
    assert B["unauthorized"] == round_half_up(Fraction(B["siv"]) / 400)
    assert B["meter_under"] == 4727
    assert B["apparent"] == B["unauthorized"] + B["meter_under"] + B["data_handling"]


@pytest.mark.parametrize("a,parts", [
    ("billed_metered", ("billed_exported", "billed_retail_metered")),
    ("billed_authorized", ("billed_metered", "billed_unmetered")),
    ("unbilled_authorized", ("unbilled_metered", "unbilled_unmetered")),
    ("authorized", ("billed_authorized", "unbilled_authorized")),
    ("siv", ("authorized", "water_losses")),
    ("water_losses", ("apparent", "real")),
    ("nrw", ("unbilled_authorized", "water_losses")),
    ("siv", ("siv_raw", "master_adjustment")),
])
def test_balance_adds_up_to_the_gallon(a, parts):
    assert B[a] == sum(B[p] for p in parts)


def test_every_balance_line_is_whole_gallons():
    for k in ("siv", "billed_metered", "apparent", "real", "nrw", "meter_under"):
        assert isinstance(B[k], int)


def test_costs_in_cents():
    assert B["apparent_cost"] == round_half_up(Fraction(B["apparent"] * 685, 1000))
    assert B["real_cost"] == round_half_up(Fraction(B["real"] * 142, 1000))
    assert B["unbilled_cost"] == round_half_up(Fraction(33_000 * 142, 1000))
    assert B["nrw_cost"] == B["apparent_cost"] + B["real_cost"] + B["unbilled_cost"]


def test_uarl_formula_by_hand():
    lp = Fraction(3091 * 22, 5280)
    uarl = (Fraction("5.41") * Fraction("62.4") + Fraction("0.15") * 3091
            + Fraction("7.5") * lp) * 64
    assert B["uarl_gpd"] == round_half_up(uarl) == 57461
    assert B["lp_miles"] == 12.88
    assert UARL_FORMULA == "UARL (gallons/day) = (5.41 x Lm + 0.15 x Nc + 7.5 x Lp) x P"


def test_ili_is_carl_over_uarl():
    carl = Fraction(B["real"], 365)
    uarl = (Fraction("5.41") * Fraction("62.4") + Fraction("0.15") * 3091
            + Fraction("7.5") * Fraction(3091 * 22, 5280)) * 64
    assert B["carl_gpd"] == fixed(carl, 0) and B["ili"] == fixed(carl / uarl, 2)


def test_real_losses_per_connection_and_mile():
    assert B["real_per_connection_day"] == fixed(Fraction(B["real"], 3091 * 365), 1)
    assert B["real_per_mile_day"] == fixed(Fraction(B["real"]) / (Fraction("62.4") * 365), 0)


def test_no_caveats_for_the_example_system():
    assert B["ili_caveats"] == []


def test_small_system_caveats():
    pol = replace(POLICY, connections=1200, mains_miles=Fraction(60), pressure_psi=Fraction(30))
    an = run(pol)
    cav = an.balance["ili_caveats"]
    assert len(cav) == 3 and "fewer than 3,000 service connections" in cav


def test_age_bands():
    bands = {b["band"]: b for b in AN.bands}
    assert bands["5-9 years"]["meters"] == 3 and bands["0-4 years"]["meters"] == 0
    assert bands["15-19 years"]["meters"] == 1 and bands["15-19 years"]["billed"] == 0
    assert sum(b["meters"] for b in AN.bands) == 4
    assert sum(b["billed"] for b in AN.bands) == B["billed_retail_metered"]
    assert sum(b["under"] for b in AN.bands) == B["meter_under"]


def test_export_meter_is_not_a_customer_metering_inaccuracy():
    """The wholesale export meter (A-5, 240,000 gal) is a bulk meter whose error would correct
    the exported volume; it is not a retail apparent loss valued at the retail rate."""
    no_export = run(customers=[c for c in CUSTOMERS if c["class"] != "wholesale"],
                    reads=[r for r in READS if r["account"] != "A-5"])
    assert B["meter_under"] == no_export.balance["meter_under"]
    d = {x["district"]: x for x in AN.districts}
    assert d["Transmission main"]["under"] == 0 and d["Transmission main"]["billed"] == 240_000


def test_nrw_share_of_water_supplied():
    assert B["water_supplied"] == B["siv"] - B["billed_exported"]
    assert B["nrw_pct_supplied"] == fixed(Fraction(B["nrw"] * 100, B["water_supplied"]), 1)
    assert B["nrw_pct_supplied"] > B["nrw_pct"]


def test_districts():
    d = {x["district"]: x for x in AN.districts}
    assert list(d) == list(POLICY.districts)
    assert d["North zone"]["billed"] == 432_000 and d["North zone"]["metered"] == 2
    assert d["South zone"]["accounts"] == 3 and d["South zone"]["active"] == 2
    assert d["Transmission main"]["billed"] == 240_000
    assert d["East zone"]["accounts"] == 0 and d["East zone"]["median_age"] is None


def test_aged_meters_counted_by_policy_years():
    an = run(customers=CUSTOMERS[:1] + [cust("A-2", "commercial", "1", "2005")]
             + CUSTOMERS[2:])
    d = {x["district"]: x for x in an.districts}
    assert d["North zone"]["aged"] == 1 and d["North zone"]["aged_pct"] == 50.0


def test_masters_status():
    m = AN.masters[0]
    assert m["meter"] == "MM-1" and m["status"] == "ok" and m["last_accuracy"] == 99.0
    assert m["days_since"] == (date(2026, 6, 30) - date(2026, 3, 1)).days


def test_monthly_production_and_billing():
    assert len(AN.monthly) == 12 and AN.monthly[0]["month"] == "2025-07"
    assert sum(m["billed_actual"] + m["billed_estimated"] for m in AN.monthly) in range(
        707_990, 708_010)


def test_production_outside_the_period_is_left_out():
    an = run(production=PRODUCTION + [prod("2026-07-01")])
    assert an.balance["siv_raw"] == 3_650_000

"""Billing cycles: rollover, meter change, backwards reads, duplicates, and proration."""

from datetime import date
from fractions import Fraction

import pytest
from helpers import READ_DATES, READS, read, run, steady, with_reads

from water_loss.billing import Cycle, _spread, make_cycles, month_key, months
from water_loss.model import Read

ROLL = 10_000_000


def R(day, value, est=False, change=False, line=2):
    return Read(line, "A", date.fromisoformat(day), value, est, change)


def test_normal_cycle():
    cs = make_cycles([R("2026-01-15", 100), R("2026-02-15", 400)], ROLL)
    assert len(cs) == 1 and cs[0].gallons == 300 and cs[0].kind == "normal"
    assert cs[0].days == 31 and cs[0].per_day == Fraction(300, 31)


def test_rollover_cycle():
    cs = make_cycles([R("2026-01-15", 9_990_000), R("2026-02-15", 4_000)], ROLL)
    assert cs[0].kind == "rollover" and cs[0].gallons == 14_000


@pytest.mark.parametrize("prev,new", [(8_000_000, 4_000), (9_990_000, 1_500_000)])
def test_drop_that_is_not_a_rollover_is_backwards(prev, new):
    cs = make_cycles([R("2026-01-15", prev), R("2026-02-15", new)], ROLL)
    assert cs[0].kind == "backwards" and cs[0].gallons == new - prev


def test_meter_change_starts_from_zero():
    cs = make_cycles([R("2026-01-15", 800_000), R("2026-02-15", 2_500, change=True),
                      R("2026-03-15", 6_000)], ROLL)
    assert [c.kind for c in cs] == ["meter_change", "normal"]
    assert [c.gallons for c in cs] == [2_500, 3_500]
    assert cs[1].after_odd and not cs[0].after_odd


def test_same_date_read_adds_no_cycle():
    cs = make_cycles([R("2026-01-15", 100), R("2026-01-15", 100, line=3),
                      R("2026-02-15", 400, line=4)], ROLL)
    assert len(cs) == 1 and cs[0].start == date(2026, 1, 15) and cs[0].gallons == 300


def test_estimated_cycle_and_the_one_after():
    cs = make_cycles([R("2026-01-15", 100), R("2026-02-15", 300, est=True),
                      R("2026-03-15", 500)], ROLL)
    assert cs[0].estimated and not cs[1].estimated and cs[1].after_odd


def test_backwards_then_recovery_keeps_the_total():
    cs = make_cycles([R("2026-01-15", 50_000), R("2026-02-15", 30_000),
                      R("2026-03-15", 56_000)], ROLL)
    assert [c.gallons for c in cs] == [-20_000, 26_000] and sum(c.gallons for c in cs) == 6_000
    assert cs[1].after_odd


def test_no_reads_no_cycles():
    assert make_cycles([], ROLL) == [] and make_cycles([R("2026-01-15", 1)], ROLL) == []


def test_months():
    assert months(date(2025, 7, 1), date(2026, 6, 30))[0] == "2025-07"
    assert len(months(date(2025, 7, 1), date(2026, 6, 30))) == 12
    assert months(date(2025, 12, 5), date(2026, 1, 2)) == ["2025-12", "2026-01"]
    assert month_key(date(2026, 3, 9)) == "2026-03"


def test_spread_splits_by_month_inside_the_window():
    c = Cycle("A", date(2026, 1, 20), date(2026, 3, 5), 450, "normal", False, 2, False)
    assert _spread(c, date(2025, 7, 1), date(2026, 6, 30)) == [("2026-01", 11), ("2026-02", 28),
                                                               ("2026-03", 5)]
    assert _spread(c, date(2026, 2, 1), date(2026, 2, 10)) == [("2026-02", 10)]
    assert _spread(c, date(2026, 4, 1), date(2026, 6, 30)) == []


def test_clean_world_billed_exactly():
    an = run()
    g = an.bill.account_gallons
    # first and last cycles are half in the period (15 of 30 days)
    assert g["A-1"] == 72_000 and g["A-2"] == 360_000 and g["A-5"] == 240_000
    assert g["A-6"] == 0 and "A-4" not in g


def test_billed_month_buckets_add_to_the_account_totals():
    an = run()
    total = sum((a + e for a, e in an.bill.month.values()), Fraction(0))
    assert total == sum(an.bill.account_gallons.values(), Fraction(0))


def test_estimated_consumption_counted_apart():
    vals = steady(6000)
    an = run(reads=with_reads("A-1", vals, estimated={5}))
    assert an.bill.account_estimated["A-1"] == 6000
    assert an.bill.account_gallons["A-1"] == 72_000


def test_rollover_account_billed_through_the_rollover():
    vals = [(ROLL - 30_000 + 6_000 * k) % ROLL for k in range(14)]
    an = run(reads=with_reads("A-1", vals))
    assert an.bill.account_gallons["A-1"] == 72_000
    assert sum(c.kind == "rollover" for c in an.bill.cycles["A-1"]) == 1


def test_meter_change_account_billed_from_the_new_meter():
    vals = steady(6000)
    vals[6:] = [1000 + 6000 * k for k in range(8)]
    an = run(reads=with_reads("A-1", vals, changes={6}))
    assert an.bill.account_gallons["A-1"] == 72_000 - 5000


def test_district_total():
    an = run()
    assert an.bill.district_total("North zone") == 72_000 + 360_000


def test_reads_out_of_order_in_the_file_are_sorted():
    rows = list(reversed(READS))
    assert run(reads=rows).bill.account_gallons == run().bill.account_gallons


def test_read_dates_cover_the_period():
    assert READ_DATES[0] < date(2025, 7, 1) and READ_DATES[-1] > date(2026, 6, 30)


def test_cycle_from_a_single_extra_read():
    rows = READS + [read("A-1", "2025-07-30", 109_000)]
    an = run(reads=rows)
    assert len(an.bill.cycles["A-1"]) == 14
    assert an.bill.account_gallons["A-1"] == 72_000

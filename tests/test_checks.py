"""Each review rule fires on what it should and stays quiet on the noise around it."""

from dataclasses import replace
from fractions import Fraction

import pytest
from helpers import (
    CUSTOMERS,
    POLICY,
    PRODUCTION,
    READ_DATES,
    READS,
    UNBILLED,
    counts_of,
    cust,
    mtest,
    read,
    rules_of,
    run,
    steady,
    unb,
    with_reads,
)

ROLL = 10_000_000


def test_clean_world_fires_nothing():
    assert rules_of() == []


# WL001
def test_backwards_read_fires_once():
    vals = steady(6000)
    vals[5] = vals[4] - 20_000
    an = run(reads=with_reads("A-1", vals))
    f = [x for x in an.findings if x.rule == "WL001"]
    assert len(f) == 1 and f[0].gallons == 20_000 and f[0].subject == "A-1"
    assert rules_of(reads=with_reads("A-1", vals)) == ["WL001"]


def test_recovery_after_backwards_is_not_a_spike():
    vals = steady(6000)
    vals[5] = vals[4] - 30_000
    assert "WL004" not in rules_of(reads=with_reads("A-1", vals))


def test_rollover_is_not_backwards():
    vals = [(ROLL - 30_000 + 6_000 * k) % ROLL for k in range(14)]
    assert rules_of(reads=with_reads("A-1", vals)) == []


def test_meter_change_is_not_backwards():
    vals = steady(6000)
    vals[6:] = [1000 + 6000 * k for k in range(8)]
    assert rules_of(reads=with_reads("A-1", vals, changes={6})) == []


def test_meter_change_flag_missing_makes_it_backwards():
    vals = steady(6000)
    vals[6:] = [1000 + 6000 * k for k in range(8)]
    assert rules_of(reads=with_reads("A-1", vals)) == ["WL001"]


# WL002
@pytest.mark.parametrize("est,n", [({3, 4}, 0), ({3, 4, 5}, 1), ({3, 4, 5, 6}, 1),
                                   ({2, 3, 4, 8, 9, 10}, 2), ({3, 5, 7, 9}, 0)])
def test_estimated_runs(est, n):
    assert counts_of(reads=with_reads("A-1", steady(6000), estimated=est))["WL002"] == n


def test_estimated_run_text():
    an = run(reads=with_reads("A-1", steady(6000), estimated={3, 4, 5}))
    f = next(x for x in an.findings if x.rule == "WL002")
    assert f.text.startswith("3 estimated reads in a row from 2025-09-15 to 2025-11-15")


def test_estimated_run_policy():
    pol = replace(POLICY, estimated_run=4)
    assert counts_of(pol, reads=with_reads("A-1", steady(6000), estimated={3, 4, 5}))[
        "WL002"] == 0


# WL003
def test_zero_run_on_active_account():
    vals = steady(6000)
    vals[6:] = [vals[6]] * 8
    an = run(reads=with_reads("A-1", vals))
    f = [x for x in an.findings if x.rule == "WL003"]
    assert len(f) == 1 and "7 billing cycles" in f[0].text and "residential" in f[0].text


@pytest.mark.parametrize("zeros,n", [(1, 0), (2, 0), (3, 1)])
def test_zero_run_length(zeros, n):
    vals = steady(6000)
    for k in range(5, 5 + zeros):
        vals[k] = vals[4]
    for k in range(5 + zeros, 14):
        vals[k] = vals[4] + 6000 * (k - 4 - zeros)
    assert counts_of(reads=with_reads("A-1", vals))["WL003"] == n


def test_two_separate_zero_runs_are_two_findings():
    vals = [100_000, 106_000, 106_000, 106_000, 106_000, 112_000, 118_000, 118_000, 118_000,
            118_000, 124_000, 130_000, 136_000, 142_000]
    assert counts_of(reads=with_reads("A-1", vals))["WL003"] == 2


def test_inactive_and_irrigation_zero_runs_are_quiet():
    an = run()
    assert all(c.gallons == 0 for c in an.bill.cycles["A-6"])
    assert sum(c.gallons == 0 for c in an.bill.cycles["A-3"]) >= 5
    assert rules_of() == []


# WL004
def test_spike_fires():
    vals = steady(6000)
    for k in range(6, 14):
        vals[k] += 40_000
    an = run(reads=with_reads("A-1", vals))
    f = [x for x in an.findings if x.rule == "WL004"]
    assert len(f) == 1 and f[0].line and f[0].gallons > 30_000


@pytest.mark.parametrize("extra,fires", [(12_000, False), (20_000, True)])
def test_spike_multiple(extra, fires):
    vals = steady(6000)
    for k in range(6, 14):
        vals[k] += extra
    assert ("WL004" in rules_of(reads=with_reads("A-1", vals))) is fires


def test_spike_needs_the_minimum_increase():
    small = {**{a: 600 for a in ("A-1",)}}
    vals = steady(small["A-1"])
    for k in range(6, 14):
        vals[k] += 5_000
    assert "WL004" not in rules_of(reads=with_reads("A-1", vals))


def test_spike_after_an_estimated_read_is_skipped():
    vals = steady(6000)
    for k in range(6, 14):
        vals[k] += 40_000
    assert "WL004" not in rules_of(reads=with_reads("A-1", vals, estimated={5}))


def test_spike_needs_history():
    pol = replace(POLICY, spike_min_history=20)
    vals = steady(6000)
    for k in range(6, 14):
        vals[k] += 40_000
    assert "WL004" not in rules_of(pol, reads=with_reads("A-1", vals))


# WL005
@pytest.mark.parametrize("year,fires", [("2001", False), ("2000", True), ("1990", True)])
def test_old_meter(year, fires):
    rows = [cust("A-1", year=year)] + CUSTOMERS[1:]
    assert ("WL005" in rules_of(customers=rows)) is fires


def test_unmetered_has_no_age():
    assert "WL005" not in rules_of()


# WL006
@pytest.mark.parametrize("tests,n", [
    ([mtest(test_date="2025-06-30")], 0),
    ([mtest(test_date="2025-06-29")], 1),
    ([mtest(accuracy="97.99")], 1),
    ([mtest(accuracy="98.00")], 0),
    ([mtest(accuracy="102.01")], 1),
    ([mtest(test_date="2024-01-01", accuracy="95")], 2),
    ([mtest(test_date="2024-01-01", accuracy="95"), mtest(test_date="2026-01-01")], 0),
])
def test_master_meter(tests, n):
    assert counts_of(tests=tests)["WL006"] == n


# WL007
def test_production_gap():
    rows = [r for r in PRODUCTION if r["date"] not in ("2025-09-01", "2025-09-02")]
    an = run(production=rows)
    f = [x for x in an.findings if x.rule == "WL007"]
    assert len(f) == 2 and f[0].line == 0 and "2025-09-01" in f[0].text


def test_missing_first_days_are_not_gaps():
    rows = [r for r in PRODUCTION if r["date"] > "2025-07-05"]
    assert "WL007" not in rules_of(production=rows)


def test_zero_volume_day_is_not_a_gap():
    rows = [dict(r, volume_gal="0") if r["date"] == "2025-09-01" else r for r in PRODUCTION]
    assert "WL007" not in rules_of(production=rows)


# WL008
def test_unbilled_no_method():
    an = run(unbilled=UNBILLED + [unb(method="")])
    f = [x for x in an.findings if x.rule == "WL008"]
    assert len(f) == 1 and f[0].gallons == 25_000 and "unbilled unmetered" in f[0].text


# WL009
def test_unknown_district():
    rows = [cust("A-1", district="Nrth zone")] + CUSTOMERS[1:]
    an = run(customers=rows)
    assert [f.rule for f in an.findings] == ["WL009"]
    assert an.bill.account_gallons["A-1"] == 72_000
    d = {x["district"]: x for x in an.districts}
    assert d["North zone"]["billed"] == 360_000
    assert an.balance["billed_metered"] == 708_000


# WL010
def test_duplicate_read():
    an = run(reads=READS + [read("A-1", READ_DATES[4], 124_000)])
    f = [x for x in an.findings if x.rule == "WL010"]
    assert len(f) == 1 and f[0].line == len(READS) + 2
    assert [x.rule for x in an.findings] == ["WL010"]


def test_duplicate_read_adds_no_volume():
    an = run(reads=READS + [read("A-1", READ_DATES[4], 124_000)])
    assert an.bill.account_gallons["A-1"] == 72_000


# general
def test_findings_are_sorted_and_review():
    vals = steady(6000)
    vals[5] = vals[4] - 20_000
    an = run(reads=with_reads("A-1", vals), unbilled=UNBILLED + [unb(method="")])
    assert an.findings == sorted(an.findings, key=lambda f: (f.file, f.line, f.rule,
                                                             f.subject, f.text))
    assert {f.severity for f in an.findings} == {"review"}


def test_findings_never_remove_rows():
    vals = steady(6000)
    vals[5] = vals[4] - 20_000
    an = run(reads=with_reads("A-1", vals))
    assert an.bill.account_gallons["A-1"] == Fraction(72_000)

"""Exact reading of money, volumes, flows, dates and times, and display without float noise."""

from datetime import date, datetime
from fractions import Fraction

import pytest

from water_loss import values as v


@pytest.mark.parametrize("text,cents", [("6.85", 685), ("1,234.5", 123450), ("$12", 1200),
                                        ("0.07", 7), ("-5.00", -500), ("-0", 0),
                                        ("  3.1 ", 310)])
def test_parse_cents(text, cents):
    assert v.parse_cents(text) == cents


@pytest.mark.parametrize("text", ["", "abc", "1.234", "$", "1e3", "--1"])
def test_parse_cents_rejects(text):
    with pytest.raises(v.ValueParseError):
        v.parse_cents(text)


@pytest.mark.parametrize("text,frac", [("2.5", Fraction(5, 2)), ("10000", Fraction(10000)),
                                       ("0.1", Fraction(1, 10)), ("1,250", Fraction(1250)),
                                       ("0", Fraction(0)), ("-0", Fraction(0))])
def test_parse_qty_exact(text, frac):
    assert v.parse_qty(text) == frac


def test_parse_qty_three_tenths_is_exact():
    assert v.parse_qty("0.1") * 3 == v.parse_qty("0.3")


@pytest.mark.parametrize("text", ["-1", "-12000", "-0.5"])
def test_parse_qty_negative_is_its_own_error(text):
    with pytest.raises(v.NegativeValue):
        v.parse_qty(text)


@pytest.mark.parametrize("text", ["", "x", "1.2.3", "n/a", "1e5", "-x"])
def test_parse_qty_unreadable_is_not_negative(text):
    with pytest.raises(v.ValueParseError) as e:
        v.parse_qty(text)
    assert not isinstance(e.value, v.NegativeValue)


@pytest.mark.parametrize("text,milli", [("12.3", 12300), ("0", 0), ("7", 7000),
                                        ("1.234", 1234), ("100.05", 100050)])
def test_parse_flow(text, milli):
    assert v.parse_flow(text) == milli


def test_parse_flow_negative_and_unreadable():
    with pytest.raises(v.NegativeValue):
        v.parse_flow("-3.2")
    with pytest.raises(v.ValueParseError):
        v.parse_flow("n/a")
    with pytest.raises(v.ValueParseError):
        v.parse_flow("1.2345")


@pytest.mark.parametrize("text", ["2026-02-30", "2026-13-01", "03/14/2026", "2026-1-5", ""])
def test_parse_date_rejects(text):
    with pytest.raises(v.ValueParseError):
        v.parse_date(text)


def test_parse_date():
    assert v.parse_date("2026-02-28") == date(2026, 2, 28)


@pytest.mark.parametrize("text,at", [("2026-01-05T02:15", datetime(2026, 1, 5, 2, 15)),
                                     ("2026-01-05 03:00", datetime(2026, 1, 5, 3, 0)),
                                     ("2026-01-05T03:00:00", datetime(2026, 1, 5, 3, 0))])
def test_parse_stamp(text, at):
    assert v.parse_stamp(text) == at


@pytest.mark.parametrize("text", ["2026-01-05", "2026-01-05T25:00", "2026-02-30T01:00",
                                  "01/05/2026 02:00", "2026-01-05T2:00"])
def test_parse_stamp_rejects(text):
    with pytest.raises(v.ValueParseError):
        v.parse_stamp(text)


@pytest.mark.parametrize("x,r", [(Fraction(5, 2), 3), (Fraction(-5, 2), -3), (Fraction(7, 3), 2),
                                 (Fraction(-7, 3), -2), (0, 0), (Fraction(1, 2), 1)])
def test_round_half_up(x, r):
    assert v.round_half_up(x) == r


@pytest.mark.parametrize("cents,text", [(0, "$0.00"), (-1, "-$0.01"), (123456, "$1,234.56"),
                                        (-500, "-$5.00"), (5, "$0.05")])
def test_money(cents, text):
    assert v.money(cents) == text


def test_plain_and_dollars():
    assert v.plain(-1) == "-0.01" and v.plain(123456) == "1234.56" and v.plain(0) == "0.00"
    assert v.dollars(0) == 0.0 and str(v.dollars(0)) == "0.0" and v.dollars(12345) == 123.45


@pytest.mark.parametrize("gallons,rate,cents", [(1000, 142, 142), (1500, 685, 1028),
                                                (Fraction(1, 3), 685, 0), (0, 685, 0),
                                                (73_743_540, 142, 10_471_583)])
def test_cost_rounds_once(gallons, rate, cents):
    assert v.cost(gallons, rate) == cents


def test_fixed_never_negative_zero():
    assert str(v.fixed(Fraction(-1, 1000), 1)) == "0.0"
    assert v.fixed(Fraction(-1, 10), 1) == -0.1


@pytest.mark.parametrize("g,text", [(392_352_363, "392.352 MG"), (500, "0.001 MG"),
                                    (-400, "0.000 MG"), (0, "0.000 MG")])
def test_mg(g, text):
    assert v.mg(g) == text


@pytest.mark.parametrize("g,text", [(2_084_000, "2,084.0"), (49, "0.0"), (50, "0.1"),
                                    (-49, "0.0")])
def test_kgal(g, text):
    assert v.kgal(g) == text


def test_gal():
    assert v.gal(Fraction(3, 2)) == "2 gal" and v.gal(1234567) == "1,234,567 gal"


@pytest.mark.parametrize("part,whole,out", [(1, 3, 33.3), (2, 3, 66.7), (0, 0, 0.0),
                                            (-1, 100000, 0.0), (5, 0, 0.0)])
def test_pct(part, whole, out):
    assert v.pct(part, whole) == out


@pytest.mark.parametrize("val,text", [(None, "-"), (-0.04, "0.0"), (1234.56, "1,234.6"),
                                      (Fraction(-1, 20), "-0.1")])
def test_num(val, text):
    assert v.num(val) == text

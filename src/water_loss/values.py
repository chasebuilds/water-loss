"""Dates, volumes and money read exactly, so no total ever carries float noise.

Money is read from text straight into integer cents and printed back with two decimals.
Volumes are read into exact fractions of a gallon and summed in gallons; they are rounded to
whole gallons once, where a balance line is fixed, and only then shown in thousand gallons or
million gallons (MG). Flows are gallons per minute (gpm) read into exact thousandths. Dates
are ISO `YYYY-MM-DD`; timestamps are `YYYY-MM-DDTHH:MM` (a space instead of the T is fine).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from fractions import Fraction

_MONEY = re.compile(r"^(-)?\$?(\d{1,9})(?:\.(\d{1,2}))?$")
_QTY = re.compile(r"^(\d{1,12})(?:\.(\d{1,9}))?$")
_FLOW = re.compile(r"^(\d{1,7})(?:\.(\d{1,3}))?$")
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::00)?$")


class ValueParseError(ValueError):
    """A cell cannot be read as the value it should be."""


class NegativeValue(ValueParseError):
    """A volume or flow that reads as a number below zero."""


def parse_cents(text: str) -> int:
    """'1,234.5' or '1234.50' or '$12' to cents. Commas between thousands are allowed."""
    s = text.strip().replace(",", "")
    m = _MONEY.match(s)
    if not m:
        raise ValueParseError(f"{text!r} is not an amount")
    sign, whole, frac = m.groups()
    cents = int(whole) * 100 + int((frac or "0").ljust(2, "0"))
    return -cents if sign and cents else cents


def parse_qty(text: str) -> Fraction:
    """'2.5' to Fraction(5, 2): a plain decimal, read exactly. A leading minus on an otherwise
    good number raises NegativeValue, so a caller can tell 'below zero' from 'unreadable'."""
    s = text.strip().replace(",", "")
    neg = s.startswith("-")
    m = _QTY.match(s[1:] if neg else s)
    if not m:
        raise ValueParseError(f"{text!r} is not a number")
    whole, frac = m.groups()
    v = Fraction(int(whole)) + (Fraction(int(frac), 10 ** len(frac)) if frac else 0)
    if neg and v:
        raise NegativeValue(f"{text!r} is below zero")
    return v


def parse_flow(text: str) -> int:
    """A flow in gpm with up to three decimals to whole thousandths of a gpm."""
    s = text.strip()
    neg = s.startswith("-")
    m = _FLOW.match(s[1:] if neg else s)
    if not m:
        raise ValueParseError(f"{text!r} is not a flow")
    whole, frac = m.groups()
    v = int(whole) * 1000 + int((frac or "0").ljust(3, "0"))
    if neg and v:
        raise NegativeValue(f"{text!r} is below zero")
    return v


def parse_date(text: str) -> date:
    m = _DATE.match(text.strip())
    if not m:
        raise ValueParseError(f"{text!r} is not a date in the form YYYY-MM-DD")
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError as e:
        raise ValueParseError(f"{text!r} is not a real date") from e


def parse_stamp(text: str) -> datetime:
    m = _STAMP.match(text.strip())
    if not m:
        raise ValueParseError(f"{text!r} is not a timestamp in the form YYYY-MM-DDTHH:MM")
    try:
        return datetime(*(int(g) for g in m.groups()))  # type: ignore[misc]
    except ValueError as e:
        raise ValueParseError(f"{text!r} is not a real time") from e


def round_half_up(x: Fraction | int) -> int:
    """Nearest whole number, halves away from zero, so -2.5 and 2.5 mirror each other."""
    f = Fraction(x)
    q, r = divmod(abs(f.numerator), f.denominator)
    if 2 * r >= f.denominator:
        q += 1
    return -q if f < 0 else q


def money(cents: int) -> str:
    """Cents to '$1,234.56', '-$5.00' for a negative amount, and never '-$0.00'."""
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def plain(cents: int) -> str:
    """Cents to '1234.56' for CSV text."""
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}{c // 100}.{c % 100:02d}"


def dollars(cents: int) -> float:
    """Cents to a float with exactly two decimals for JSON numbers."""
    return round(cents / 100, 2) + 0.0 if cents else 0.0


def cost(gallons: Fraction | int, cents_per_kgal: int) -> int:
    """Gallons valued at a rate per thousand gallons, rounded half up on the cent once."""
    return round_half_up(Fraction(gallons) * cents_per_kgal / 1000)


def fixed(v: Fraction | int, places: int) -> float:
    """A value rounded half up to fixed decimals for display or JSON, never a negative zero."""
    r = round_half_up(Fraction(v) * 10 ** places) / 10 ** places
    return 0.0 if r == 0 else r


def gal(g: Fraction | int) -> str:
    """Whole gallons with thousands commas: '1,234,567 gal'."""
    return f"{round_half_up(g):,} gal"


def kgal(g: Fraction | int, places: int = 1) -> str:
    """Gallons shown in thousand gallons: '1,234.6'. The caller states the unit."""
    return f"{fixed(Fraction(g) / 1000, places):,.{places}f}"


def mg(g: Fraction | int, places: int = 3) -> str:
    """Gallons shown in million gallons: '412.118 MG'."""
    return f"{fixed(Fraction(g) / 1_000_000, places):,.{places}f} MG"


def pct(part: float | Fraction | int, whole: float | Fraction | int, places: int = 1) -> float:
    """Percent rounded half up, 0.0 when there is nothing to divide by, never negative zero."""
    if not whole:
        return 0.0
    return fixed(Fraction(part) * 100 / Fraction(whole), places)


def num(v: float | Fraction | None, places: int = 1) -> str:
    """A rounded number for display: a dash when missing, never a negative zero."""
    if v is None:
        return "-"
    return f"{fixed(Fraction(v), places):,.{places}f}"

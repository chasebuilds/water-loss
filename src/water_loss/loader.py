"""Read the six input files and run the data-quality checks.

master_meters.csv and customers.csv are reference data: anything wrong in them stops the run
with a line number. production.csv, reads.csv, unbilled.csv and dma_flows.csv are checked row
by row. A row with a data-quality error (DQ001 to DQ005) is listed once, under its first error,
and leaves the analysis; every other row stays.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import TypeVar

from water_loss.model import (
    CLASSES,
    CUSTOMER_COLUMNS,
    DMA_COLUMNS,
    MASTER_COLUMNS,
    METER_SIZES,
    METHODS,
    NO,
    PRODUCTION_COLUMNS,
    READ_COLUMNS,
    STATUSES,
    UNBILLED_COLUMNS,
    USES,
    YES,
    Customer,
    Finding,
    Flow,
    Inputs,
    MasterTest,
    Production,
    Read,
    Unbilled,
)
from water_loss.values import (
    NegativeValue,
    ValueParseError,
    parse_date,
    parse_flow,
    parse_qty,
    parse_stamp,
)

FILES = ("production.csv", "master_meters.csv", "customers.csv", "reads.csv", "unbilled.csv",
         "dma_flows.csv")
REQUIRED = {
    "production.csv": PRODUCTION_COLUMNS,
    "master_meters.csv": MASTER_COLUMNS,
    "customers.csv": CUSTOMER_COLUMNS[:5],
    "reads.csv": READ_COLUMNS[:4],
    "unbilled.csv": UNBILLED_COLUMNS,
    "dma_flows.csv": DMA_COLUMNS,
}

T = TypeVar("T")


class InputError(ValueError):
    """A file cannot be read as the table it should be."""


class _RowError(Exception):
    def __init__(self, rule: str, field: str, text: str) -> None:
        super().__init__(text)
        self.rule, self.field, self.text = rule, field, text


def _table(text: str, what: str) -> list[tuple[int, dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿"), newline=""))
    names = [n.strip().lower() for n in reader.fieldnames or []]
    missing = [c for c in REQUIRED[what] if c not in names]
    if missing:
        raise InputError(f"{what}: missing column(s): " + ", ".join(missing))
    reader.fieldnames = names
    return [(reader.line_num, {k: (v or "").strip() for k, v in r.items() if k is not None})
            for r in reader]


def _date(row: dict[str, str], key: str = "date") -> date:
    try:
        return parse_date(row.get(key, ""))
    except ValueParseError as e:
        raise _RowError("DQ001", key, f"{key}: {e}") from e


def _volume(row: dict[str, str], key: str) -> Fraction:
    try:
        return parse_qty(row.get(key, ""))
    except NegativeValue as e:
        raise _RowError("DQ003", key, f"{key}: {e}") from e
    except ValueParseError as e:
        raise _RowError("DQ004", key, f"{key}: {e}") from e


def _need(row: dict[str, str], key: str) -> str:
    v = row.get(key, "")
    if not v:
        raise _RowError("DQ004", key, f"{key} is blank")
    return v


def _flag(row: dict[str, str], key: str) -> bool:
    v = row.get(key, "").lower()
    if v in YES:
        return True
    if v in NO:
        return False
    raise _RowError("DQ004", key, f"{key} {v!r} is not Y, N or blank")


def _issue(file: str, line: int, e: _RowError, subject: str = "") -> Finding:
    return Finding(file, line, e.rule, "error", subject, e.field, e.text)


def _rows(text: str, what: str, subject: str, parse: Callable[[int, dict[str, str]], T]
          ) -> tuple[list[T], list[Finding]]:
    out: list[T] = []
    issues: list[Finding] = []
    for line, r in _table(text, what):
        try:
            out.append(parse(line, r))
        except _RowError as e:
            issues.append(_issue(what, line, e, r.get(subject, "")))
    return out, issues


def parse_masters(text: str) -> list[MasterTest]:
    out: list[MasterTest] = []
    source_of: dict[str, str] = {}
    for line, r in _table(text, "master_meters.csv"):
        where = f"master_meters.csv line {line}"
        meter, source = r["meter"], r["source"]
        if not meter or not source:
            raise InputError(f"{where}: meter and source cannot be blank")
        if source_of.setdefault(meter, source) != source:
            raise InputError(f"{where}: meter {meter} is on {source_of[meter]} earlier")
        try:
            day = parse_date(r["test_date"])
            acc = parse_qty(r["accuracy_pct"])
        except ValueParseError as e:
            raise InputError(f"{where}: {e}") from e
        if not 50 <= acc <= 150:
            raise InputError(f"{where}: accuracy_pct must be from 50 to 150")
        out.append(MasterTest(line, meter, source, day, acc))
    if not out:
        raise InputError("master_meters.csv has no tests")
    return out


def parse_customers(text: str) -> dict[str, Customer]:
    out: dict[str, Customer] = {}
    for line, r in _table(text, "customers.csv"):
        where = f"customers.csv line {line}"
        acct = r["account"]
        if not acct:
            raise InputError(f"{where}: account cannot be blank")
        if acct in out:
            raise InputError(f"{where}: duplicate account {acct}")
        cls, size = r["class"].lower(), r["meter_size"].lower()
        if cls not in CLASSES:
            raise InputError(f"{where}: class must be one of {', '.join(CLASSES)}")
        if size not in METER_SIZES:
            raise InputError(f"{where}: meter_size must be one of {', '.join(METER_SIZES)}")
        year_text = r["meter_install_year"]
        year = None
        if year_text:
            if not year_text.isdigit() or not 1900 <= int(year_text) <= 2100:
                raise InputError(f"{where}: meter_install_year must be a year")
            year = int(year_text)
        elif size != "none":
            raise InputError(f"{where}: a metered account needs meter_install_year")
        status = (r.get("status") or "active").lower()
        if status not in STATUSES:
            raise InputError(f"{where}: status must be active or inactive")
        if not r["district"]:
            raise InputError(f"{where}: district cannot be blank")
        out[acct] = Customer(line, acct, cls, size, year, r["district"], status)
    if not out:
        raise InputError("customers.csv has no accounts")
    return out


def parse_production(text: str, meters: dict[str, str]
                     ) -> tuple[list[Production], list[Finding]]:
    seen: set[tuple[str, date]] = set()

    def one(line: int, r: dict[str, str]) -> Production:
        day = _date(r)
        source, meter = _need(r, "source"), _need(r, "meter")
        if meter not in meters:
            raise _RowError("DQ004", "meter", f"meter {meter} is not in master_meters.csv")
        if meters[meter] != source:
            raise _RowError("DQ004", "source", f"meter {meter} measures {meters[meter]}, not "
                            f"{source}")
        vol = _volume(r, "volume_gal")
        if (source, day) in seen:
            raise _RowError("DQ005", "date", f"{source} already has a row for {day}")
        seen.add((source, day))
        return Production(line, day, source, meter, vol)

    return _rows(text, "production.csv", "source", one)


def parse_reads(text: str, customers: dict[str, Customer]) -> tuple[list[Read], list[Finding]]:
    def one(line: int, r: dict[str, str]) -> Read:
        acct = r.get("account", "")
        if acct not in customers:
            raise _RowError("DQ002", "account", f"account {acct or '(blank)'} is not in "
                            "customers.csv")
        day = _date(r, "read_date")
        v = r.get("read", "").replace(",", "")
        if v.startswith("-") and v[1:].isdigit():
            raise _RowError("DQ003", "read", f"read {v} is below zero")
        if not v.isdigit():
            raise _RowError("DQ004", "read", f"read {r.get('read', '')!r} is not a whole "
                            "number of gallons")
        return Read(line, acct, day, int(v), _flag(r, "estimated"), _flag(r, "meter_change"))

    return _rows(text, "reads.csv", "account", one)


def parse_unbilled(text: str) -> tuple[list[Unbilled], list[Finding]]:
    def one(line: int, r: dict[str, str]) -> Unbilled:
        day = _date(r)
        district = _need(r, "district")
        use = r.get("use", "").lower()
        if use not in USES:
            raise _RowError("DQ004", "use", f"use {use!r} is not {', '.join(USES)}")
        vol = _volume(r, "volume_gal")
        method = r.get("method", "").lower()
        if method and method not in METHODS:
            raise _RowError("DQ004", "method", f"method {method!r} is not measured, "
                            "estimated or blank")
        return Unbilled(line, day, district, use, vol, method)

    return _rows(text, "unbilled.csv", "district", one)


def parse_flows(text: str) -> tuple[list[Flow], list[Finding]]:
    seen: set[tuple[str, object]] = set()

    def one(line: int, r: dict[str, str]) -> Flow:
        district = _need(r, "district")
        try:
            at = parse_stamp(r.get("timestamp", ""))
        except ValueParseError as e:
            raise _RowError("DQ001", "timestamp", f"timestamp: {e}") from e
        try:
            v = parse_flow(r.get("inflow_gpm", ""))
        except NegativeValue as e:
            raise _RowError("DQ003", "inflow_gpm", f"inflow_gpm: {e}") from e
        except ValueParseError as e:
            raise _RowError("DQ004", "inflow_gpm", f"inflow_gpm: {e}") from e
        if (district, at) in seen:
            raise _RowError("DQ005", "timestamp", f"{district} already has a flow at "
                            f"{at.isoformat(timespec='minutes')}")
        seen.add((district, at))
        return Flow(line, district, at, v)

    return _rows(text, "dma_flows.csv", "district", one)


def load_text(production_csv: str, masters_csv: str, customers_csv: str, reads_csv: str,
              unbilled_csv: str, flows_csv: str) -> Inputs:
    tests = parse_masters(masters_csv)
    customers = parse_customers(customers_csv)
    prod, i1 = parse_production(production_csv, {t.meter: t.source for t in tests})
    reads, i2 = parse_reads(reads_csv, customers)
    unb, i3 = parse_unbilled(unbilled_csv)
    flows, i4 = parse_flows(flows_csv)
    if not prod:
        raise InputError("production.csv has no usable rows")
    return Inputs(prod, tests, customers, reads, unb, flows, i1 + i2 + i3 + i4)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}") from e
    except UnicodeDecodeError as e:
        raise InputError(f"{path} is not UTF-8 text: {e}") from e


def load(folder: str | Path) -> Inputs:
    root = Path(folder)
    if not root.is_dir():
        raise InputError(f"cannot read {folder}: not a folder")
    return load_text(*(_read(root / name) for name in FILES))

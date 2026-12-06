"""Loading: reference data stops the run, row errors leave the analysis with one rule each."""

import pytest
from helpers import (
    CUSTOMERS,
    FLOWS,
    PRODUCTION,
    READS,
    TESTS,
    UNBILLED,
    cust,
    flow,
    load,
    mtest,
    prod,
    read,
    texts,
    unb,
)

from water_loss.loader import FILES, InputError, load_text
from water_loss.loader import load as load_folder


def issues(**kw):
    return [(i.file, i.rule, i.field) for i in load(**kw).issues]


def test_clean_world_has_no_issues():
    inp = load()
    assert inp.issues == []
    assert len(inp.production) == len(PRODUCTION) and len(inp.reads) == len(READS)
    assert len(inp.customers) == len(CUSTOMERS) and len(inp.flows) == len(FLOWS)
    assert len(inp.unbilled) == len(UNBILLED) and len(inp.tests) == len(TESTS)


def test_files_order():
    assert FILES == ("production.csv", "master_meters.csv", "customers.csv", "reads.csv",
                     "unbilled.csv", "dma_flows.csv")


# production.csv
@pytest.mark.parametrize("row,rule,field", [
    (prod("2025-07-32"), "DQ001", "date"),
    (prod("2025-07-03", "-500"), "DQ003", "volume_gal"),
    (prod("2025-07-03", "lots"), "DQ004", "volume_gal"),
    (prod("2025-07-03", meter="MM-9"), "DQ004", "meter"),
    (prod("2025-07-03", source="Well B"), "DQ004", "source"),
    (prod("2025-07-03", source=""), "DQ004", "source"),
    (prod("2025-07-03"), "DQ005", "date"),
])
def test_production_row_errors(row, rule, field):
    assert issues(production=PRODUCTION + [row]) == [("production.csv", rule, field)]


def test_production_duplicate_keeps_the_first_row():
    inp = load(production=PRODUCTION + [prod("2025-07-03", "99999")])
    kept = [p for p in inp.production if p.day.isoformat() == "2025-07-03"]
    assert len(kept) == 1 and kept[0].volume == 10000


def test_production_bad_row_then_good_row_is_not_a_duplicate():
    rows = [r for r in PRODUCTION if r["date"] != "2025-07-03"]
    rows += [prod("2025-07-03", "-1"), prod("2025-07-03", "500")]
    assert issues(production=rows) == [("production.csv", "DQ003", "volume_gal")]


# reads.csv
@pytest.mark.parametrize("row,rule,field", [
    (read("A-99", "2025-07-20", 5), "DQ002", "account"),
    (read("", "2025-07-20", 5), "DQ002", "account"),
    (read("A-1", "2025-07-32", 5), "DQ001", "read_date"),
    (read("A-1", "2025-07-20", "-5"), "DQ003", "read"),
    (read("A-1", "2025-07-20", "4O5"), "DQ004", "read"),
    (read("A-1", "2025-07-20", "12.5"), "DQ004", "read"),
    (read("A-1", "2025-07-20", ""), "DQ004", "read"),
    (read("A-1", "2025-07-20", 5, "maybe"), "DQ004", "estimated"),
    (read("A-1", "2025-07-20", 5, "N", "x"), "DQ004", "meter_change"),
])
def test_read_row_errors(row, rule, field):
    assert issues(reads=READS + [row]) == [("reads.csv", rule, field)]


@pytest.mark.parametrize("flag,val", [("Y", True), ("yes", True), ("y", True), ("N", False),
                                      ("", False), ("no", False)])
def test_read_flags(flag, val):
    inp = load(reads=[read("A-1", "2025-07-20", 5, flag, flag)])
    assert inp.reads[0].estimated is val and inp.reads[0].meter_change is val


def test_read_with_thousands_commas():
    assert load(reads=[read("A-1", "2025-07-20", "1,234,567")]).reads[0].read == 1234567


# unbilled.csv
@pytest.mark.parametrize("row,rule,field", [
    (unb("10/02/2025"), "DQ001", "date"),
    (unb(volume="-12000"), "DQ003", "volume_gal"),
    (unb(volume="a lot"), "DQ004", "volume_gal"),
    (unb(use="lawn"), "DQ004", "use"),
    (unb(method="guessed"), "DQ004", "method"),
    (unb(district=""), "DQ004", "district"),
])
def test_unbilled_row_errors(row, rule, field):
    assert issues(unbilled=UNBILLED + [row]) == [("unbilled.csv", rule, field)]


def test_unbilled_blank_method_is_not_a_data_error():
    assert issues(unbilled=[unb(method="")]) == []


# dma_flows.csv
@pytest.mark.parametrize("row,rule,field", [
    (flow("North zone", "2025-07-01 25:00", "5"), "DQ001", "timestamp"),
    (flow("North zone", "2025-07-03T01:00", "-3.2"), "DQ003", "inflow_gpm"),
    (flow("North zone", "2025-07-03T01:00", "n/a"), "DQ004", "inflow_gpm"),
    (flow("", "2025-07-03T01:00", "5"), "DQ004", "district"),
    (flow("North zone", "2025-07-01T02:00", "5"), "DQ005", "timestamp"),
])
def test_flow_row_errors(row, rule, field):
    assert issues(flows=FLOWS + [row]) == [("dma_flows.csv", rule, field)]


def test_flow_duplicate_keeps_the_first():
    inp = load(flows=FLOWS + [flow("North zone", "2025-07-01T02:00", "999")])
    hits = [f for f in inp.flows if f.at.hour == 2 and f.at.day == 1]
    assert len(hits) == 1 and hits[0].milli_gpm == 20000


def test_issue_lines_are_file_lines():
    inp = load(reads=READS + [read("A-99", "2025-07-20", 5)])
    assert inp.issues[0].line == len(READS) + 2 and inp.issues[0].subject == "A-99"


# reference data
@pytest.mark.parametrize("rows,msg", [
    ([cust("A-1"), cust("A-1")], "duplicate account"),
    ([cust("")], "account cannot be blank"),
    ([cust("A-1", cls="industrial")], "class must be one of"),
    ([cust("A-1", size="7/8")], "meter_size must be one of"),
    ([cust("A-1", year="")], "needs meter_install_year"),
    ([cust("A-1", year="20x0")], "must be a year"),
    ([cust("A-1", year="1850")], "must be a year"),
    ([cust("A-1", status="closed")], "status must be active or inactive"),
    ([cust("A-1", district="")], "district cannot be blank"),
    ([], "no accounts"),
])
def test_customer_reference_errors_stop_the_run(rows, msg):
    with pytest.raises(InputError, match=msg):
        load(customers=rows, reads=[])


def test_unmetered_account_needs_no_year():
    inp = load(customers=[cust("A-9", size="none", year="")], reads=[])
    assert inp.customers["A-9"].metered is False and inp.customers["A-9"].install_year is None


def test_status_defaults_to_active():
    text = "account,class,meter_size,meter_install_year,district\nA-1,residential,5/8,2020,X\n"
    t = list(texts())
    t[2] = text
    t[3] = "account,read_date,read,estimated\n"
    assert load_text(*t).customers["A-1"].active


@pytest.mark.parametrize("rows,msg", [
    ([mtest(), mtest(source="Well B", test_date="2026-04-01")], "is on Well A earlier"),
    ([mtest(meter="")], "cannot be blank"),
    ([mtest(test_date="2026-02-30")], "not a real date"),
    ([mtest(accuracy="abc")], "not a number"),
    ([mtest(accuracy="40")], "from 50 to 150"),
    ([], "no tests"),
])
def test_master_reference_errors_stop_the_run(rows, msg):
    with pytest.raises(InputError, match=msg):
        load(tests=rows)


@pytest.mark.parametrize("index,name", [(0, "production.csv"), (1, "master_meters.csv"),
                                        (2, "customers.csv"), (3, "reads.csv"),
                                        (4, "unbilled.csv"), (5, "dma_flows.csv")])
def test_missing_column_is_named(index, name):
    t = list(texts())
    t[index] = "nothing,here\n1,2\n"
    with pytest.raises(InputError, match=name):
        load_text(*t)


def test_headers_are_case_and_space_insensitive_and_bom_is_ignored():
    t = list(texts())
    t[0] = "﻿ Date ,SOURCE,Meter,Volume_Gal\n2025-07-01,Well A,MM-1,500\n"
    assert load_text(*t).production[0].volume == 500


def test_no_production_rows_stops_the_run():
    with pytest.raises(InputError, match="no usable rows"):
        load(production=[prod("bad")])


def test_load_folder_errors(tmp_path):
    with pytest.raises(InputError, match="not a folder"):
        load_folder(tmp_path / "nope")
    with pytest.raises(InputError, match="cannot read"):
        load_folder(tmp_path)


def test_load_folder_reads_files(tmp_path):
    for name, text in zip(FILES, texts(), strict=True):
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert len(load_folder(tmp_path).reads) == len(READS)


def test_non_utf8_file(tmp_path):
    for name, text in zip(FILES, texts(), strict=True):
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "reads.csv").write_bytes(b"account,read_date,read,estimated\n\xff\xfe\n")
    with pytest.raises(InputError, match="not UTF-8"):
        load_folder(tmp_path)

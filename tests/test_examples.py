"""The committed examples are exactly what the generator writes, byte for byte."""

import csv
import json
import re
from pathlib import Path

import pytest

from water_loss import demo
from water_loss.cli import main
from water_loss.loader import FILES

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())
JSON = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))


def test_expected_files_are_committed():
    assert COMMITTED == sorted([*FILES, "policy.toml", "out/findings.csv", "out/report.html",
                                "out/report.json", "out/report.txt"])


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    d = tmp_path_factory.mktemp("fresh") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_regenerated_bytes(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_no_carriage_returns_in_committed_files(name):
    assert b"\r" not in (EX / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_files_end_with_newline(name):
    assert (EX / name).read_bytes().endswith(b"\n")


def test_docs_report_is_byte_identical_to_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == \
        (EX / "out" / "report.html").read_bytes()


def test_report_json_matches_planted():
    for rule, n in demo.PLANTED.items():
        assert JSON["rules"][rule]["count"] >= n
        if rule not in ("WL002", "WL005"):
            assert JSON["rules"][rule]["count"] == n
    assert JSON["tool"] == "water-loss" and "synthetic" in JSON["note"].lower()
    assert JSON["framing"] == "modeled on the AWWA M36 / IWA water balance"
    assert JSON["units"]["volumes"] == "gallons"


def test_report_json_story_matches_the_generator():
    facts = demo.generate().facts
    assert JSON["story"]["leak"]["district"] == facts["leak"]
    assert JSON["story"]["aging"]["district"] == facts["aging"]


def _floats(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _floats(x)
    elif isinstance(v, list):
        for x in v:
            yield from _floats(x)
    elif isinstance(v, float):
        yield v


def test_json_numbers_have_no_float_noise():
    n = 0
    for v in _floats(JSON):
        n += 1
        assert round(v, 2) == v and len(repr(v).split(".")[-1]) <= 2, v
    assert n > 500


B = JSON["balance"]


@pytest.mark.parametrize("a,parts", [
    ("siv", ("siv_raw", "master_adjustment")),
    ("billed_metered", ("billed_exported", "billed_retail_metered")),
    ("billed_authorized", ("billed_metered", "billed_unmetered")),
    ("unbilled_authorized", ("unbilled_metered", "unbilled_unmetered")),
    ("authorized", ("billed_authorized", "unbilled_authorized")),
    ("siv", ("authorized", "water_losses")),
    ("apparent", ("unauthorized", "meter_under", "data_handling")),
    ("water_losses", ("apparent", "real")),
    ("nrw", ("unbilled_authorized", "water_losses")),
    ("nrw", ("siv", "-billed_authorized")),
])
def test_json_balance_adds_up_to_the_gallon(a, parts):
    total = sum(-B[p[1:]] if p.startswith("-") else B[p] for p in parts)
    assert isinstance(B[a], int) and B[a] == total


def test_json_costs_add_up_in_dollars():
    assert round(B["apparent_cost"] + B["real_cost"] + B["unbilled_cost"], 2) == B["nrw_cost"]


def test_json_sources_add_up_to_the_balance():
    assert sum(s["raw"] for s in JSON["sources"]) == B["siv_raw"]
    assert abs(sum(s["corrected"] for s in JSON["sources"]) - B["siv"]) <= len(JSON["sources"])


def test_json_bands_add_up():
    exporters = sum(d["metered"] for d in JSON["districts"]
                    if d["district"] == "Transmission main")
    assert sum(b["meters"] for b in JSON["meter_age_bands"]) == JSON["totals"][
        "metered_accounts"] - exporters
    assert abs(sum(b["under"] for b in JSON["meter_age_bands"]) - B["meter_under"]) <= 5


def test_json_uarl_inputs():
    u = JSON["uarl"]
    assert u["formula"].startswith("UARL (gallons/day) = (5.41 x Lm")
    assert u["service_connections"] == 3091 and u["avg_pressure_psi"] == 64.0


NEG_ZERO = re.compile(r"-\$?0(\.0+)?(?![\d.])")


@pytest.mark.parametrize("name", ["out/report.json", "out/report.txt", "out/report.html",
                                  "out/findings.csv"])
def test_no_negative_zero_anywhere(name):
    m = NEG_ZERO.search((EX / name).read_text(encoding="utf-8"))
    assert not m, m.group(0) if m else ""


def test_negative_zero_regex_works():
    assert NEG_ZERO.search("x -0.0 y") and NEG_ZERO.search("-$0.00,") and NEG_ZERO.search("-0%")
    assert not NEG_ZERO.search("-0.05 -$0.01 -10 2026-04-01 rgba(0,0,0,.4)")


def test_findings_csv_lists_every_finding():
    with (EX / "out" / "findings.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == sum(JSON["rules"][r]["count"] for r in demo.PLANTED)
    assert {r["rule"] for r in rows} == set(demo.PLANTED)
    assert list(rows[0]) == ["file", "line", "rule", "severity", "subject", "field", "gallons",
                             "text"]


def test_policy_example_is_the_built_in_policy():
    from water_loss.policy import POLICY_TOML

    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


def test_check_on_committed_files(capsys):
    assert main(["check", str(EX), "--policy", str(EX / "policy.toml")]) == 1
    assert capsys.readouterr().out == (EX / "out" / "findings.csv").read_text(encoding="utf-8")


def test_text_report_on_committed_files(capsys):
    assert main(["report", str(EX)]) == 0
    assert capsys.readouterr().out == (EX / "out" / "report.txt").read_text(encoding="utf-8")


def test_text_report_has_the_story_and_the_note():
    text = " ".join((EX / "out" / "report.txt").read_text(encoding="utf-8").split())
    assert "To investigate: a leak detection survey" in text
    assert "not an official AWWA audit or validation" in text
    assert "Synthetic Water District (fictional)" in text


def test_gitattributes_forces_lf():
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in attrs and "*.png binary" in attrs

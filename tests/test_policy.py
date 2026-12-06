"""The policy: defaults, exact numbers, bands and every validation message."""

import tomllib
from datetime import date
from fractions import Fraction

import pytest

from water_loss.policy import (
    POLICY_TOML,
    PolicyError,
    default_policy,
    load_policy,
    load_policy_text,
    parse_policy,
)

P = default_policy()


def test_defaults_from_the_example_text():
    assert P.start == date(2025, 7, 1) and P.end == date(2026, 6, 30) and P.days == 365
    assert P.retail_rate == 685 and P.production_cost == 142
    assert P.unauthorized_pct == Fraction(1, 4) and P.data_handling_pct == Fraction(1, 4)
    assert P.connections == 3091 and P.mains_miles == Fraction("62.4")
    assert P.night_start == 2 and P.night_end == 4
    assert P.irrigation_months == (5, 6, 7, 8, 9)
    assert P.districts[-1] == "Transmission main" and len(P.districts) == 6


def test_empty_policy_uses_the_same_defaults():
    q = parse_policy({"audit": {"districts": list(P.districts)}})
    for k in ("start", "end", "retail_rate", "production_cost", "bands", "connections",
              "rollover_gal", "estimated_run", "zero_cycles", "spike_multiple",
              "meter_max_age", "master_low", "master_high", "mnf_step_gpm"):
        assert getattr(q, k) == getattr(P, k), k


def test_numbers_are_exact_fractions():
    assert P.bands[0] == (0, Fraction("99.5")) and P.master_low == Fraction(98)
    assert isinstance(P.pressure_psi, Fraction)


@pytest.mark.parametrize("age,acc,label", [(0, "99.5", "0-4 years"), (4, "99.5", "0-4 years"),
                                           (5, "99", "5-9 years"), (14, "98", "10-14 years"),
                                           (15, "96", "15-19 years"),
                                           (19, "96", "15-19 years"),
                                           (20, "94.5", "20+ years"), (60, "94.5", "20+ years")])
def test_bands(age, acc, label):
    assert P.band(age)[1] == Fraction(acc) and P.band_label(age) == label


def test_example_text_is_valid_toml_with_the_framing():
    data = tomllib.loads(POLICY_TOML)
    assert "audit" in data and "LOCAL POLICY EXAMPLES" in POLICY_TOML
    assert "modeled on the" in POLICY_TOML and "not an official AWWA audit" in POLICY_TOML


def _with(section, key, value):
    data = tomllib.loads(POLICY_TOML)
    data.setdefault(section, {})[key] = value
    return data


@pytest.mark.parametrize("section,key,value,msg", [
    ("audit", "period_start", "2025-13-01", "audit period"),
    ("audit", "period_end", "2025-01-01", "before"),
    ("audit", "districts", [], "districts"),
    ("audit", "districts", ["x", 3], "districts"),
    ("costs", "retail_rate_per_kgal", 6.85, "must be text"),
    ("costs", "retail_rate_per_kgal", "abc", "not an amount"),
    ("costs", "variable_production_cost_per_kgal", "0", "more than zero"),
    ("apparent", "unauthorized_pct_of_siv", -1, "at least 0"),
    ("apparent", "data_handling_pct_of_billed", 101, "at most 100"),
    ("apparent", "data_handling_pct_of_billed", True, "must be a number"),
    ("uarl", "service_connections", 0, "whole number"),
    ("uarl", "service_connections", 12.5, "whole number"),
    ("uarl", "mains_miles", 0, "at least 0.1"),
    ("uarl", "avg_pressure_psi", "60", "must be a number"),
    ("night", "start_hour", 5, "after"),
    ("night", "end_hour", 25, "whole number"),
    ("night", "irrigation_months", [0], "month numbers"),
    ("night", "irrigation_months", "summer", "month numbers"),
    ("night_use_gph", "industrial", 1, "unknown classes"),
    ("rules", "estimated_run", 1, "at least 2"),
    ("rules", "zero_cycles", 1, "at least 2"),
    ("rules", "spike_multiple", 1.0, "at least 1.1"),
    ("rules", "master_accuracy_high", 97, "above"),
    ("rules", "rollover_gal", 10, "at least 1000"),
    ("story", "mnf_sustain_pct", 0, "at least 1"),
    ("story", "aging_ratio", 0.5, "at least 1"),
])
def test_bad_values(section, key, value, msg):
    with pytest.raises(PolicyError, match=msg):
        parse_policy(_with(section, key, value))


@pytest.mark.parametrize("bands,msg", [
    ([], "one or more"),
    ("x", "one or more"),
    ([{"min_years": 5, "accuracy_pct": 99}], "start at min_years = 0"),
    ([{"min_years": 0, "accuracy_pct": 99}, {"min_years": 0, "accuracy_pct": 98}],
     "same min_years"),
    ([{"min_years": 0}], "accuracy_pct"),
    ([{"accuracy_pct": 99}], "min_years"),
])
def test_bad_bands(bands, msg):
    data = tomllib.loads(POLICY_TOML)
    data["meter_age_band"] = bands
    with pytest.raises(PolicyError, match=msg):
        parse_policy(data)


def test_bands_are_sorted():
    data = tomllib.loads(POLICY_TOML)
    data["meter_age_band"] = [{"min_years": 10, "accuracy_pct": 97},
                              {"min_years": 0, "accuracy_pct": 99}]
    q = parse_policy(data)
    assert [b[0] for b in q.bands] == [0, 10] and q.band_label(3) == "0-9 years"


@pytest.mark.parametrize("name", ["audit", "costs", "rules", "story", "uarl"])
def test_sections_must_be_tables(name):
    data = tomllib.loads(POLICY_TOML)
    data[name] = 5
    with pytest.raises(PolicyError, match="must be a table"):
        parse_policy(data)


def test_invalid_toml():
    with pytest.raises(PolicyError, match="not valid TOML"):
        load_policy_text("[audit\n")


def test_load_policy_paths(tmp_path):
    assert load_policy(None) == P
    f = tmp_path / "p.toml"
    f.write_text(POLICY_TOML, encoding="utf-8")
    assert load_policy(f) == P
    with pytest.raises(PolicyError, match="cannot read"):
        load_policy(tmp_path / "missing.toml")


POLICY = default_policy()


def test_own_records_are_not_labelled_synthetic():
    """A utility's own records must not be stamped as invented, or as Synthetic Water District:
    the notice and the name come from the policy, not from the code."""
    from dataclasses import replace

    from helpers import run

    from water_loss.html_report import to_html
    from water_loss.reports import to_json, to_text

    an = run(replace(POLICY, synthetic=False, utility="Town water"))
    for text in (to_text(an), to_html(an), to_json(an)):
        assert "synthetic" not in text.lower() and "fictional" not in text.lower()
        assert "not an official AWWA audit or validation" in text
    assert "Town water" in to_html(an) and "Utility: Town water" in to_text(an)


def test_synthetic_flag_and_utility_parse():
    assert POLICY.synthetic is True and POLICY.utility == "Synthetic Water District (fictional)"
    bare = load_policy_text("[audit]\ndistricts = ['A']\n")
    assert bare.synthetic is False and bare.utility == ""
    with pytest.raises(PolicyError):
        load_policy_text("[audit]\ndistricts = ['A']\nsynthetic = 'yes'\n")

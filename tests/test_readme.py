"""README claims are backed by real output: demo numbers, links, counts and the rule table."""

import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from water_loss import demo
from water_loss.analysis import analyze
from water_loss.loader import FILES, REQUIRED, load_text
from water_loss.measures import UARL_FORMULA
from water_loss.policy import load_policy
from water_loss.reports import FRAMING
from water_loss.rules import RULES
from water_loss.values import money, num

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())
POLICY = load_policy(None)
D = demo.generate()
AN = analyze(load_text(*D.texts()), POLICY)
T, B = AN.totals, AN.balance


def rows(text):
    return text.count("\n") - 1


def test_first_line():
    assert README.splitlines()[0] == "# water-loss"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/water-loss/actions/"
                            "workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/"
                            "water-loss/actions)")


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "**This is a review tool, not an official AWWA audit or validation.**",
             "![Overview of the water-loss report, light theme](docs/overview-light.png)",
             "(docs/districts-dark.png)",
             "[Live example report](https://chasebuilds.github.io/water-loss/"
             "example-report.html)", "## What it answers"]
    at = [README.index(s) for s in order]
    assert at == sorted(at)


def test_who_its_for():
    who = README.split("**Who it's for:**")[1].split("\n\n")[0].lower()
    assert "water utility managers" in who and "operators" in who and "billing staff" in who


def test_related_repos_line():
    assert "[utility-audit](https://github.com/chasebuilds/utility-audit)" in README
    assert "[kycounties](https://github.com/chasebuilds/kycounties)" in README


def test_framing():
    assert "not a conclusion about anyone" in FLAT
    assert f"The balance is {FRAMING} and makes no compliance claim" in FLAT
    assert "a water balance modeled on the AWWA M36 / IWA water balance" in FLAT
    assert "something to investigate: a leak detection survey, recent main or service breaks, " \
        "and valves between zones" in FLAT


def test_fictional_utility_and_districts():
    assert f"describes {demo.COMPANY}" in FLAT
    assert "five district metered areas (North, East, South, West and Central zone)" in FLAT
    assert len(demo.DMAS) == 5 and [s for s, _ in demo.SOURCES][-1] == "Surface plant"
    assert f"{T['accounts']:,} accounts with invented codes" in FLAT


def test_period_claim():
    assert (f"audit period {T['start']} to {T['end']}, {T['days']} days") in FLAT


def test_file_rows_claim():
    raw = [rows(t) for t in D.texts()]
    assert (f"{raw[0]:,} production rows, {raw[1]} master meter tests, {raw[2]:,} accounts, "
            f"{raw[3]:,} reads, {raw[4]} unbilled rows and {raw[5]:,} district flow readings; "
            f"{T['data_issues']} rows have a data-quality error and leave the analysis") in FLAT
    assert (f"which keeps {T['production_rows']:,} production rows, {T['read_rows']:,} reads, "
            f"{T['unbilled_rows']} unbilled rows and {T['flow_rows']:,} flow readings") in FLAT


def test_every_planted_rule_fires_and_organic_extras_are_stated():
    found = Counter(i.rule for i in AN.inputs.issues) + Counter(f.rule for f in AN.findings)
    assert all(found[r] >= n for r, n in demo.PLANTED.items())
    extra = {r: found[r] - n for r, n in demo.PLANTED.items() if found[r] != n}
    assert set(extra) <= {"WL002", "WL005"}
    if "WL005" in extra:
        assert (f"on the main seed {extra['WL005']} more meters in the aging district are past "
                f"the {POLICY.meter_max_age}-year limit (`WL005` {found['WL005']}, "
                f"{demo.PLANTED['WL005']} of them planted)") in FLAT


def g(key):
    return f"{B[key]:,}"


def test_balance_claim():
    assert (f"Production as metered was {g('siv_raw')} gallons. Corrected for master meter "
            f"accuracy, system input volume is {g('siv')} gallons ({B['siv'] / 1e6:.3f} MG), a "
            "master meter "
            f"adjustment of {g('master_adjustment')} gallons") in FLAT
    assert (f"Billed metered consumption is {g('billed_metered')} gallons "
            f"({g('billed_exported')} of it wholesale water exported) and billed unmetered "
            f"consumption {g('billed_unmetered')} gallons, so billed authorized consumption is "
            f"{g('billed_authorized')} gallons") in FLAT
    assert (f"Unbilled metered use is {g('unbilled_metered')} gallons and unbilled unmetered "
            f"use {g('unbilled_unmetered')} gallons, so unbilled authorized consumption is "
            f"{g('unbilled_authorized')} gallons and authorized consumption {g('authorized')} "
            "gallons") in FLAT
    assert (f"Water losses are {g('water_losses')} gallons: apparent losses of {g('apparent')} "
            f"gallons (unauthorized consumption {g('unauthorized')}, customer metering "
            f"inaccuracies {g('meter_under')}, systematic data handling errors "
            f"{g('data_handling')}) and real losses of {g('real')} gallons") in FLAT


def test_siv_in_mg_matches():
    assert f"({B['siv'] / 1e6:.3f} MG)" in FLAT


def test_cost_claim():
    assert (f"Non-revenue water is {g('nrw')} gallons, {num(B['nrw_pct'])}% of system input "
            f"volume ({num(B['nrw_pct_supplied'])}% of water supplied, which leaves out the "
            f"water exported), and {money(B['nrw_cost'])}: apparent losses "
            f"{money(B['apparent_cost'])} "
            f"at the {money(POLICY.retail_rate)} retail rate per 1,000 gallons, real losses "
            f"{money(B['real_cost'])} and unbilled authorized use {money(B['unbilled_cost'])} "
            f"at the {money(POLICY.production_cost)} variable production cost") in FLAT


def test_ili_claim():
    assert (f"ILI {B['ili']:.2f}: current annual real losses of {B['carl_gpd']:,.0f} gallons a "
            f"day over unavoidable annual real losses of {B['uarl_gpd']:,.0f} gallons a day"
            ) in FLAT
    assert (f"Real losses are {B['real_per_connection_day']:.1f} gallons per connection per "
            f"day and {B['real_per_mile_day']:,.0f} gallons per mile of main per day") in FLAT


def test_story_claim():
    leak, aging = AN.story["leak"], AN.story["aging"]
    assert (f"Net minimum night flow in {leak['district']} stepped up from "
            f"{num(leak['before'])} gpm to {num(leak['after'])} gpm from the week of "
            f"{leak['week']} and stayed up") in FLAT
    assert (f"({num(leak['share_before'], 2)}% of system billed use before, "
            f"{num(leak['share_after'], 2)}% after)") in FLAT
    assert (f"{aging['aged']} of the {aging['metered']} customer meters in {aging['district']} "
            f"are 15 years or older") in FLAT
    assert (f"{num(aging['under_pct'], 2)}% of its billed metered consumption against "
            f"{num(aging['system_under_pct'], 2)}% across the system") in FLAT
    assert leak["district"] in AN.story["text"] and aging["district"] in AN.story["text"]


def test_master_meter_claim():
    out = next(x for x in AN.masters if x["outside"])
    due = next(x for x in AN.masters if x["overdue"])
    assert (f"Master meter {out['meter']} on {out['source']} last tested at "
            f"{out['last_accuracy']:.2f}%") in FLAT
    assert f"{due['meter']} on {due['source']} was last tested on {due['last_test']}" in FLAT


def test_findings_claim():
    assert (f"{T['review_findings']} review findings on {T['subjects_with_findings']} accounts, "
            "meters, sources and districts") in FLAT


def test_planted_sentence_matches_generator():
    p = demo.PLANTED
    assert all(p[f"DQ00{n}"] == 2 for n in range(1, 6))
    for n in range(1, 11):
        rule = f"WL{n:03d}"
        assert f"`{rule}` {p[rule]}" in FLAT, rule


def test_noise_claims():
    f = D.facts
    assert (f"register rollover on {demo.ROLLOVER_ACCOUNTS} old high-use meters and "
            f"{demo.METER_CHANGES} meter changes") in FLAT
    assert (f"a repaired leak in {f['bump']} that raised night flow for {f['bump_days']} days"
            ) in FLAT
    assert "one district logging every 15 minutes" in FLAT
    assert "Well 3 off on low-demand days and a maintenance week on Well 2" in FLAT


def _collected():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p)}
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False, env=env)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert m, r.stdout[-500:]
    return int(m.group(1))


def test_test_count_line_form_and_truth():
    m = re.search(r"- (\d+) tests \(the suite collects (\d+) when this was written\), ruff "
                  r"clean\.", README)
    assert m and m.group(1) == m.group(2)
    stated = int(m.group(1))
    assert stated >= 700 and _collected() == stated


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_matches_rules(rid):
    m = re.search(rf"\| {rid} \| (\w+) \| (.+?) \|", README)
    assert m and m.group(1) == RULES[rid].severity


def test_rule_ranges_stated():
    assert "`WL001` to `WL010`" in FLAT and "`DQ001` to `DQ005`" in FLAT


@pytest.mark.parametrize("cmd", ["demo", "check", "report", "policy", "rules"])
def test_quickstart_commands_exist(cmd):
    assert f"water-loss {cmd}" in README


@pytest.mark.parametrize("name", [*FILES, "policy.toml", "out/report.html",
                                  "out/findings.csv"])
def test_committed_example_paths_exist(name):
    assert (ROOT / "examples" / "demo" / name).exists()


@pytest.mark.parametrize("col", sorted({c for cols in REQUIRED.values() for c in cols}))
def test_readme_input_columns_match_the_loader(col):
    section = README.split("## Input")[1].split("## Definitions")[0]
    assert col in section


@pytest.mark.parametrize("name", FILES)
def test_readme_describes_every_file(name):
    section = README.split("## Input")[1].split("## Definitions")[0]
    assert f"`{name}`" in section


@pytest.mark.parametrize("term", [
    "system input volume", "billed metered", "billed unmetered", "unbilled authorized",
    "water losses", "apparent losses", "real losses", "non-revenue water", "cost", "UARL",
    "ILI", "minimum night flow", "net night flow", "step", "story"])
def test_definitions_table_has_term(term):
    assert f"| {term} |" in README


def test_uarl_formula_quoted():
    assert UARL_FORMULA in FLAT
    assert (f"Lm miles of main ({num(POLICY.mains_miles, 1)}), Nc service connections "
            f"({POLICY.connections:,})") in FLAT
    assert (f"({num(POLICY.service_length_ft, 0)} ft) / 5,280 and P average pressure "
            f"({num(POLICY.pressure_psi, 0)} psi)") in FLAT


@pytest.mark.parametrize("key,attr,val", [
    ("unmetered_gpd", "unmetered_gpd", "160"),
    ("unauthorized_pct_of_siv", "unauthorized_pct", "0.25%"),
    ("data_handling_pct_of_billed", "data_handling_pct", "0.25%"),
    ("mnf_step_gpm", "mnf_step_gpm", "12"), ("mnf_min_weeks", "mnf_min_weeks", "6"),
    ("mnf_sustain_pct", "mnf_sustain_pct", "80%"),
    ("billed_flat_pct", "billed_flat_pct", "10%"), ("aging_ratio", "aging_ratio", "1.5"),
    ("estimated_run", "estimated_run", "3"), ("zero_cycles", "zero_cycles", "3"),
    ("spike_multiple", "spike_multiple", "4"),
    ("meter_max_age_years", "meter_max_age", "25")])
def test_definitions_quote_policy_defaults(key, attr, val):
    assert f"`{key}` ({val})" in FLAT
    v = getattr(POLICY, attr)
    assert num(v, 2).rstrip("0").rstrip(".") == val.rstrip("%")


def test_policy_numbers_quoted_in_rules():
    assert POLICY.spike_min_increase_gpd == 300 and "300 gallons a day above it" in FLAT
    assert POLICY.master_interval_days == 365 and "more than 365 days before the period end" \
        in FLAT
    assert f"outside {num(POLICY.master_low, 0)}% to {num(POLICY.master_high, 0)}%" in FLAT
    assert list(POLICY.irrigation_months) == [5, 6, 7, 8, 9] and "months 5 to 9" in FLAT
    assert (POLICY.night_start, POLICY.night_end) == (2, 4) and "between 02:00 and 04:00" in FLAT


def test_units_claim():
    assert "gallons, thousand gallons (kgal) and MG are never mixed in one sum" in FLAT

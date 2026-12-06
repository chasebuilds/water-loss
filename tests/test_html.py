"""The HTML report: tabs by query string, themes, accessible tables and charts, no assets."""

import re
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import pytest
from helpers import run

from water_loss.demo import PLANTED
from water_loss.html_report import EXTRA_CSS, JS, TABS, hbar, lines, to_html

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "examples" / "demo" / "out" / "report.html").read_text(encoding="utf-8")
TAB_IDS = [k for k, _ in TABS]
VOID = ("meta", "line", "rect", "circle", "path", "br", "input")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.svgs, self.ths, self.sections = [], [], [], []
        self.ok = True

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "svg":
            self.svgs.append((list(self.stack), a))
        if tag == "th":
            self.ths.append(a)
        if tag == "section":
            self.sections.append(a)
        if tag not in VOID:
            self.stack.append((tag, a.get("class", "")))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        while self.stack:
            t, _ = self.stack.pop()
            if t == tag:
                return
        self.ok = False


@lru_cache(maxsize=1)
def parsed():
    p = Tags()
    p.feed(HTML)
    return p


def test_doctype_and_title():
    assert HTML.startswith("<!doctype html>") and "<title>water-loss report</title>" in HTML


def test_tabs():
    assert TAB_IDS == ["overview", "balance", "districts", "billing", "meters", "findings",
                       "data"]


@pytest.mark.parametrize("tab", TAB_IDS)
def test_every_tab_has_a_section_and_a_query_link(tab):
    assert f'<section id="{tab}"' in HTML and f'href="?tab={tab}"' in HTML


@pytest.mark.parametrize("tab", TAB_IDS)
def test_every_tab_is_known_to_the_script(tab):
    assert f"'{tab}'" in JS


def test_only_overview_is_shown_by_default():
    secs = {s["id"]: s for s in parsed().sections}
    assert "hidden" not in secs["overview"] and all("hidden" in secs[t] for t in TAB_IDS[1:])


def test_tabs_use_query_string_not_hash():
    assert "location.hash" not in HTML and "URLSearchParams" in HTML and "p.get('tab')" in HTML


def test_theme_query_and_toggle():
    assert "p.get('theme')" in HTML and 'id="theme"' in HTML
    assert ":root[data-theme=dark]" in HTML and "prefers-color-scheme:dark" in HTML


def test_every_th_has_scope_col():
    assert len(parsed().ths) > 50 and all(t.get("scope") == "col" for t in parsed().ths)


def test_every_svg_sits_in_its_own_horizontal_scroller():
    svgs = parsed().svgs
    assert len(svgs) >= 10
    for stack, attrs in svgs:
        assert stack[-1] == ("div", "chart"), stack[-1]
        assert attrs.get("role") == "img" and attrs.get("aria-label")
    assert ".chart{overflow-x:auto}.chart svg{display:block;min-width:640px" in HTML


def test_one_svg_per_scroller():
    assert HTML.count('<div class="chart">') == HTML.count("<svg")


def test_html_is_well_nested():
    assert parsed().ok


def test_no_external_assets():
    assert not re.search(r"""(src|href)=["']https?://""", HTML)
    assert "@import" not in HTML and "<link" not in HTML and "<script src" not in HTML


def test_body_has_background():
    assert "html{background:var(--bg)" in HTML


def test_numbers_print_beside_bars():
    n = 0
    for m in re.finditer(r'<rect class="bar[^"]*"[^>]*><title>([^<]*)</title></rect><text[^>]*>'
                         r"([^<]+)</text>", HTML):
        n += 1
        assert m.group(2).strip() and m.group(2) in m.group(1)
    assert n == HTML.count('<rect class="bar') > 20


def test_lines_use_shapes_and_styles_not_only_colour():
    assert "<circle" in HTML and 'class="ln l1 dash"' in HTML and '<rect class="mk1"' in HTML
    assert 'class="ln l2 dot"' in HTML and '<path class="mk2"' in HTML
    assert "stroke-dasharray" in EXTRA_CSS


def test_night_panels_say_which_shape_is_which():
    assert "Circles: minimum night flow; squares, dashed: legitimate night use; triangles, " \
        "dotted: net night flow." in HTML


def test_step_bars_say_whether_it_stayed_up_in_words():
    assert "stepped and stayed up</text>" in HTML and "no step</text>" in HTML


def test_master_meter_bars_say_status_in_words():
    assert ", outside band</text>" in HTML and ", overdue</text>" in HTML


def test_story_callout():
    assert '<p class="callout"><b>Story found.</b> Net minimum night flow in' in HTML
    assert "To investigate: a leak detection survey" in HTML


def test_leak_district_panel_shows_first():
    m = re.search(r'<div class="vtabs" id="nfilter"><button class="on" data-k="([^"]+)"', HTML)
    assert m and f"Net minimum night flow in {m.group(1)} stepped up" in HTML


def test_balance_table_and_formula():
    for label in ("System input volume", "Billed authorized consumption",
                  "Unbilled authorized consumption", "Apparent losses", "Real losses",
                  "Non-revenue water"):
        assert label in HTML, label
    assert '<p class="formula">UARL (gallons/day) = (5.41 x Lm' in HTML


def test_units_note():
    text = " ".join(HTML.split())
    assert "never mixed in one sum" in text and "MG (million gallons)" in text
    assert "kgal (thousand gallons)" in text and "gallons per minute (gpm)" in text


def test_footer_note():
    text = " ".join(HTML.split())
    assert "Synthetic Water District (fictional)" in text
    assert "not an official AWWA audit or validation" in text
    assert "modeled on the AWWA M36 / IWA water balance" in text


def test_findings_filter_and_rows():
    assert 'id="rfilter"' in HTML and 'id="findtable"' in HTML
    review = sum(int(n) for n in re.findall(
        r'<td class="">WL\d{3}</td><td class="">[^<]*</td><td class="n">(\d+)</td>', HTML))
    assert review >= sum(n for r, n in PLANTED.items() if r.startswith("WL"))
    assert len(re.findall(r'<tr data-rule="WL\d{3}"', HTML)) == review


def test_data_quality_rows_are_listed_with_file_and_line():
    dq = sum(n for r, n in PLANTED.items() if r.startswith("DQ"))
    rows = re.findall(r'<td class="">\w+\.csv</td><td class="">\d+</td><td class="">DQ\d{3}</td>',
                      HTML)
    assert len(rows) == dq


def test_night_and_billing_filters():
    assert 'id="nfilter"' in HTML and 'id="bfilter"' in HTML
    assert HTML.count('<div class="npanel"') == 5 and HTML.count('<div class="bpanel"') == 6
    assert "group('#nfilter','.npanel');group('#bfilter','.bpanel');" in HTML


def test_no_em_dash_in_report():
    assert chr(0x2014) not in HTML


def test_hbar_empty_and_values():
    assert "Nothing to show" in hbar([], "x")
    assert "Nothing to show" in hbar([("a", 0, 0, "0")], "x")
    out = hbar([("a", 2, 0, "two"), ("b", 1, 1, "one")], "x")
    assert ">two</text>" in out and ">one</text>" in out and 'aria-label="x"' in out


def test_lines_chart():
    assert "Nothing to show" in lines([], [], "x")
    out = lines(["06-07", "06-14"], [("One", [30.0, 31.0]), ("Two", [20.0, 25.0])], "l")
    assert "One 31.0%" in out and "Two 25.0%" in out and "<rect" in out


def test_lines_unit_and_places():
    out = lines(["a", "b"], [("flow", [9.5, 10.0])], "night", unit=" gpm")
    assert "flow 10.0 gpm</text>" in out
    out = lines(["a", "b"], [("MG", [1.234, 1.5])], "mg", unit=" MG", places=2)
    assert "MG 1.50 MG</text>" in out


def test_lines_last_axis_label_does_not_crowd_the_one_before():
    labels = [f"w{k:02d}" for k in range(52)]
    out = lines(labels, [("a", [1.0] * 52)], "crowd")
    assert ">w48</text>" not in out and ">w51</text>" in out and ">w40</text>" in out


def test_lines_four_series_get_four_shapes():
    out = lines(["a", "b"], [(str(k), [k, k + 1.0]) for k in range(4)], "four")
    assert "<circle" in out and '<rect class="mk1"' in out and '<path class="mk2"' in out
    assert '<path class="mk3"' in out


def test_escaping():
    out = hbar([("<b>", 1, 0, "&")], "a<b")
    assert "<b>" not in out and "&lt;b&gt;" in out and "&amp;" in out


def test_small_report_renders():
    h = to_html(run())
    assert h.endswith("</html>\n") and "No story found" in h
    for tab in TAB_IDS:
        assert f'<section id="{tab}"' in h


def test_small_report_with_story():
    from test_story import LOOSE, STEP

    h = to_html(run(LOOSE, flows=STEP))
    assert "<b>Story found.</b> Net minimum night flow in North zone stepped up" in h


def test_small_report_without_flows():
    h = to_html(run(flows=[]))
    assert "Too few weeks" not in h and "Nothing to show" in h

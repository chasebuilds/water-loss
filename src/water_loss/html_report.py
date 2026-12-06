"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets.

Tabs are chosen with a ?tab= query (and ?theme=light or dark), never a #hash, so a link or a
headless screenshot can open any tab directly. Every chart prints its values or marks its
series with shapes and line styles as well as colour, and sits in its own horizontal scroller.
"""

from __future__ import annotations

from fractions import Fraction
from html import escape
from typing import Any

from water_loss import __version__
from water_loss._style import CSS as BASE_CSS
from water_loss.analysis import Analysis, rule_counts
from water_loss.measures import UARL_FORMULA
from water_loss.reports import BALANCE_LINES, COSTS, FRAMING, all_findings, ili_text, note
from water_loss.rules import DATA_RULES, REVIEW_RULES, RULES
from water_loss.values import fixed, kgal, mg, money, num, pct

TABS = (("overview", "Overview"), ("balance", "Water balance"), ("districts", "Districts"),
        ("billing", "Billing"), ("meters", "Meters"), ("findings", "Findings"),
        ("data", "Data quality"))

EXTRA_CSS = """
.ln.dash{stroke-dasharray:6 4}.ln.dot{stroke-dasharray:2 3}
.mk0{fill:var(--accent)}.mk1{fill:var(--blue)}.mk2{fill:var(--ok)}.mk3{fill:var(--warn)}
.vtabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}
.vtabs button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.vtabs button.on{background:var(--pill-on);color:var(--pill-on-ink)}
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 14px;font-size:14px}
.chart{overflow-x:auto}.chart svg{display:block;min-width:640px;max-width:860px}
.tile .n{font-size:12px;color:var(--muted);margin-top:4px}
td.l1{padding-left:26px}td.l2{padding-left:44px;color:var(--muted)}
tr.sum td{font-weight:650}
.formula{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:13px;
padding:8px 12px;border-radius:12px;background:var(--pill);border:1px solid var(--edge);
display:inline-block;margin:0 0 10px}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[data-tab="'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
document.querySelectorAll('nav a[data-tab]').forEach(function(a){
a.addEventListener('click',function(ev){ev.preventDefault();var id=a.getAttribute('data-tab');
var q=new URLSearchParams(location.search);q.set('tab',id);
history.replaceState(null,'','?'+q.toString());show(id);window.scrollTo(0,0);});});
show(p.get('tab')||'overview');window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function group(sel,panel){document.querySelectorAll(sel+' button').forEach(function(b){
b.addEventListener('click',function(){var k=b.getAttribute('data-k');
document.querySelectorAll(sel+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(panel).forEach(function(pn){pn.hidden=pn.getAttribute('data-k')!==k;});});});}
group('#nfilter','.npanel');group('#bfilter','.bpanel');
document.querySelectorAll('#rfilter button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll('#rfilter button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll('#findtable tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute('data-rule')===r);});});});
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")

SHAPES = ("circle", "square", "triangle", "diamond")
STYLES = ("", "dash", "dot", "")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tile(k: str, v: str, hi: bool = False, note: str = "") -> str:
    n = f'<div class="n">{_e(note)}</div>' if note else ""
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div>{n}</div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           ids: list[str] | None = None, table_id: str = "") -> str:
    head = "".join(f'<th scope="col" class="{"" if i < left else "n"}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{"" if i < left else "n"}">{_e(c)}</td>'
                        for i, c in enumerate(r))
        attr = f' data-rule="{_e(ids[k])}"' if ids else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<div class="chart"><svg viewBox="0 0 {w} {h}" width="100%" role="img" '
            f'aria-label="{_e(aria)}" xmlns="http://www.w3.org/2000/svg">{body}</svg></div>')


def hbar(items: list[tuple[str, float, int, str]], aria: str, left: int = 120,
         right: int = 160) -> str:
    """Horizontal bars from zero. Each item is (label, value, colour index, value text); the
    value text is printed beside every bar, so colour is never the only signal."""
    if not items or max(v for _, v, _, _ in items) <= 0:
        return '<p class="note">Nothing to show.</p>'
    w, row = 640, 24
    top = max(v for _, v, _, _ in items)
    p = []
    for i, (label, v, c, text) in enumerate(items):
        y = 4 + row * i
        bw = (w - left - right) * max(v, 0) / top
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(text)}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(text)}</text>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def _marker(shape: str, cls: str, x: float, y: float, tip: str) -> str:
    t = f"<title>{_e(tip)}</title>"
    if shape == "square":
        return (f'<rect class="{cls}" x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" '
                f'height="8">{t}</rect>')
    if shape == "triangle":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y + 4:.1f}'
                f'L{x - 5:.1f},{y + 4:.1f}Z">{t}</path>')
    if shape == "diamond":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y:.1f}'
                f'L{x:.1f},{y + 5:.1f}L{x - 5:.1f},{y:.1f}Z">{t}</path>')
    return f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="3.8">{t}</circle>'


def lines(labels: list[str], series: list[tuple[str, list[float]]], aria: str,
          unit: str = "%", places: int = 1) -> str:
    """Line chart. Each series has its own colour, line style and marker shape, and its name
    and last value are printed at the right end of the line."""
    if not labels or not series or not any(vs for _, vs in series):
        return '<p class="note">Nothing to show.</p>'
    w, h, left, right, top_pad, bottom = 720, 260, 56, 200, 14, 28
    vals = [v for _, vs in series for v in vs]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.12, 1.0)
    ymin, ymax = lo - pad, hi + pad
    plot = h - top_pad - bottom
    step = (w - left - right) / max(len(labels) - 1, 1)

    def y(v: float) -> float:
        return top_pad + plot * (1 - (v - ymin) / (ymax - ymin))

    p = []
    span = ymax - ymin
    tick_step = next(s for s in (0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 5000, 10**4,
                                 10**5, 10**6) if span / s <= 6)
    tick = (int(ymin / tick_step) + 1) * tick_step
    while tick < ymax:
        p.append(f'<line class="axis" x1="{left}" x2="{w - right}" y1="{y(tick):.1f}" '
                 f'y2="{y(tick):.1f}"/><text class="muted" x="{left - 6}" '
                 f'y="{y(tick) + 4:.1f}" text-anchor="end">{tick:g}{_e(unit)}</text>')
        tick += tick_step
    every = max(1, len(labels) // 6)
    for i, m in enumerate(labels):
        last = len(labels) - 1
        if (i % every == 0 and (last - i) * 2 >= every) or i == last:
            p.append(f'<text class="muted" x="{left + i * step:.1f}" y="{h - 8}" '
                     f'text-anchor="middle">{_e(m)}</text>')
    ends: list[float] = []
    for k, (name, vs) in enumerate(series):
        c = k % 4
        path = " ".join(f'{"M" if i == 0 else "L"}{left + i * step:.1f},{y(v):.1f}'
                        for i, v in enumerate(vs))
        p.append(f'<path class="ln l{c} {STYLES[c]}" d="{path}"/>')
        for i, v in enumerate(vs):
            p.append(_marker(SHAPES[c], f"mk{c}", left + i * step, y(v),
                             f"{name}, {labels[i]}: {num(v, places)}{unit}"))
        ly = y(vs[-1]) + 4
        while any(abs(ly - e) < 14 for e in ends):
            ly += 14
        ends.append(ly)
        p.append(_marker(SHAPES[c], f"mk{c}", w - right + 12, ly - 4, name)
                 + f'<text x="{w - right + 22}" y="{ly:.1f}">{_e(name)} {num(vs[-1], places)}'
                 f"{_e(unit)}</text>")
    return _svg(w, h, aria, "".join(p))


def _mgf(g: int) -> float:
    return fixed(Fraction(g, 1_000_000), 3)


def _balance_table(an: Analysis) -> str:
    b = an.balance
    head = "".join(f'<th scope="col" class="{c}">{h}</th>' for h, c in (
        ("Component", ""), ("Gallons", "n"), ("MG", "n"), ("Share of SIV", "n"),
        ("Cost", "n")))
    rows = []
    for k, label, ind in BALANCE_LINES:
        cls = f' class="l{ind}"' if ind else ""
        tr = "" if ind else ' class="sum"'
        cost = money(b[COSTS[k]]) if k in COSTS else "-"
        rows.append(f"<tr{tr}><td{cls}>{_e(label)}</td><td class=\"n\">{b[k]:,}</td>"
                    f"<td class=\"n\">{_e(mg(b[k]))}</td><td class=\"n\">"
                    f"{num(pct(b[k], b['siv']))}%</td><td class=\"n\">{_e(cost)}</td></tr>")
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _night_panels(an: Analysis) -> tuple[str, str]:
    order = [n["district"] for n in an.nights]
    leak = an.story["leak"]["district"] if an.story and an.story["leak"] else ""
    if leak in order:
        order.remove(leak)
        order.insert(0, leak)
    buttons = "".join(f'<button class="{"on" if i == 0 else ""}" data-k="{_e(n)}">{_e(n)}'
                      "</button>" for i, n in enumerate(order))
    panels = []
    for i, name in enumerate(order):
        n = next(x for x in an.nights if x["district"] == name)
        ws = n["weeks"]
        chart = lines([w["week"][5:] for w in ws],
                      [("Minimum night flow", [w["mnf"] for w in ws]),
                       ("Legitimate night use", [w["legit"] for w in ws]),
                       ("Net night flow", [w["net"] for w in ws])],
                      f"Weekly minimum night flow, legitimate night use and net night flow in "
                      f"{name}, gpm", " gpm")
        s = n["step"]
        summary = (f"Largest rise: {num(s['rise'])} gpm from the week of {s['week']} "
                   f"({num(s['before'])} gpm before, {num(s['after'])} gpm after; "
                   f"{s['above']} of {s['weeks_after']} later weeks above the midpoint). "
                   f"{'A step that stayed up.' if s['step'] else 'Not a sustained step.'}"
                   if s else "Too few weeks to look for a step.")
        table = _table(["Week of", "Nights", "MNF gpm", "Legitimate gpm", "Net gpm"],
                       [[w["week"], w["nights"], num(w["mnf"]), num(w["legit"]), num(w["net"])]
                        for w in ws], 1)
        panels.append(f'<div class="npanel" data-k="{_e(name)}"{"" if i == 0 else " hidden"}>'
                      f'<p class="note">{_e(name)}: readings every {n["interval"]} minutes. '
                      "Circles: minimum night flow; squares, dashed: legitimate night use; "
                      f"triangles, dotted: net night flow. {_e(summary)}</p>{chart}{table}"
                      "</div>")
    return buttons, "".join(panels)


def _billing_panels(an: Analysis) -> tuple[str, str]:
    names = [d["district"] for d in an.districts]
    buttons = "".join(f'<button class="{"on" if i == 0 else ""}" data-k="{_e(n)}">{_e(n)}'
                      "</button>" for i, n in enumerate(names))
    panels = []
    for i, name in enumerate(names):
        rows = []
        for m in an.monthly:
            a, e = an.bill.month.get((name, m["month"]), [Fraction(0), Fraction(0)])
            rows.append([m["month"], kgal(a), kgal(e), f"{num(pct(e, a + e))}%"])
        panels.append(f'<div class="bpanel" data-k="{_e(name)}"{"" if i == 0 else " hidden"}>'
                      + _table(["Month", "Actual reads kgal", "Estimated reads kgal",
                                "Estimated share"], rows, 1) + "</div>")
    return buttons, "".join(panels)


def to_html(an: Analysis) -> str:
    t, b, pol = an.totals, an.balance, an.policy
    counts = rule_counts(an)
    tiles = "".join([
        _tile("System input volume", mg(b["siv"]), note="production corrected for master "
              "meter accuracy"),
        _tile("Billed authorized", mg(b["billed_authorized"]),
              note=f"metered {mg(b['billed_metered'])}, unmetered {mg(b['billed_unmetered'])}"),
        _tile("Non-revenue water", mg(b["nrw"]), True,
              note=f"{num(b['nrw_pct'])}% of system input volume, "
              f"{num(b['nrw_pct_supplied'])}% of water supplied"),
        _tile("Non-revenue water cost", money(b["nrw_cost"]), True,
              note="apparent at retail, real and unbilled at production cost"),
        _tile("Real losses", mg(b["real"]), True,
              note=f"{b['real_per_connection_day']:.1f} gal per connection per day"),
        _tile("Apparent losses", mg(b["apparent"]), note=f"{money(b['apparent_cost'])} at "
              "the retail rate"),
        _tile("ILI", f"{b['ili']:.2f}", True, note="CARL / UARL"),
        _tile("Review findings", str(t["review_findings"]),
              note=f"on {t['subjects_with_findings']} accounts, meters, sources or districts"),
        _tile("Data-quality errors", str(t["data_issues"]), note="rows left out")])
    units = ('<p class="note">Every volume is summed in exact gallons and rounded to whole '
             "gallons once per balance line, then shown in MG (million gallons) or kgal "
             "(thousand gallons); gallons, thousand gallons and MG are never mixed in one sum. "
             "Flows are gallons per minute (gpm). Money is whole cents. Accounts, cycles, "
             "readings and findings are different counts that overlap and are never added "
             f"together. The balance is {_e(FRAMING)}, not an official AWWA audit or "
             "validation.</p>")
    story = (f'<p class="callout"><b>Story found.</b> {_e(an.story["text"])}</p>'
             if an.story else '<p class="note">No story found by the story finder.</p>')
    month_chart = lines([m["month"][2:] for m in an.monthly],
                        [("Production", [_mgf(m["production"]) for m in an.monthly]),
                         ("Billed", [_mgf(m["billed_actual"] + m["billed_estimated"])
                                     for m in an.monthly])],
                        "Monthly system input volume and billed metered consumption, MG",
                        " MG", 2)
    rule_bars = hbar([(f"{r} {RULES[r].title[:34]}", counts[r], 0, str(counts[r]))
                      for r in REVIEW_RULES], "Review findings by rule", 300, 60)
    # balance
    comp = [("Billed authorized", b["billed_authorized"], 1),
            ("Unbilled authorized", b["unbilled_authorized"], 2),
            ("Apparent losses", b["apparent"], 3), ("Real losses", b["real"], 4)]
    comp_bars = hbar([(k, _mgf(v), c, f"{mg(v)} ({num(pct(v, b['siv']))}%)")
                      for k, v, c in comp], "Where the system input volume went, MG", 140, 170)
    cost_rows = [["Apparent losses", mg(b["apparent"]), money(pol.retail_rate) + " retail",
                  money(b["apparent_cost"])],
                 ["Real losses", mg(b["real"]), money(pol.production_cost) + " production",
                  money(b["real_cost"])],
                 ["Unbilled authorized", mg(b["unbilled_authorized"]),
                  money(pol.production_cost) + " production", money(b["unbilled_cost"])],
                 ["Non-revenue water", mg(b["nrw"]), "-", money(b["nrw_cost"])]]
    uarl_rows = [["Lm, miles of main", num(pol.mains_miles, 1)],
                 ["Nc, service connections", f"{pol.connections:,}"],
                 ["Lp, miles of private service line", num(b["lp_miles"], 2)
                  + f" ({num(pol.service_length_ft, 0)} ft x Nc / 5,280)"],
                 ["P, average pressure", f"{num(pol.pressure_psi, 0)} psi"],
                 ["UARL", f"{b['uarl_gpd']:,.0f} gal/day"],
                 ["CARL", f"{b['carl_gpd']:,.0f} gal/day"],
                 ["ILI = CARL / UARL", f"{b['ili']:.2f}"],
                 ["Real losses per connection", f"{b['real_per_connection_day']:.1f} gal/day"],
                 ["Real losses per mile of main", f"{b['real_per_mile_day']:,.0f} gal/day"],
                 ["Connection density", f"{num(b['density'])} per mile"]]
    # districts
    inflow = {n["district"]: n["inflow"] for n in an.nights}
    dist_rows = [[d["district"], d["accounts"], d["metered"], kgal(d["billed"]),
                  kgal(d["estimated"]), f"{num(d['estimated_pct'])}%", kgal(d["under"]),
                  f"{num(d['under_pct'], 2)}%", d["aged"], "-" if d["median_age"] is None
                  else d["median_age"],
                  mg(inflow[d["district"]]) if d["district"] in inflow else "-",
                  mg(inflow[d["district"]] - d["billed"]) if d["district"] in inflow else "-"]
                 for d in an.districts]
    rise_bars = hbar([(n["district"], max(n["step"]["rise"], 0), 4 if n["step"]["step"] else 1,
                       f"{num(n['step']['rise'])} gpm, "
                       f"{'stepped and stayed up' if n['step']['step'] else 'no step'}")
                      for n in an.nights if n["step"]],
                     "Largest rise in weekly net night flow by district, gpm", 110, 210)
    nbuttons, npanels = _night_panels(an)
    # billing
    month_rows = [[m["month"], mg(m["production"]), mg(m["billed_actual"]),
                   mg(m["billed_estimated"]), f"{num(pct(m['billed_estimated'], billed))}%"]
                  for m in an.monthly
                  for billed in [m["billed_actual"] + m["billed_estimated"]]]
    est_chart = lines([m["month"][2:] for m in an.monthly],
                      [("Actual reads", [_mgf(m["billed_actual"]) for m in an.monthly]),
                       ("Estimated reads", [_mgf(m["billed_estimated"]) for m in an.monthly])],
                      "Billed metered consumption by month, actual and estimated reads, MG",
                      " MG", 2)
    bbuttons, bpanels = _billing_panels(an)
    # meters
    master_rows = [[m["meter"], m["source"], "; ".join(f"{x['date']} {x['accuracy']:.2f}%"
                                                       for x in m["tests"]),
                    m["last_test"], f"{m['last_accuracy']:.2f}%", m["days_since"], m["status"]]
                   for m in an.masters]
    master_bars = hbar([(m["meter"], m["last_accuracy"], 4 if m["outside"] else 1,
                         f"{m['last_accuracy']:.2f}% on {m['last_test']}"
                         + (", outside band" if m["outside"] else "")
                         + (", overdue" if m["overdue"] else ""))
                        for m in an.masters],
                       "Latest master meter test accuracy, percent", 80, 260)
    source_rows = [[s["source"], s["meter"], s["days"], f"{s['raw']:,}", f"{s['corrected']:,}",
                    f"{s['adjustment']:,}"] for s in an.sources]
    band_rows = [[r["band"], f"{r['accuracy']:.1f}%", r["meters"], kgal(r["billed"]),
                  kgal(r["under"])] for r in an.bands]
    band_bars = hbar([(r["band"], float(fixed(Fraction(r["under"], 1000), 1)), 3,
                       f"{kgal(r['under'])} kgal from {r['meters']} meters") for r in an.bands],
                     "Estimated under-registration by meter age band, thousand gallons", 90, 230)
    # findings and data
    filt = '<button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in REVIEW_RULES if counts[r])
    f_rows = [[f.rule, f.file, f.line or "-", f.subject, f.field, f.text,
               f"{f.gallons:,}" if f.gallons else "-"] for f in an.findings]
    rule_rows = [[r, RULES[r].title, counts[r]] for r in REVIEW_RULES]
    dq_rows = [[r, RULES[r].title, counts[r]] for r in DATA_RULES]
    dq_list = [[i.file, i.line, i.rule, i.subject or "-", i.field, i.text] for i in an.issues]
    customers = an.inputs.customers.values()
    gaps = [["Accounts in no known district", counts["WL009"],
             "in the system balance, in no district table (see WL009)"],
            ["Unmetered accounts (meter_size none)", b["unmetered_accounts"],
             f"billed at {num(pol.unmetered_gpd, 0)} gal a day each, no reads"],
            ["Inactive accounts", sum(not c.active for c in customers),
             "no legitimate night use, no zero-consumption check"],
            ["Production gap days", counts["WL007"], "not filled: system input volume is "
             "what the rows say"],
            ["Districts with flow data", len(an.nights), ", ".join(
                f"{n['district']} every {n['interval']} min" for n in an.nights)]]
    nav = "".join(f'<a href="?tab={k}" data-tab="{k}">{v}</a>' for k, v in TABS)
    who = f"{_e(pol.utility)}, " if pol.utility else ""
    head = ('<header><div><h1>water-loss report</h1><div class="sub">'
            f'{who}{_e(pol.name)}, {_e(t["start"])} to {_e(t["end"])}, water-loss '
            f'{__version__}</div></div><nav>{nav}<button id="theme" type="button">Theme'
            "</button></nav></header>")
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2>{units}
<div class="tiles">{tiles}</div></div>
<div class="panel"><h2>Story</h2>{story}</div>
<div class="panel"><h2>Production and billing by month</h2><p class="note">System input volume
(production corrected for master meter accuracy) and billed metered consumption spread by day
into calendar months, MG. The value is printed at the end of each line and on every
marker.</p>{month_chart}</div>
<div class="panel"><h2>Findings to review</h2><p class="note">Each finding is a pattern in the
records worth a second look, not a conclusion about anyone.</p>{rule_bars}</div>
</section>
<section id="balance" hidden><div class="panel"><h2>Water balance</h2><p class="note">{_e(t[
    "start"])} to {_e(t["end"])}, {t["days"]} days, {_e(FRAMING)}. Indented lines add up to
the line below them; water losses are system input volume less authorized consumption, real
losses are water losses less apparent losses, and non-revenue water is system input volume
less billed authorized consumption. Wholesale water sold to a neighboring system counts as
billed metered (water exported); water supplied is system input volume less water
exported, and the export meter is not counted in customer metering inaccuracies (its error
would correct the exported volume, not be a retail loss). Unauthorized consumption is
{num(pol.unauthorized_pct, 2)}% of system input volume and systematic data handling error
{num(pol.data_handling_pct, 2)}% of billed metered consumption, both default assumptions;
customer metering inaccuracies come from the meter age bands on the Meters tab. MG figures are
rounded from whole gallons.</p>
{_balance_table(an)}</div>
<div class="panel"><h2>Where the water went</h2>{comp_bars}</div>
<div class="panel"><h2>Non-revenue water cost</h2><p class="note">Apparent losses are valued at
the retail rate (water that reached a customer and was not billed); real losses and unbilled
authorized use at the variable production cost, per 1,000 gallons. Each cost is rounded on the
cent once.</p>{_table(["Component", "Volume", "Rate per 1,000 gal", "Cost"], cost_rows, 3)}
</div>
<div class="panel"><h2>Infrastructure leakage index</h2><p class="formula">{_e(UARL_FORMULA)}
</p><p class="note">Lm is miles of main, Nc the number of service connections, Lp the miles of
private service line from the curb stop to the meter, and P the average pressure in psi; the
result is gallons a day. CARL is the current annual real losses, here as gallons a day over
the period. {_e(ili_text(b))}.</p>{_table(["Input or result", "Value"], uarl_rows, 1)}</div>
</section>
<section id="districts" hidden><div class="panel"><h2>Minimum night flow</h2><p
class="note">Net night flow is the lowest hourly average inflow between
{pol.night_start:02d}:00 and {pol.night_end:02d}:00, less legitimate night use from the
policy's gallons an hour per active account by class, averaged by week.</p>
<div class="vtabs" id="nfilter">{nbuttons}</div>{npanels}</div>
<div class="panel"><h2>Night flow steps by district</h2><p class="note">A step is a rise of at
least {num(pol.mnf_step_gpm)} gpm between the weekly means before and after a week, with at
least {num(pol.mnf_sustain_pct, 0)}% of the later weeks above the midpoint. Each bar prints its
rise and whether it stayed up.</p>{rise_bars}</div>
<div class="panel"><h2>Districts</h2><p class="note">Billed
metered consumption is each account's billing cycles spread by day into the period, in kgal
(thousand gallons). Under-registration uses the meter age bands. Inflow is the district meter's
gpm times each interval, in MG, and inflow less billed is a rough district loss before unbilled
use. Meters 15+ counts customer meters at least {pol.aging_years} years old.</p>
{_table(["District", "Accounts", "Metered", "Billed kgal", "Estimated kgal", "Estimated share",
         "Under-registration kgal", "Under %", "Meters 15+", "Median age", "Inflow",
         "Inflow less billed"], dist_rows, 1)}</div></section>
<section id="billing" hidden><div class="panel"><h2>Billing cycle consumption</h2><p
class="note">{t["cycles"]:,} billing cycles closed in the period, {t["estimated_cycles"]:,} of
them on an estimated read. Consumption on a cycle that ends on an estimated read is counted
apart from consumption on actual reads, then both are spread by day into months. Circles:
actual reads; squares, dashed: estimated reads.</p>{est_chart}
{_table(["Month", "Production", "Billed, actual reads", "Billed, estimated reads",
         "Estimated share"], month_rows, 1)}</div>
<div class="panel"><h2>By district</h2><div class="vtabs" id="bfilter">{bbuttons}</div>
{bpanels}</div></section>
<section id="meters" hidden><div class="panel"><h2>Master meters</h2><p class="note">Each
production day is divided by its meter's accuracy on that day, straight-line between the tests
either side and held flat before the first test and after the last. A latest test more than
{pol.master_interval_days} days before the period end, or outside {num(pol.master_low)}% to
{num(pol.master_high)}%, is WL006. Each bar prints its accuracy and status.</p>{master_bars}
{_table(["Meter", "Source", "Tests", "Last test", "Last accuracy", "Days before period end",
         "Status"], master_rows, 3)}
{_table(["Source", "Meter", "Days", "As metered, gal", "Corrected, gal", "Adjustment, gal"],
        source_rows, 2)}</div>
<div class="panel"><h2>Customer meter age</h2><p class="note">Age is the period end year less
the install year. Billed metered consumption on a meter in a band is taken to be the band's
accuracy of the true volume, so under-registration is billed x (100 - accuracy) / accuracy.
</p>{band_bars}
{_table(["Age band", "Accuracy", "Meters", "Billed kgal", "Under-registration kgal"],
        band_rows, 1)}</div></section>
<section id="findings" hidden><div class="panel"><h2>Review rules</h2>
{_table(["Rule", "Title", "Findings"], rule_rows, 2)}</div>
<div class="panel"><h2>Every finding</h2><p class="note">Gallons is the volume at issue where
the rule has one. A finding is a pattern to review in the records.</p>
<div class="filters" id="rfilter">{filt}</div>
{_table(["Rule", "File", "Line", "Subject", "Field", "Text", "Gallons"], f_rows, 6,
        [f.rule for f in an.findings], "findtable")}</div></section>
<section id="data" hidden><div class="panel"><h2>Data-quality rules</h2><p class="note">A row
with one of these errors cannot be trusted and leaves every measure and check.</p>
{_table(["Rule", "Title", "Rows"], dq_rows, 2)}
{_table(["File", "Line", "Rule", "Subject", "Field", "Text"], dq_list, 6)}</div>
<div class="panel"><h2>What else to know</h2>
{_table(["What", "Count", "Effect"], gaps, 1)}</div></section>"""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>water-loss report</title><style>{BASE_CSS}{EXTRA_CSS}</style></head><body>"
            f'<div class="wrap">{head}{sections}<footer>{_e(note(pol))} {len(all_findings(an))} '
            f"rows in findings.csv.</footer></div><script>{JS}</script></body></html>\n")

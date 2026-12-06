"""Repo hygiene: water utility domain only, findings name no one, no em dash, packaging."""

import csv
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS or part.endswith(".egg-info")
                                  for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()
ID = {"ids": lambda p: p.relative_to(ROOT).as_posix()}


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "findings.csv",
            "production.csv", "master_meters.csv", "customers.csv", "reads.csv", "unbilled.csv",
            "dma_flows.csv", "policy.toml", "report.html", "report.json", "report.txt",
            "example-report.html", "_style.py"} <= names


@pytest.mark.parametrize("path", FILES, **ID)
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, **ID)
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


# Words from the project this repo was cut from. Built in pieces so this file does not trip
# its own check.
OLD_WORDS = [re.compile(x, re.I) for x in (
    r"\bme" + "nus?\\b", r"\brec" + "ipes?\\b", r"\bpla" + "tes?\\b", r"\bfo" + "od",
    "resta" + "urant", "kit" + "chen", "bis" + "tro", r"\bch" + "efs?\\b", r"\bso" + "us\\b",
    r"\bingre" + "dient", r"\bent" + "rees?\\b", r"\bdi" + "shes\\b", "pla" + "te_cost",
    "me" + "nu_cost", "me" + "nu-cost", r"\bsupp" + "liers?\\b", r"\bgroc" + "er")]
DOMAIN = [p for p in FILES if p.relative_to(ROOT).parts[0] in ("src", "tests", "docs",
                                                                "examples")
          or p.name in ("README.md", "pyproject.toml")]


@pytest.mark.parametrize("path", DOMAIN, **ID)
def test_no_words_from_the_old_domain(path):
    text = path.read_text(encoding="utf-8")
    for rx in OLD_WORDS:
        m = rx.search(text)
        assert not m, (rx.pattern, path.name, text[max(m.start() - 30, 0):m.end() + 30])


def test_old_word_check_catches_them():
    sample = ("the " + "Me" + "nu and the " + "rec" + "ipe on each " + "pla" + "te, "
              + "fo" + "od cost at the " + "resta" + "urant " + "kit" + "chen, a " + "bis"
              + "tro " + "ch" + "ef")
    assert sum(bool(rx.search(sample)) for rx in OLD_WORDS) >= 8


def test_old_word_check_allows_water_words():
    sample = ("template, platform, district metered area, flood, plated steel, mensuration, "
              "service connection, reservoir, mains, hydrant flushing, chemical feed, chief")
    assert not any(rx.search(sample) for rx in OLD_WORDS)


def test_css_is_free_of_the_old_domain():
    from water_loss._style import CSS
    from water_loss.html_report import EXTRA_CSS

    for rx in OLD_WORDS:
        assert not rx.search(CSS + EXTRA_CSS)


# Outputs never accuse anyone. Built in pieces for the same reason as above.
ACCUSE = re.compile(r"\b(" + "|".join((
    "the" + "ft", "ste" + "al\\w*", "sto" + "le", "sto" + "len", "thi" + "ef", "thie" + "ves",
    "pil" + "fer\\w*", "fra" + "ud\\w*", "embez" + "zl\\w*", "guil" + "ty", "cul" + "prit",
    "dis" + "honest", "sk" + "imming", "lia" + "rs?", "chea" + "t\\w*", "tam" + "per\\w*",
    "illeg" + "al\\w*")) + r")\b", re.I)
SPEAKS = [p for p in FILES if p.relative_to(ROOT).parts[0] in ("src", "docs", "examples")
          or p.name == "README.md"]


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_no_words_that_accuse_anyone(path):
    m = ACCUSE.search(path.read_text(encoding="utf-8"))
    assert not m, (m.group(0) if m else "", path.name)


@pytest.mark.parametrize("word", ["The" + "ft", "ste" + "aling", "sto" + "len", "thi" + "ef",
                                  "fra" + "ud", "tam" + "pering", "illeg" + "al"])
def test_accuse_check_catches_them(word):
    assert ACCUSE.search(f"a {word} here")


def test_accuse_check_allows_utility_terms():
    assert not ACCUSE.search("stainless steel main, unauthorized consumption, steady flow, "
                             "temperature, apparent losses, unbilled authorized use")


def test_outputs_frame_findings_as_patterns_to_review():
    for name in ("report.txt", "report.html"):
        text = " ".join((ROOT / "examples" / "demo" / "out" / name).read_text(
            encoding="utf-8").split())
        assert "not a conclusion about anyone" in text
        assert "To investigate: a leak detection survey" in text


# The balance is framed as modeled on the AWWA M36 / IWA water balance, never as an official
# audit, a validation or a compliance result.
FRAMING = "modeled on the AWWA M36 / IWA water balance"
CLAIMS = re.compile(r"\b(AWWA[- ](certified|validated|approved|compliant)|in compliance|"
                    r"complies with|meets (the )?(AWWA|IWA|EPA|regulatory)|validated audit|"
                    r"official (AWWA )?audit(?! or validation)|level \d validation)\b", re.I)


@pytest.mark.parametrize("name", ["README.md", "examples/demo/out/report.txt",
                                  "examples/demo/out/report.html",
                                  "examples/demo/out/report.json",
                                  "examples/demo/policy.toml"])
def test_framing_wording(name):
    text = " ".join(re.sub(r"(?m)^# ", "", (ROOT / name).read_text(encoding="utf-8")).split())
    assert FRAMING in text
    assert "not an official AWWA audit or validation" in text


def test_framing_constants_in_source():
    from water_loss.reports import FRAMING as CODE_FRAMING
    from water_loss.reports import NOTE

    assert CODE_FRAMING == FRAMING and "not an official AWWA audit or validation" in NOTE
    assert "makes no compliance claim" in NOTE


@pytest.mark.parametrize("path", [p for p in FILES if p.relative_to(ROOT).parts[0] in (
    "docs", "examples") or p.name == "README.md"], **ID)
def test_no_compliance_claims(path):
    m = CLAIMS.search(" ".join(path.read_text(encoding="utf-8").split()))
    assert not m, (m.group(0) if m else "", path.name)


def test_compliance_check_catches_claims():
    for s in ("an AWWA validated result", "this audit complies with M36", "in compliance",
              "an official AWWA audit", "meets AWWA guidance", "Level 1 validation"):
        assert CLAIMS.search(s), s
    assert not CLAIMS.search("not an official AWWA audit or validation, no compliance claim")


PUBLIC = [p for p in FILES
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]


@pytest.mark.parametrize("path", PUBLIC, **ID)
def test_no_local_paths_in_public_files(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x") and LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/water-loss")


SRC = sorted((ROOT / "src" / "water_loss").glob("*.py"))


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_or_global_seed(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    allowed = set(sys.stdlib_module_names) | {"water_loss", "__future__"}
    for m in re.finditer(r"^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import\b|import\s+([A-Za-z_]\w*)"
                         r"[\w.]*\s*$)", path.read_text(encoding="utf-8"), re.M):
        name = m.group(1) or m.group(2)
        assert name in allowed, name


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_is_typed_with_future_annotations(path):
    if path.name in ("__init__.py", "__main__.py"):
        pytest.skip("no annotations here")
    assert "from __future__ import annotations" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_functions_have_return_annotations(path):
    text = path.read_text(encoding="utf-8")
    for m in re.finditer(r"^\s*def \w+\((?:[^()]|\([^()]*\))*\)(\s*->)?", text, re.M):
        assert m.group(1), m.group(0)[:60]


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_has_a_docstring_or_is_tiny(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith('"""') or len(text) < 100


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_money_is_never_a_float_or_decimal_in_source(path):
    text = path.read_text(encoding="utf-8")
    assert "float(row" not in text and "Decimal" not in text


def test_generator_uses_an_explicit_seeded_random():
    text = (ROOT / "src" / "water_loss" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed)" in text
    assert "import time" not in text and "datetime.now" not in text and "today(" not in text


def _rows(name):
    with (ROOT / "examples" / "demo" / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("name", ["production.csv", "master_meters.csv", "customers.csv",
                                  "reads.csv", "unbilled.csv", "dma_flows.csv"])
def test_demo_has_no_personal_columns(name):
    head = (ROOT / "examples" / "demo" / name).read_text(
        encoding="utf-8").splitlines()[0].lower().split(",")
    for word in ("name", "employee", "address", "street", "phone", "email", "owner", "card",
                 "ssn", "lat", "lon"):
        assert not any(word in h for h in head), word


def test_districts_and_sources_are_the_fictional_ones():
    known = {"North zone", "East zone", "South zone", "West zone", "Central zone",
             "Transmission main"}
    found = {r["district"] for r in _rows("customers.csv")}
    assert known <= found and len(found - known) == 2
    for typo in found - known:  # the two WL009 plants: a known name with one letter dropped
        assert any(len(k) == len(typo) + 1 and any(k[:i] + k[i + 1:] == typo
                                                   for i in range(len(k))) for k in known)
    assert {r["source"] for r in _rows("production.csv")} == {
        "Well 1", "Well 2", "Well 3", "Surface plant"}


def test_accounts_are_codes_not_names():
    assert all(re.fullmatch(r"[A-Z]{1,3}-\d{4,5}", r["account"]) for r in _rows("customers.csv"))


def test_no_email_addresses_or_phone_numbers_in_examples():
    email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
    phone = re.compile(r"\b\d{3}[-.]\d{3}[-.]\d{4}\b")
    for p in PUBLIC:
        if p.suffix == ".html" or p.name == "README.md":
            continue
        text = p.read_text(encoding="utf-8")
        assert not email.search(text) and not phone.search(text), p.name


@pytest.mark.parametrize("path", PUBLIC + SRC, **ID)
def test_no_street_addresses(path):
    rx = re.compile(r"\b\d{1,5} [A-Z][a-z]+ (Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|"
                    r"Boulevard|Blvd|Court|Ct|Way|Hwy|Place|Pl)\b")
    assert not rx.search(path.read_text(encoding="utf-8")), path.name


# No real places: no state, county or city names. Built in pieces as above.
PLACES = re.compile(r"\b(" + "|".join((
    "Kent" + "ucky", "Ohi" + "o", "Tex" + "as", "Calif" + "ornia", "Virg" + "inia",
    "Tenn" + "essee", "Pike" + "ville", "Lex" + "ington", "Louis" + "ville", "Cinc" + "innati",
    "Coun" + "ty of", r"\w+ Coun" + "ty", "Spring" + "field", "Frank" + "fort")) + r")\b")


@pytest.mark.parametrize("path", PUBLIC + SRC, **ID)
def test_no_real_places(path):
    m = PLACES.search(path.read_text(encoding="utf-8"))
    assert not m, (m.group(0) if m else "", path.name)


def test_place_check_catches_them():
    assert PLACES.search("a utility in " + "Ohi" + "o") and PLACES.search("Clark " + "County")


def test_fictional_utility_named_plainly():
    assert "Synthetic Water District (fictional)" in (ROOT / "README.md").read_text(
        encoding="utf-8")


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_script_and_python(pyproject):
    assert pyproject["project"]["scripts"]["water-loss"] == "water_loss.cli:main"
    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["dependencies"] == []


def test_pyproject_identity(pyproject):
    assert pyproject["project"]["authors"] == [{"name": "chasebuilds"}]
    assert pyproject["project"]["name"] == "water-loss"
    assert pyproject["project"]["urls"]["Homepage"] == \
        "https://github.com/chasebuilds/water-loss"


@pytest.mark.parametrize("word", ["Water loss audit", "small water utility", "production",
                                  "master meter tests", "billing reads", "unbilled use",
                                  "district metered area", FRAMING,
                                  "not an official AWWA audit or validation"])
def test_pyproject_description_is_water_utility_domain(pyproject, word):
    d = " ".join(pyproject["project"]["description"].split())
    assert word in d
    assert not any(rx.search(d) for rx in OLD_WORDS) and not ACCUSE.search(d)


def test_pyproject_keywords_are_water_utility_domain(pyproject):
    kw = pyproject["project"]["keywords"]
    assert {"water-loss", "water-audit", "water-balance", "non-revenue-water",
            "infrastructure-leakage-index", "minimum-night-flow", "district-metered-area",
            "water-utility"} <= set(kw)
    assert not any(rx.search(" ".join(kw)) for rx in OLD_WORDS)


@pytest.mark.parametrize("word", ["water balance", "non-revenue water", "system input volume",
                                  "apparent losses", "real losses", "infrastructure leakage "
                                  "index", "minimum night flow", "master meter",
                                  "district metered area", "billing reads", "unbilled",
                                  "gallons"])
def test_readme_is_water_utility_domain(word):
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split()).lower()
    assert text.startswith("# water-loss") and word in text


def test_pytest_config(pyproject):
    ini = pyproject["tool"]["pytest"]["ini_options"]
    assert ini["pythonpath"] == ["src"] and ini["testpaths"] == ["tests"]


def test_ruff_config(pyproject):
    assert {"build", "dist"} <= set(pyproject["tool"]["ruff"]["extend-exclude"])
    assert pyproject["tool"]["ruff"]["target-version"] == "py311"


def test_license_text():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "Copyright (c) 2026 chasebuilds" in text


def test_ci_workflow():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7",
              "actions/setup-python@v7", "contents: read", "ruff check .", "pytest"):
        assert s in ci, s


def test_gitignore_covers_caches():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for s in (".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", "*.egg-info/"):
        assert s in text


def test_gitattributes_normalizes_line_endings():
    assert "text=auto eol=lf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")


def test_version_matches(pyproject):
    from water_loss import __version__

    assert pyproject["project"]["version"] == __version__


def test_readme_urls_are_allowlisted():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for url in re.findall(r"https?://[^\s)\]>\"'`]+", text):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/")), url


def test_docs_folder_contents():
    names = sorted(p.name for p in (ROOT / "docs").iterdir())
    assert names == ["districts-dark.png", "example-report.html", "overview-light.png"]


@pytest.mark.parametrize("name", ["overview-light.png", "districts-dark.png"])
def test_screenshots_are_real_pngs(name):
    data = (ROOT / "docs" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 20000
    assert int.from_bytes(data[16:20], "big") == 1280

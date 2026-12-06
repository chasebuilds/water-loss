"""The command line: every command, exit codes, policy lookup and a child process."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from water_loss import __version__
from water_loss.cli import main
from water_loss.loader import FILES
from water_loss.policy import POLICY_TOML

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"


def test_rules(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 15 and out[0].startswith("DQ001") and out[-1].startswith("WL010")


def test_policy_to_stdout_and_file(capsys, tmp_path):
    assert main(["policy"]) == 0
    assert capsys.readouterr().out == POLICY_TOML
    f = tmp_path / "p.toml"
    assert main(["policy", "-o", str(f)]) == 0
    assert "mnf_step_gpm" in f.read_text(encoding="utf-8")


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


@pytest.mark.parametrize("fmt,marker", [("text", "water-loss 0.1.0"), ("json", '"tool"'),
                                        ("html", "<!doctype html>")])
def test_report_formats(capsys, fmt, marker):
    assert main(["report", str(EX), "--format", fmt]) == 0
    assert marker in capsys.readouterr().out


def test_report_to_file(tmp_path):
    f = tmp_path / "r.json"
    assert main(["report", str(EX), "--format", "json", "-o", str(f)]) == 0
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["period"] == {"start": "2025-07-01", "end": "2026-06-30", "days": 365}


def _copy_inputs(dst):
    dst.mkdir()
    for name in FILES:
        shutil.copy(EX / name, dst / name)
    return dst


def test_policy_toml_in_the_folder_is_used(tmp_path):
    d = _copy_inputs(tmp_path / "in")
    base = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    (d / "policy.toml").write_text(POLICY_TOML.replace('retail_rate_per_kgal = "6.85"',
                                                      'retail_rate_per_kgal = "13.70"'),
                                   encoding="utf-8")
    f = tmp_path / "r.json"
    assert main(["report", str(d), "--format", "json", "-o", str(f)]) == 0
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["balance"]["apparent_cost"] > base["balance"]["apparent_cost"] * 1.9


def test_built_in_policy_when_the_folder_has_none(tmp_path):
    d = _copy_inputs(tmp_path / "in")
    f = tmp_path / "r.txt"
    assert main(["report", str(d), "-o", str(f)]) == 0
    assert f.read_text(encoding="utf-8") == (EX / "out" / "report.txt").read_text(
        encoding="utf-8")


def test_check_exit_codes(capsys):
    assert main(["check", str(EX)]) == 1
    capsys.readouterr()
    assert main(["check", str(EX), "--rule", "wl004"]) == 0
    rows = capsys.readouterr().out.strip().splitlines()
    assert len(rows) == 4 and all(",WL004," in r for r in rows[1:])
    assert main(["check", str(EX), "--rule", "DQ003"]) == 1


def test_check_unknown_rule(capsys):
    assert main(["check", str(EX), "--rule", "XX1"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_missing_input(capsys, tmp_path):
    assert main(["report", str(tmp_path / "nope")]) == 2
    assert "error:" in capsys.readouterr().err


def test_bad_policy(capsys, tmp_path):
    f = tmp_path / "p.toml"
    f.write_text(POLICY_TOML.replace("mnf_step_gpm = 12", "mnf_step_gpm = -1"),
                 encoding="utf-8")
    assert main(["report", str(EX), "--policy", str(f)]) == 2
    assert "mnf_step_gpm" in capsys.readouterr().err


def test_bad_format_is_a_usage_error():
    with pytest.raises(SystemExit) as e:
        main(["report", str(EX), "--format", "pdf"])
    assert e.value.code == 2


def test_demo_with_seed(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d"), "--inputs-only", "--seed", "3"]) == 0
    assert "wrote 7 files" in capsys.readouterr().out
    assert (tmp_path / "d" / "reads.csv").read_text(encoding="utf-8") != (
        EX / "reads.csv").read_text(encoding="utf-8")


def _child(*args):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p)}
    return subprocess.run([sys.executable, "-m", "water_loss", *args], capture_output=True,
                          text=True, cwd=ROOT, env=env, check=False, encoding="utf-8")


def test_child_process_rules():
    r = _child("rules")
    assert r.returncode == 0 and "WL010" in r.stdout


def test_child_process_check_exit_one():
    r = _child("check", str(EX))
    assert r.returncode == 1 and r.stdout.startswith("file,line,rule")


def test_child_process_bad_args():
    r = _child("report")
    assert r.returncode == 2 and "usage" in r.stderr


def test_child_process_report_matches_committed_text():
    r = _child("report", str(EX))
    assert r.returncode == 0
    assert r.stdout == (EX / "out" / "report.txt").read_text(encoding="utf-8")

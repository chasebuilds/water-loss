"""Command line: demo, check, report, policy, rules."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from water_loss import __version__
from water_loss.analysis import Analysis, analyze
from water_loss.demo import write_demo
from water_loss.html_report import to_html
from water_loss.loader import InputError, load
from water_loss.policy import POLICY_TOML, Policy, PolicyError, load_policy
from water_loss.reports import findings_csv, to_json, to_text
from water_loss.rules import RULES


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="water-loss", description="Water loss audit on "
                                "production, master meter tests, billing reads, unbilled use "
                                "and district flows.")
    p.add_argument("--version", action="version", version=f"water-loss {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("folder", help="a folder holding the six CSV files")
        sp.add_argument("--policy", help="policy TOML (default: policy.toml in the folder, "
                        "else the built-in example policy)")
        sp.add_argument("-o", "--output", help="write to this file instead of stdout")

    d = sub.add_parser("demo", help="write the synthetic inputs and every output")
    d.add_argument("folder")
    d.add_argument("--inputs-only", action="store_true")
    d.add_argument("--seed", type=int, default=None, help="generator seed (default: the "
                   "committed demo's)")
    c = sub.add_parser("check", help="list findings as CSV, exit 1 if any data error")
    common(c)
    c.add_argument("--rule", help="only this rule, such as WL004 or DQ002")
    r = sub.add_parser("report", help="the full report")
    common(r)
    r.add_argument("--format", choices=["text", "json", "html"], default="text")
    po = sub.add_parser("policy", help="print the built-in example policy")
    po.add_argument("-o", "--output")
    sub.add_parser("rules", help="list the data-quality rules and review rules")
    return p


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def _policy(args: argparse.Namespace) -> Policy:
    if args.policy:
        return load_policy(args.policy)
    local = Path(args.folder) / "policy.toml"
    return load_policy(local if local.is_file() else None)


def _analysis(args: argparse.Namespace) -> Analysis:
    return analyze(load(args.folder), _policy(args))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "demo":
            kw = {} if args.seed is None else {"seed": args.seed}
            files = write_demo(args.folder, args.inputs_only, **kw)
            print(f"wrote {len(files)} files under {args.folder}")
            return 0
        if args.cmd == "policy":
            _emit(POLICY_TOML, args.output)
            return 0
        if args.cmd == "rules":
            for x in RULES.values():
                print(f"{x.id}  {x.severity:<6} {x.title}")
            return 0
        if args.cmd == "check" and args.rule and args.rule.upper() not in RULES:
            print(f"error: unknown rule {args.rule}", file=sys.stderr)
            return 2
        an = _analysis(args)
        if args.cmd == "check":
            if args.rule:
                rid = args.rule.upper()
                an.inputs.issues[:] = [i for i in an.inputs.issues if i.rule == rid]
                an.findings[:] = [f for f in an.findings if f.rule == rid]
            _emit(findings_csv(an), args.output)
            return 1 if an.inputs.issues else 0
        fmt = args.format
        _emit(to_html(an) if fmt == "html" else to_json(an) if fmt == "json" else to_text(an),
              args.output)
        return 0
    except (InputError, PolicyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())

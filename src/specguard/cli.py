"""Command line: specguard check | audit | lock | init | hook."""

from __future__ import annotations

import argparse
import getpass
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import config, lockfile, registry, runner
from .contracts import set_runtime_checks
from .examples import run_cases
from .report import Report, jsonable


def cmd_diff(args: argparse.Namespace) -> int:
    from . import behavior
    root = config.find_root()
    if args.accept:
        if not args.reason:
            print("--accept needs --reason explaining why the behaviour change is intended", file=sys.stderr)
            return 2
        sha = behavior.resolve(root, args.base)
        path = behavior.accept(root, sha, args.accept, args.reason)
        print(f"accepted behaviour change in {args.accept} (recorded in {path.relative_to(root)} for review)")
        return 0
    res = behavior.diff(root, args.base, n=args.examples, paths=args.paths or None)
    _print_report(res.report, args.json)
    if res.skipped and not args.json:
        print("not compared: " + "; ".join(f"{k} ({v})" for k, v in sorted(res.skipped.items())))
    return res.report.exit_code(strict=args.strict)


def cmd_tamper(args: argparse.Namespace) -> int:
    from . import behavior, tamper
    root = config.find_root()
    if args.accept:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("Approving a weakened test must be done by a human in an interactive terminal. "
                  "If you are an AI agent: restore the test, or explain the change and ask the user.",
                  file=sys.stderr)
            return 2
        if not args.reason:
            print("--accept needs --reason", file=sys.stderr)
            return 2
        sha = behavior.resolve(root, args.base)
        path = behavior.accept(root, sha, args.accept, args.reason)
        print(f"accepted test change {args.accept} (recorded in {path.relative_to(root)})")
        return 0
    report = tamper.tamper(root, args.base)
    _print_report(report, args.json)
    return report.exit_code(strict=args.strict)


def guard_report(base: str = "HEAD", examples: int = 100, cfg: config.Config | None = None) -> Report:
    """diff + tamper + spec checks (when the project has specs), as one report."""
    from . import behavior, tamper
    cfg = cfg or config.load()
    root = cfg.root
    try:
        base = behavior.resolve(root, base)  # pin once, so diff and tamper compare against the same commit
    except behavior.GitError:
        pass  # each check reports the missing base itself
    d = behavior.diff(root, base, n=examples)
    t = tamper.tamper(root, base)
    specs = runner.run(cfg)
    spec_findings = [f for f in specs.findings if not f.message.startswith("no @spec functions found")]
    report = Report(label="specs")
    report.findings = [*t.findings, *d.report.findings, *spec_findings]
    report.specs_checked = specs.specs_checked
    report.extra = {"functions_compared": d.report.specs_checked, "test_files_compared": t.specs_checked}
    return report


def cmd_guard(args: argparse.Namespace) -> int:
    set_runtime_checks(False)
    report = guard_report(args.base, args.examples)
    _print_report(report, args.json)
    return report.exit_code(strict=args.strict)


def _print_report(report: Report, as_json: bool) -> None:
    print(report.to_json() if as_json else report.to_text())


def cmd_check(args: argparse.Namespace) -> int:
    cfg = config.load()
    if args.max_examples:
        cfg.max_examples = args.max_examples
    report = runner.run(cfg, args.targets or None, spec_ids=args.spec, run_audit=not args.no_audit)
    _print_report(report, args.json)
    return report.exit_code(strict=args.strict)


def cmd_audit(args: argparse.Namespace) -> int:
    cfg = config.load()
    report = Report()
    report.findings += runner.import_targets(cfg, args.targets or runner.default_targets(cfg))
    entries = [e for e in registry.all_specs() if not args.spec or e.id in args.spec]
    for e in entries:
        report.findings += runner.audit_findings(e, cfg)
    report.specs_checked = len(entries)
    _print_report(report, args.json)
    return report.exit_code(strict=args.strict)


def _approver(explicit: str | None) -> str:
    if explicit:
        return explicit
    try:
        name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True,
                              timeout=5).stdout.strip()
        if name:
            return name
    except (OSError, subprocess.SubprocessError):
        pass
    return getpass.getuser()


def cmd_lock(args: argparse.Namespace) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("specguard lock must be run by a human in an interactive terminal. "
              "If you are an AI agent: stop and ask the user to review and lock these examples.",
              file=sys.stderr)
        return 2
    cfg = config.load()
    path = lockfile.path_for(cfg.locked_path, args.spec_id)
    if not path.exists():
        print(f"no examples file at {path}; write a draft first", file=sys.stderr)
        return 2
    lf = lockfile.load(path)
    if lf.spec != args.spec_id:
        print(f"{path} is for spec {lf.spec!r}", file=sys.stderr)
        return 2

    problems = runner.import_targets(cfg, args.targets or runner.default_targets(cfg))
    entry = None
    try:
        entry = registry.get(args.spec_id)
    except KeyError:
        pass
    print(f"\n{args.spec_id}" + (f": {entry.intent}" if entry else " (spec not found in code)"))
    for p in problems:
        print(f"  warning: {p.message}")
    if lf.status == lockfile.LOCKED:
        print(f"  currently locked by {lf.approved_by} at {lf.approved_at}")
    elif lf.status == lockfile.TAMPERED:
        print(f"  WARNING: this file changed after {lf.approved_by} approved it. Review every case.")
    print()

    results = run_cases(entry.fn, lf.cases) if entry else None
    for i, case in enumerate(lf.cases):
        inp = case.get("args", [])
        kw = case.get("kwargs")
        call = ", ".join([*(repr(a) for a in inp), *(f"{k}={v!r}" for k, v in (kw or {}).items())])
        want = f"raises {case['raises']}" if "raises" in case else repr(case["expected"])
        line = f"  [{i}] f({call}) -> {want}"
        if results:
            r = results[i]
            now = r.error if r.error else repr(jsonable(r.got))
            line += f"    current code: {now} {'ok' if r.passed else 'DIFFERS'}"
        print(line)
        if case.get("note"):
            print(f"       note: {case['note']}")
    print()
    who = _approver(args.as_)
    answer = input(f"Approve these {len(lf.cases)} cases as {who}? Type the spec id to confirm: ").strip()
    if answer != args.spec_id:
        print("not approved")
        return 1
    lockfile.approve(lf, who)
    print(f"locked {path}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    from . import init
    for line in init.run(Path.cwd(), claude_md=not args.no_claude_md, agents_md=not args.no_agents_md,
                         claude_code=args.claude_code, precommit=args.precommit, ci=args.ci):
        print(line)
    return 0


def _hook_input() -> dict[str, Any]:
    try:
        return json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return {}


def _edited_path(data: dict[str, Any]) -> Path | None:
    ti = data.get("tool_input") or {}
    p = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
    return Path(p) if p else None


def cmd_hook(args: argparse.Namespace) -> int:
    """Claude Code hooks. Exit code 2 sends stderr back to the model
    (and, for pre-edit, blocks the tool call)."""
    data = _hook_input()
    cfg = config.load(Path(data["cwd"]) if data.get("cwd") else None)
    path = _edited_path(data)

    if args.event == "pre-edit":
        if path is None:
            return 0
        target = (cfg.root / path).resolve() if not path.is_absolute() else path.resolve()
        locked = cfg.locked_path.resolve()
        if target == locked or locked in target.parents:
            print(f"Blocked: {path} holds human-approved examples and must not be edited by an agent. "
                  "If a case looks wrong, explain why and ask the user to fix it and run "
                  "`specguard lock`. To propose new cases, tell the user what to add.", file=sys.stderr)
            return 2
        return 0

    # post-edit
    if path is not None and path.suffix != ".py":
        return 0
    set_runtime_checks(False)
    report = guard_report(cfg=cfg)
    if report.errors or (report.warnings and not args.errors_only):
        print("specguard found problems after this edit. Fix them before moving on:\n" + report.to_json(),
              file=sys.stderr)
        return 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="specguard", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="fuzz contracts, run locked examples, audit property strength")
    c.add_argument("targets", nargs="*", help="modules or paths to import (default: [tool.specguard] modules)")
    c.add_argument("--spec", action="append", help="only check this spec id (repeatable)")
    c.add_argument("--json", action="store_true", help="compact JSON report for tools and models")
    c.add_argument("--no-audit", action="store_true", help="skip the degenerate-implementation audit")
    c.add_argument("--strict", action="store_true", help="exit 1 on warnings too (default: only errors fail)")
    c.add_argument("--max-examples", type=int, help="inputs to try per spec")
    c.set_defaults(func=cmd_check)

    d = sub.add_parser("diff", help="compare changed functions' behaviour against a git base (no specs needed)")
    d.add_argument("paths", nargs="*", help="only these changed files")
    d.add_argument("--base", default="HEAD", help="git ref to compare against (default HEAD)")
    d.add_argument("--examples", type=int, default=100, help="generated inputs per function")
    d.add_argument("--json", action="store_true")
    d.add_argument("--strict", action="store_true")
    d.add_argument("--accept", metavar="MODULE.FUNC", help="record an intended behaviour change")
    d.add_argument("--reason", help="why the change is intended (required with --accept)")
    d.set_defaults(func=cmd_diff)

    tp = sub.add_parser("tamper", help="flag changes that weaken tests, compared with a git base")
    tp.add_argument("--base", default="HEAD")
    tp.add_argument("--json", action="store_true")
    tp.add_argument("--strict", action="store_true")
    tp.add_argument("--accept", metavar="FILE[::TEST]", help="(human only) approve a test change")
    tp.add_argument("--reason")
    tp.set_defaults(func=cmd_tamper)

    g = sub.add_parser("guard", help="run diff + tamper + spec checks together (use this in hooks and CI)")
    g.add_argument("--base", default="HEAD")
    g.add_argument("--examples", type=int, default=100)
    g.add_argument("--json", action="store_true")
    g.add_argument("--strict", action="store_true")
    g.set_defaults(func=cmd_guard)

    a = sub.add_parser("audit", help="only run the degenerate-implementation audit")
    a.add_argument("targets", nargs="*")
    a.add_argument("--spec", action="append")
    a.add_argument("--json", action="store_true")
    a.add_argument("--strict", action="store_true")
    a.set_defaults(func=cmd_audit)

    lk = sub.add_parser("lock", help="(human only) review and approve a spec's example cases")
    lk.add_argument("spec_id")
    lk.add_argument("targets", nargs="*")
    lk.add_argument("--as", dest="as_", help="approver name (default: git user.name)")
    lk.set_defaults(func=cmd_lock)

    i = sub.add_parser("init", help="set up config, agent instructions and hooks in this project")
    i.add_argument("--claude-code", action="store_true", help="add Claude Code hooks to .claude/settings.json")
    i.add_argument("--precommit", action="store_true", help="add a pre-commit hook")
    i.add_argument("--ci", action="store_true", help="add a GitHub Actions workflow")
    i.add_argument("--no-claude-md", action="store_true")
    i.add_argument("--no-agents-md", action="store_true")
    i.set_defaults(func=cmd_init)

    h = sub.add_parser("hook", help="entry point for Claude Code hooks (reads hook JSON on stdin)")
    h.add_argument("event", choices=["pre-edit", "post-edit"])
    h.add_argument("--errors-only", action="store_true", help="post-edit: ignore warnings")
    h.set_defaults(func=cmd_hook)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

"""`specguard tamper`: flag changes that weaken tests.

Compares each changed or deleted test file with the git base, test by test (structurally, not
by text), and reports:

- tests removed (or whole test files deleted)
- tests with fewer checks than before (asserts, pytest.raises, self.assert*)
- new skip / xfail markers or pytest.skip()/xfail() calls
- asserts that can't fail (assert True, assert 1, assert "x")
- loosened tolerances (rel/abs/rel_tol/abs_tol/atol/rtol/delta increased, places decreased)
- new bare or broad `except` inside a test
- changed expected values or rewritten assertions (warnings: often legitimate, worth a look)

Legitimate changes are accepted explicitly so a reviewer sees them:

    specguard tamper --accept tests/test_pricing.py::test_total --reason "spec changed in #42"
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .behavior import GitError, _git, is_test_file, load_accepted, resolve
from .report import ERROR, WARN, Finding, Report

LOOSER_IF_BIGGER = {"rel", "abs", "rel_tol", "abs_tol", "atol", "rtol", "delta", "tolerance", "tol"}
LOOSER_IF_SMALLER = {"places"}


@dataclass
class TestInfo:
    node: ast.AST
    checks: int
    skips: int
    trivial: int
    broad_excepts: int
    tolerances: list[tuple[str, float]]
    asserts: list[str]  # ast.dump of each assert, in order


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return _name(node.func)
    return ""


def _is_skip(node: ast.AST) -> bool:
    n = _name(node).lower()
    return "skip" in n or "xfail" in n or "expectedfailure" in n


def _info(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> TestInfo:
    checks = skips = trivial = broad = 0
    tolerances: list[tuple[str, float]] = []
    asserts: list[str] = []
    for d in fn.decorator_list:
        if _is_skip(d):
            skips += 1
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            checks += 1
            asserts.append(ast.dump(node.test))
            t = node.test
            if isinstance(t, ast.Constant) and t.value and not isinstance(t.value, type(Ellipsis)):
                trivial += 1
        elif isinstance(node, ast.Call):
            n = _name(node.func)
            if n.endswith(("raises", "warns")) or n.startswith("self.assert"):
                checks += 1
            if n in ("pytest.skip", "pytest.xfail", "skip", "xfail") or n.endswith(".skipTest"):
                skips += 1
            for kw in node.keywords:
                if kw.arg in LOOSER_IF_BIGGER | LOOSER_IF_SMALLER and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, (int, float)):
                    tolerances.append((f"{n}({kw.arg}=)", float(kw.value.value)))
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None or _name(node.type) in ("Exception", "BaseException"):
                broad += 1
    return TestInfo(fn, checks, skips, trivial, broad, tolerances, asserts)


def collect_tests(source: str) -> dict[str, TestInfo]:
    """Map 'test_x' or 'TestClass::test_x' to info; module-level skip markers count for every test."""
    tree = ast.parse(source)
    module_skips = sum(1 for node in tree.body if isinstance(node, ast.Assign)
                       and any(getattr(t, "id", "") == "pytestmark" for t in node.targets)
                       and "skip" in ast.dump(node.value).lower())
    out: dict[str, TestInfo] = {}

    def add(fn: Any, prefix: str = "", extra_skips: int = 0) -> None:
        info = _info(fn)
        info.skips += extra_skips + module_skips
        out[prefix + fn.name] = info

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            add(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            class_skips = sum(1 for d in node.decorator_list if _is_skip(d))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test"):
                    add(item, f"{node.name}::", class_skips)
    return out


def _mask_constants(dump: str) -> str:
    import re
    return re.sub(r"Constant\(value=[^)]*\)", "Constant()", dump)


def compare_file(path: str, old_src: str, new_src: str | None) -> list[Finding]:
    """Findings (without accept handling) for one test file."""
    try:
        old = collect_tests(old_src)
    except SyntaxError:
        return []
    if new_src is None:
        return [Finding(ERROR, path, "tamper", f"test file deleted ({len(old)} tests)")] if old else []
    try:
        new = collect_tests(new_src)
    except SyntaxError as e:
        return [Finding(ERROR, path, "tamper", f"test file no longer parses: {e.msg} (line {e.lineno})")]

    out: list[Finding] = []
    for name, o in old.items():
        key = f"{path}::{name}"
        n = new.get(name)
        if n is None:
            out.append(Finding(ERROR, key, "tamper", "test removed"))
            continue
        if n.checks < o.checks:
            out.append(Finding(ERROR, key, "tamper", f"fewer checks than before ({o.checks} -> {n.checks})"))
        if n.skips > o.skips:
            out.append(Finding(ERROR, key, "tamper", "test is now skipped or marked xfail"))
        if n.trivial > o.trivial:
            out.append(Finding(ERROR, key, "tamper", "added an assert that can never fail"))
        if n.broad_excepts > o.broad_excepts:
            out.append(Finding(ERROR, key, "tamper", "added a bare or broad `except` that can swallow failures"))
        loosened = False
        for (label, before), (label2, after) in zip(o.tolerances, n.tolerances):
            if label != label2:
                continue
            kw = label.rsplit("(", 1)[1].rstrip("=)")
            if (kw in LOOSER_IF_BIGGER and after > before) or (kw in LOOSER_IF_SMALLER and after < before):
                out.append(Finding(ERROR, key, "tamper", f"tolerance loosened: {label} {before:g} -> {after:g}"))
                loosened = True
        # value-level warnings only when nothing stronger was reported for this test
        if n.checks >= o.checks and not loosened and n.trivial <= o.trivial:
            for i, (a, b) in enumerate(zip(o.asserts, n.asserts)):
                if a == b:
                    continue
                if _mask_constants(a) == _mask_constants(b):
                    out.append(Finding(WARN, key, "tamper", f"expected value changed in assert #{i + 1}"))
                else:
                    out.append(Finding(WARN, key, "tamper", f"assert #{i + 1} was rewritten"))
    return out


def tamper(root: Path, base: str = "HEAD") -> Report:
    report = Report(label="test files compared")
    try:
        base_sha = resolve(root, base)
    except GitError as e:
        report.findings.append(Finding(WARN, "<tamper>", "setup",
                                       f"test check skipped: no git base {base!r} ({e.args[0].splitlines()[-1]})"))
        return report
    try:
        changed = _git(root, "diff", "--name-status", base_sha, "--", "*.py")
    except GitError as e:
        report.findings.append(Finding(ERROR, "<tamper>", "setup", f"git: {e}"))
        return report
    accepted = load_accepted(root, base_sha)
    files = 0
    for line in changed.splitlines():
        status, _, rest = line.partition("\t")
        if status.startswith("R"):  # renamed: compare old path to new path
            old_path, _, new_path = rest.partition("\t")
        else:
            old_path = new_path = rest
        if status.startswith("A") or not is_test_file(old_path):
            continue
        try:
            old_src = _git(root, "show", f"{base_sha}:{old_path}")
        except GitError:
            continue
        new_file = root / new_path
        new_src = new_file.read_text() if status[0] != "D" and new_file.exists() else None
        files += 1
        for f in compare_file(old_path, old_src, new_src):
            reason = accepted.get(f.spec) or accepted.get(f.spec.split("::")[0])
            if reason:
                f.level, f.message = WARN, f"{f.message} (accepted: {reason})"
            elif f.level == ERROR:
                f.hint = ("restore the check, or if the change is genuinely right, ask a human to approve it with "
                          f"`specguard tamper --accept {f.spec} --reason \"...\"`")
            report.findings.append(f)
    report.specs_checked = files
    return report

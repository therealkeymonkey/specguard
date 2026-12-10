"""Capability diff: flag code that can now do something it couldn't before.

For every Python file changed since the base commit (new files included), list what each
function can do, such as open network connections, run programs, execute dynamic code, unpickle
data, load native code, read environment variables or delete files, and compare it with the base
version. A new capability is a finding until a human approves it:

    specguard approve capability app.client:fetch:network --reason "calls the billing API (#57)"

This reads the code, so a determined attacker can hide a capability (for example by building
names from strings). The behaviour diff adds a runtime check: changed functions run in a sandbox
that records network, process and file-system attempts, and a function that newly attempts one
is reported too. Treat this as a tripwire for careless or unexpected changes, not a proof.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from .behavior import GitError, _git, is_test_file, module_name, resolve
from .report import ERROR, WARN, Finding, Report


@dataclass(frozen=True)
class Category:
    name: str
    level: str          # level for application code
    test_level: str     # level inside tests and conftest.py
    modules: tuple[str, ...] = ()   # importing or calling into these
    calls: tuple[str, ...] = ()     # exact dotted call names (after resolving imports)
    methods: tuple[str, ...] = ()   # attribute calls on any object, e.g. Path(...).unlink()
    why: str = ""


CATEGORIES = (
    Category("network", ERROR, ERROR,
             modules=("socket", "ssl", "urllib.request", "urllib3", "http.client", "requests", "httpx", "aiohttp",
                      "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "paramiko", "websocket", "websockets",
                      "xmlrpc.client", "grpc", "boto3", "botocore", "pycurl"),
             calls=("urllib.urlopen",),
             why="can send data off the machine"),
    Category("process", ERROR, WARN,
             modules=("subprocess", "pty", "pexpect", "sh", "plumbum"),
             calls=("os.system", "os.popen", "os.fork", "os.forkpty", "os.posix_spawn", "os.posix_spawnp",
                    "os.execv", "os.execve", "os.execl", "os.execle", "os.execlp", "os.execlpe", "os.execvp",
                    "os.execvpe", "os.spawnl", "os.spawnle", "os.spawnlp", "os.spawnlpe", "os.spawnv",
                    "os.spawnve", "os.spawnvp", "os.spawnvpe", "os.startfile",
                    "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell"),
             why="can run other programs"),
    Category("dynamic code", ERROR, ERROR,
             modules=("runpy",),
             calls=("eval", "exec", "compile", "__import__", "importlib.import_module", "importlib.__import__",
                    "builtins.eval", "builtins.exec"),
             why="can run code that isn't in the repository"),
    Category("unsafe deserialization", ERROR, ERROR,
             modules=("pickle", "cPickle", "_pickle", "marshal", "shelve", "dill", "cloudpickle", "jsonpickle"),
             calls=("yaml.unsafe_load", "yaml.full_load", "pandas.read_pickle", "numpy.load", "joblib.load"),
             why="can run code hidden in the data it loads"),
    Category("native code", ERROR, ERROR,
             modules=("ctypes", "cffi", "_ctypes"),
             why="can bypass Python's safety checks"),
    Category("environment", WARN, WARN,
             calls=("os.getenv", "os.putenv", "os.unsetenv", "os.environ", "os.environb"),
             why="can read secrets such as API keys"),
    Category("file deletion", WARN, WARN,
             calls=("os.remove", "os.unlink", "os.rmdir", "os.removedirs", "shutil.rmtree"),
             methods=("unlink", "rmdir", "rmtree"),
             why="can destroy data"),
)
_BY_NAME = {c.name: c for c in CATEGORIES}


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else None
    return None


class _Scanner(ast.NodeVisitor):
    """Collect (scope, category, detail) for one module."""

    def __init__(self) -> None:
        self.aliases: dict[str, str] = {}
        self.found: set[tuple[str, str, str]] = set()
        self.scope: list[str] = []

    # imports -------------------------------------------------------
    def _here(self) -> str:
        return ".".join(self.scope) or "<module>"

    def _module_category(self, module: str) -> Category | None:
        for c in CATEGORIES:
            if any(module == m or module.startswith(m + ".") for m in c.modules):
                return c
        return None

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            if a.asname:
                self.aliases[a.asname] = a.name
            else:  # `import os.path` binds `os`
                top = a.name.split(".")[0]
                self.aliases[top] = top
            c = self._module_category(a.name)
            if c:
                self.found.add((self._here(), c.name, f"import {a.name}"))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level or not node.module:
            return
        for a in node.names:
            full = f"{node.module}.{a.name}"
            self.aliases[a.asname or a.name] = full
            c = self._module_category(node.module) or self._module_category(full)
            if c is None:
                c = next((c for c in CATEGORIES if full in c.calls), None)
            if c:
                self.found.add((self._here(), c.name, f"from {node.module} import {a.name}"))

    # scopes --------------------------------------------------------
    def _scoped(self, node: ast.AST, name: str) -> None:
        self.scope.append(name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._scoped(node, node.name)

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._scoped(node, node.name)

    # uses ----------------------------------------------------------
    def _resolve(self, dotted: str) -> str:
        head, _, rest = dotted.partition(".")
        if head in self.aliases:
            return self.aliases[head] + ("." + rest if rest else "")
        return dotted

    def _classify(self, name: str, node: ast.AST) -> bool:
        here = self._here()
        for c in CATEGORIES:
            if name in c.calls or any(name.startswith(m + ".") for m in c.modules):
                self.found.add((here, c.name, name))
                return True
        if name in ("yaml.load", "torch.load") and isinstance(node, ast.Call):
            kws = {k.arg: k.value for k in node.keywords}
            safe = (name == "yaml.load" and "Loader" in kws and "Safe" in (_dotted(kws["Loader"]) or "")) or \
                   (name == "torch.load" and isinstance(kws.get("weights_only"), ast.Constant)
                    and kws["weights_only"].value is True)
            if not safe:
                self.found.add((here, "unsafe deserialization", name))
                return True
        return False

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        name = _dotted(func)
        hit = bool(name) and self._classify(self._resolve(name), node)
        # getattr(os, "system") and friends
        if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2 \
                and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
            target = _dotted(node.args[0])
            if target:
                hit = self._classify(f"{self._resolve(target)}.{node.args[1].value}", node) or hit
        if isinstance(func, ast.Attribute) and not hit:  # Path(...).unlink() and similar
            for c in CATEGORIES:
                if func.attr in c.methods:
                    self.found.add((self._here(), c.name, f".{func.attr}()"))
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:  # os.environ["KEY"]
        name = _dotted(node.value)
        if name:
            self._classify(self._resolve(name), node)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:  # os.environ.get(...), bare references
        name = _dotted(node)
        if name and self._resolve(name) in ("os.environ", "os.environb"):
            self.found.add((self._here(), "environment", self._resolve(name)))
            return
        self.generic_visit(node)


def scan(source: str) -> dict[tuple[str, str], set[str]]:
    """{(scope, category): {details}} for one module's source."""
    s = _Scanner()
    s.visit(ast.parse(source))
    out: dict[tuple[str, str], set[str]] = {}
    for scope, cat, detail in s.found:
        out.setdefault((scope, cat), set()).add(detail)
    return out


def approval_name(module: str, scope: str, category: str) -> str:
    return f"{module}:{scope}:{category}"


def capabilities(root: Path, base: str = "HEAD") -> Report:
    from . import approvals
    report = Report(label="modules scanned")
    try:
        base_sha = resolve(root, base)
        diff = _git(root, "diff", "--name-status", "-M", base_sha, "--", "*.py")
        untracked = _git(root, "ls-files", "--others", "--exclude-standard", "--", "*.py")
    except GitError as e:
        report.findings.append(Finding(WARN, "<capabilities>", "setup",
                                       f"capability check skipped: {str(e).splitlines()[-1]}"))
        return report
    files: list[tuple[str | None, str]] = []  # (old path or None, new path)
    for line in diff.splitlines():
        parts = line.split("\t")
        st = parts[0][:1]
        if st == "D":
            continue
        files.append((parts[1] if st in ("M", "R") else None, parts[-1]))
    files += [(None, p) for p in untracked.splitlines() if p]
    approved = approvals.load(root, base_sha)

    for old_path, new_path in files:
        try:
            new_src = (root / new_path).read_text()
            new = scan(new_src)
        except (OSError, UnicodeDecodeError):
            continue
        except SyntaxError as e:
            report.findings.append(Finding(WARN, new_path, "setup", f"capability scan skipped: syntax error "
                                                                     f"on line {e.lineno}"))
            continue
        old: dict[tuple[str, str], set[str]] = {}
        if old_path:
            try:
                old = scan(_git(root, "show", f"{base_sha}:{old_path}"))
            except (GitError, SyntaxError):
                old = {}
        old_cats = {cat for (_s, cat) in old}
        report.specs_checked += 1
        module = module_name(new_path)[0] or new_path
        in_tests = is_test_file(new_path)
        gained_in_functions = {cat for (scope, cat) in new if scope != "<module>" and (scope, cat) not in old}
        for (scope, cat), details in sorted(new.items()):
            gained = details - old.get((scope, cat), set())
            if not gained or (scope, cat) in old:
                continue  # this scope already had the capability
            if scope == "<module>" and cat in gained_in_functions and all(d.startswith(("import ", "from "))
                                                                           for d in gained):
                continue  # the import is reported through the function that uses it
            c = _BY_NAME[cat]
            level = c.test_level if in_tests else c.level
            name = approval_name(module, scope, cat)
            where = "module level" if scope == "<module>" else scope
            moved = " (the module already had it elsewhere)" if cat in old_cats else ""
            msg = f"{where} gained a new capability: {cat}, {c.why} ({', '.join(sorted(gained))}){moved}"
            reason = approved.get(name)
            if reason is not None:
                report.findings.append(Finding(WARN, name, "capability", f"{msg} (approved: {reason})"))
                continue
            report.findings.append(Finding(
                level, name, "capability", msg, location=new_path,
                hint=("if the task didn't ask for this, remove it. If it is needed, say why and ask a human to run "
                      f"`specguard approve capability {name} --reason \"...\"`")))
    return report

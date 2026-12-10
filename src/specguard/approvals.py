"""Approvals: how a human says "this flagged change is intended".

Every guard check (behaviour diff, test tampering, new capabilities, protected files) fails until
the change is fixed or approved. Approvals live in ``.specguard/accepted.json`` so they show up
in code review:

    {"base": "<commit sha>",
     "accepted": {"app.pricing.total": {"kind": "behavior", "reason": "...", "digest": "...",
                                         "signer": "you@example.com", "signature": "-----BEGIN SSH SIGNATURE-----..."}}}

Approvals only count for the base commit they were made against, and each one records a digest
of the code it approved. If that code changes afterwards the approval goes stale and the
finding comes back, so an approval for one edit can't cover a later one.

Signed approvals
----------------
Anyone who can write files, including a coding agent, can write ``accepted.json``. To stop an
agent approving its own changes, add trusted SSH public keys to ``.specguard/allowed_signers``
(``specguard signers add``). Once that file is in the *base* commit:

* every approval must carry an SSH signature (``ssh-keygen -Y sign``) by a listed key;
* the signers list is read from the base commit, never the working tree, so a change can't
  add its own key and approve itself;
* approving needs an interactive terminal, and the signing key should have a passphrase or be a
  hardware key, since an agent running as you can otherwise use it.

Without ``allowed_signers`` approvals are trusted as written (fine for solo use; the guard says
so in its output).
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .behavior import GitError, _git
from .report import WARN, Finding

ACCEPT_FILE = ".specguard/accepted.json"
SIGNERS_FILE = ".specguard/allowed_signers"
NAMESPACE = "specguard-approval"
KINDS = ("behavior", "test", "capability", "file")
HUMAN_ONLY = ("test", "capability", "file")  # never approvable from a non-interactive session


class ApprovalError(RuntimeError):
    pass


@dataclass
class Approvals:
    trusted: dict[str, str] = field(default_factory=dict)  # name -> reason
    problems: list[Finding] = field(default_factory=list)
    signing_required: bool = False

    def get(self, *names: str) -> str | None:
        for n in names:
            if n in self.trusted:
                return self.trusted[n]
        return None


# ------------------------------------------------------------------ what an approval is bound to

def infer_kind(name: str) -> str:
    if name.count(":") == 2 and "::" not in name:
        return "capability"
    if "::" in name or name.endswith(".py"):
        return "test"
    return "behavior"


def _module_file(root: Path, module: str) -> Path | None:
    rel = module.replace(".", "/")
    for prefix in ("", "src/"):
        for cand in (f"{prefix}{rel}.py", f"{prefix}{rel}/__init__.py"):
            if (root / cand).is_file():
                return root / cand
    return None


def _find_def(tree: ast.AST, dotted: str) -> ast.AST | None:
    node: Any = tree
    for part in dotted.split("."):
        node = next((n for n in getattr(node, "body", [])
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == part), None)
        if node is None:
            return None
    return node


def _sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def digest(root: Path, kind: str, name: str) -> str:
    """Fingerprint of the code an approval covers. Formatting-only edits don't change it."""
    try:
        if kind == "file":
            p = root / name
            return _sha(p.read_bytes()) if p.is_file() else "deleted"
        if kind == "test":
            path, _, test = name.partition("::")
            p = root / path
            if not p.is_file():
                return "deleted"
            if not test:
                return _sha(p.read_bytes())
            node = _find_def(ast.parse(p.read_text()), test.replace("::", "."))
            return _sha(ast.dump(node)) if node else "missing"
        if kind == "capability":
            module, scope, _cat = name.split(":")
            f = _module_file(root, module)
            if f is None:
                return "missing"
            tree = ast.parse(f.read_text())
            node = tree if scope == "<module>" else _find_def(tree, scope)
            return _sha(ast.dump(node)) if node else "missing"
        module, _, func = name.rpartition(".")
        f = _module_file(root, module)
        if f is None:
            return "missing"
        node = _find_def(ast.parse(f.read_text()), func)
        return _sha(ast.dump(node)) if node else "missing"
    except (OSError, SyntaxError, ValueError):
        return "unreadable"


# ------------------------------------------------------------------ signatures

def _payload(base: str, name: str, entry: dict[str, Any]) -> bytes:
    fields = {"base": base, "name": name, **{k: entry.get(k) for k in ("kind", "reason", "digest", "signer")}}
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()


def _ssh_keygen() -> str:
    exe = shutil.which("ssh-keygen")
    if not exe:
        raise ApprovalError("ssh-keygen not found; install OpenSSH 8.2 or later to sign or verify approvals")
    return exe


def sign(payload: bytes, key: str) -> str:
    exe = _ssh_keygen()
    with tempfile.TemporaryDirectory() as t:
        msg = Path(t) / "approval"
        msg.write_bytes(payload)
        # no capture of stdin/stderr: ssh-keygen may ask for the key's passphrase
        r = subprocess.run([exe, "-Y", "sign", "-q", "-f", os.path.expanduser(key), "-n", NAMESPACE, str(msg)],
                           stdout=subprocess.DEVNULL, timeout=300, check=False)
        sig = msg.with_suffix(".sig")
        if r.returncode != 0 or not sig.exists():
            raise ApprovalError(f"signing with {key} failed")
        return sig.read_text()


def verify(payload: bytes, signature: str, signer: str, allowed_signers: str) -> bool:
    exe = _ssh_keygen()
    with tempfile.TemporaryDirectory() as t:
        signers, sig = Path(t) / "allowed_signers", Path(t) / "approval.sig"
        signers.write_text(allowed_signers)
        sig.write_text(signature)
        r = subprocess.run([exe, "-Y", "verify", "-f", str(signers), "-I", signer, "-n", NAMESPACE, "-s", str(sig)],
                           input=payload, capture_output=True, timeout=60, check=False)
        return r.returncode == 0


def base_signers(root: Path, base_sha: str) -> str | None:
    """allowed_signers as of the base commit: the working-tree copy is never trusted."""
    try:
        text = _git(root, "show", f"{base_sha}:{SIGNERS_FILE}")
    except GitError:
        return None
    return text if any(line.strip() and not line.lstrip().startswith("#") for line in text.splitlines()) else None


def _git_config(root: Path, key: str) -> str | None:
    try:
        return _git(root, "config", "--get", key).strip() or None
    except GitError:
        return None


def signing_key(root: Path, explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    if os.environ.get("SPECGUARD_SIGNING_KEY"):
        return os.environ["SPECGUARD_SIGNING_KEY"]
    if _git_config(root, "gpg.format") == "ssh":
        key = _git_config(root, "user.signingkey")
        if key and not key.startswith("key::"):
            return key
    return None


# ------------------------------------------------------------------ read / write

def _read(root: Path, base_sha: str) -> dict[str, Any]:
    path = root / ACCEPT_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    return data.get("accepted", {}) if data.get("base") == base_sha else {}


def load(root: Path, base_sha: str) -> Approvals:
    signers = base_signers(root, base_sha)
    out = Approvals(signing_required=signers is not None)
    for name, entry in _read(root, base_sha).items():
        def problem(msg: str, name: str = name) -> None:
            out.problems.append(Finding(WARN, name, "approval", msg,
                                        hint="the approval is ignored, so the original finding stands"))
        if isinstance(entry, str):
            if signers:
                problem("approval is unsigned, and this repository requires signed approvals")
            else:
                out.trusted[name] = entry
            continue
        if not isinstance(entry, dict):
            continue
        kind = entry.get("kind") or infer_kind(name)
        if entry.get("digest") and digest(root, kind, name) != entry["digest"]:
            problem("the code changed after this approval was given; approve it again if the new version is right")
            continue
        if signers:
            if not entry.get("signature") or not entry.get("signer"):
                problem("approval is unsigned, and this repository requires signed approvals")
                continue
            try:
                ok = verify(_payload(base_sha, name, entry), entry["signature"], entry["signer"], signers)
            except ApprovalError as e:
                problem(f"cannot verify the signature: {e}")
                continue
            if not ok:
                problem(f"signature is not valid for a key trusted for {entry['signer']} in the base commit's "
                        f"{SIGNERS_FILE}")
                continue
        out.trusted[name] = str(entry.get("reason", ""))
    return out


def record(root: Path, base_sha: str, name: str, reason: str, *, kind: str | None = None,
           key: str | None = None, signer: str | None = None) -> Path:
    """Write an approval (signed when required or when a key is given). Locked and atomic."""
    kind = kind or infer_kind(name)
    if kind not in KINDS:
        raise ApprovalError(f"unknown approval kind {kind!r} (expected one of {', '.join(KINDS)})")
    required = base_signers(root, base_sha) is not None
    entry: dict[str, Any] = {"kind": kind, "reason": reason, "digest": digest(root, kind, name)}
    key = signing_key(root, key) if (required or key or os.environ.get("SPECGUARD_SIGNING_KEY")) else None
    if required and not key:
        raise ApprovalError("this repository requires signed approvals: pass --key PATH, set SPECGUARD_SIGNING_KEY, "
                            "or configure git with gpg.format=ssh and user.signingkey")
    if key:
        entry["signer"] = signer or _git_config(root, "user.email") or ""
        if not entry["signer"]:
            raise ApprovalError("no signer identity: pass --signer or set git user.email")
        entry["signature"] = sign(_payload(base_sha, name, entry), key)

    path = root / ACCEPT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.parent / ".lock", "w") as lock:
        try:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        except ImportError:  # Windows: no flock; single writer assumed
            pass
        data = {"base": base_sha, "accepted": _read(root, base_sha)}
        data["accepted"][name] = entry
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        os.replace(tmp, path)
    return path


def add_signer(root: Path, public_key: str, identity: str) -> Path:
    key = Path(os.path.expanduser(public_key))
    text = key.read_text().strip() if key.is_file() else public_key.strip()
    parts = text.split()
    if len(parts) < 2 or not (parts[0].startswith("ssh-") or parts[0].startswith(("ecdsa-", "sk-"))):
        raise ApprovalError(f"{public_key} is not an SSH public key (expected e.g. 'ssh-ed25519 AAAA...')")
    path = root / SIGNERS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text() if path.exists() else (
        "# Keys trusted to sign specguard approvals. Read from the base commit, so changes here take\n"
        "# effect only after they are merged. Format: identity namespaces=\"specguard-approval\" key\n")
    line = f'{identity} namespaces="{NAMESPACE}" {parts[0]} {parts[1]}\n'
    if line not in existing:
        path.write_text(existing.rstrip("\n") + "\n" + line)
    return path

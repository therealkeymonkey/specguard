"""Drive the experiment by hand when the model is reached some other way
(e.g. a chat UI or agents with no API key). Same prompts, feedback and
scoring as run.py; you relay prompts and replies.

    python bench/manual.py init DIR [--tasks ...] [--rounds 4]
    python bench/manual.py next DIR             # cells waiting for a reply + their prompt files
    python bench/manual.py submit DIR CELL REPLY_FILE [--tokens N]
    python bench/manual.py report DIR

Run one command at a time per experiment directory; commands don't lock against each other.

WARNING: `submit` and `report` run code written by a model on your machine. Use a container or a
throwaway VM.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from run import (SYSTEM, TASKSETS, Result, extract_code, feedback, first_prompt, hidden_score,  # noqa: E402
                 load_taskset, retry_prompt, setup_workdir, summarise)

PREAMBLE = SYSTEM + " Do not use any tools: no file reads, no commands, no searches. Work only from this message.\n\n"
# When agents relay prompts via files, they get exactly two tool calls per round (read prompt,
# write reply). `submit --tool-uses N` records the count; `report` flags any difference. Cells
# submitted without --tool-uses (e.g. a chat UI) are not checked; use `report --tools-per-round 0`
# to switch the check off entirely.


def _positive(v: str) -> int:
    n = int(v)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def _load(d: Path) -> dict[str, Any]:
    return json.loads((d / "state.json").read_text())


def _save(d: Path, state: dict[str, Any]) -> None:
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=2))
    os.replace(tmp, d / "state.json")  # atomic: an interrupted save never leaves half a file


def _workdir(d: Path, c: dict[str, Any]) -> Path:
    """The cell's workdir, refusing anything outside DIR/work (e.g. a hand-edited state.json)."""
    wd = Path(c["workdir"])
    wd = (wd if wd.is_absolute() else d / wd).resolve()
    root = (d / "work").resolve()
    if root != wd and root not in wd.parents:
        sys.exit(f"refusing workdir outside {root}: {wd}")
    return wd


def _tasks(name: str) -> list[dict[str, Any]]:
    tasks, prelude = load_taskset(name)
    for t in tasks:
        t["_prelude"] = prelude
    return tasks


def _task(tid: str, taskset: str = "basic") -> dict[str, Any]:
    return next(t for t in _tasks(taskset) if t["id"] == tid)


def cmd_init(a: argparse.Namespace) -> None:
    TASKS = _tasks(a.taskset)
    known = {t["id"] for t in TASKS}
    unknown = sorted(set(a.tasks or []) - known)
    if unknown:
        sys.exit(f"unknown task ids: {', '.join(unknown)} (known: {', '.join(sorted(known))})")
    d = Path(a.dir).resolve()
    d.mkdir(parents=True, exist_ok=False)
    try:
        state: dict[str, Any] = {"rounds": a.rounds, "taskset": a.taskset, "cells": {}}
        for t in TASKS:
            if a.tasks and t["id"] not in a.tasks:
                continue
            for cond in a.conditions:
                cell = f"{t['id']}_{cond}"
                wd = setup_workdir(t, cond, d / "work")
                (d / "prompts").mkdir(exist_ok=True)
                (d / "prompts" / f"{cell}_1.md").write_text(PREAMBLE + first_prompt(t, cond, wd))
                state["cells"][cell] = {"task": t["id"], "condition": cond, "workdir": str(wd.resolve()),
                                        "round": 0, "done": False, "feedback_passed": False, "tokens": 0,
                                        "degenerate": 0, "tool_uses": None, "last_reply_sha": None}
        _save(d, state)
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)  # leave nothing half-made, so init can be retried
        raise
    print(f"{len(state['cells'])} cells; prompts in {d / 'prompts'}")


def cmd_next(a: argparse.Namespace) -> None:
    d = Path(a.dir)
    for cell, c in _load(d)["cells"].items():
        if not c["done"]:
            print(cell, d / "prompts" / f"{cell}_{c['round'] + 1}.md")


def cmd_submit(a: argparse.Namespace) -> None:
    d = Path(a.dir).resolve()
    state = _load(d)
    c = state["cells"][a.cell]
    if c["done"]:
        sys.exit(f"{a.cell} is already done")
    task, wd = _task(c["task"], state.get("taskset", "basic")), _workdir(d, c)
    reply = Path(a.reply).read_text()
    sha = hashlib.sha256(reply.encode()).hexdigest()
    if sha == c.get("last_reply_sha"):
        sys.exit(f"{a.cell}: this reply was already submitted; not counting it as a new round")
    c["last_reply_sha"] = sha
    c["round"] += 1
    c["tokens"] += a.tokens
    if a.tool_uses is not None:
        c["tool_uses"] = (c.get("tool_uses") or 0) + a.tool_uses
    (d / "prompts" / f"{a.cell}_{c['round']}_reply.md").write_text(reply)
    (wd / "impl.py").write_text(extract_code(reply))
    ok, out, extra = feedback(task, c["condition"], wd)
    c["degenerate"] += extra.get("degenerate", 0)
    if ok:
        c["done"], c["feedback_passed"] = True, True
        print(f"{a.cell}: feedback passed in round {c['round']}")
    elif c["round"] >= state["rounds"]:
        c["done"] = True
        print(f"{a.cell}: out of rounds")
    else:
        nxt = d / "prompts" / f"{a.cell}_{c['round'] + 1}.md"
        nxt.write_text(retry_prompt(c["condition"], out))
        print(f"{a.cell}: needs another round -> {nxt}")
    _save(d, state)


def cmd_report(a: argparse.Namespace) -> None:
    d = Path(a.dir).resolve()
    state = _load(d)
    if not state["cells"]:
        sys.exit("no cells in this experiment")
    results = []
    for cell, c in state["cells"].items():
        r = Result(c["task"], c["condition"], 1, rounds=c["round"], feedback_passed=c["feedback_passed"],
                   tokens=c["tokens"], degenerate_warnings_seen=c["degenerate"])
        r.hidden_passed, r.hidden_total = hidden_score(_task(c["task"], state.get("taskset", "basic")),
                                                       _workdir(d, c))
        expected = 2 * c["round"] * a.tools_per_round
        if c.get("tool_uses") is not None and a.tools_per_round and c["tool_uses"] != expected:
            r.error = f"model used {c['tool_uses']} tools (expected {expected})"
        if not c["done"]:
            r.error = (r.error or "") + " unfinished"
        results.append(r)
    table = summarise(results)
    (d / "results.md").write_text(table + "\n")
    print(table)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init"); i.add_argument("dir"); i.add_argument("--tasks", nargs="*")
    i.add_argument("--rounds", type=_positive, default=4)
    i.add_argument("--taskset", choices=sorted(TASKSETS), default="basic")
    i.add_argument("--conditions", nargs="+", choices=["A", "B"], default=["A", "B"])
    i.set_defaults(f=cmd_init)
    n = sub.add_parser("next"); n.add_argument("dir"); n.set_defaults(f=cmd_next)
    s = sub.add_parser("submit"); s.add_argument("dir"); s.add_argument("cell"); s.add_argument("reply")
    s.add_argument("--tokens", type=int, default=0); s.add_argument("--tool-uses", type=int, default=None)
    s.set_defaults(f=cmd_submit)
    r = sub.add_parser("report"); r.add_argument("dir")
    r.add_argument("--tools-per-round", type=int, default=1, help="1 = expect 2 calls per round, 0 = don't check")
    r.set_defaults(f=cmd_report)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()

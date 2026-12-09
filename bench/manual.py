"""Drive the experiment by hand when the model is reached some other way
(e.g. a chat UI or agents with no API key). Same prompts, feedback and
scoring as run.py; you relay prompts and replies.

    python bench/manual.py init DIR [--tasks ...] [--rounds 4]
    python bench/manual.py next DIR             # cells waiting for a reply + their prompt files
    python bench/manual.py submit DIR CELL REPLY_FILE [--tokens N]
    python bench/manual.py report DIR
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from run import (SYSTEM, Result, extract_code, feedback, first_prompt, hidden_score,  # noqa: E402
                 retry_prompt, setup_workdir, summarise)
from tasks import TASKS  # noqa: E402

PREAMBLE = SYSTEM + " Do not use any tools: no file reads, no commands, no searches. Work only from this message.\n\n"
# When agents relay prompts via files, they get exactly two tool calls per round (read prompt,
# write reply); `submit --tool-uses` records the count and `report` flags any difference.


def _load(d: Path) -> dict[str, Any]:
    return json.loads((d / "state.json").read_text())


def _save(d: Path, state: dict[str, Any]) -> None:
    (d / "state.json").write_text(json.dumps(state, indent=2))


def _task(tid: str) -> dict[str, Any]:
    return next(t for t in TASKS if t["id"] == tid)


def cmd_init(a: argparse.Namespace) -> None:
    d = Path(a.dir)
    d.mkdir(parents=True, exist_ok=False)
    state: dict[str, Any] = {"rounds": a.rounds, "cells": {}}
    for t in TASKS:
        if a.tasks and t["id"] not in a.tasks:
            continue
        for cond in ("A", "B"):
            cell = f"{t['id']}_{cond}"
            wd = setup_workdir(t, cond, d / "work")
            (d / "prompts").mkdir(exist_ok=True)
            (d / "prompts" / f"{cell}_1.md").write_text(PREAMBLE + first_prompt(t, cond, wd))
            state["cells"][cell] = {"task": t["id"], "condition": cond, "workdir": str(wd), "round": 0,
                                    "done": False, "feedback_passed": False, "tokens": 0,
                                    "degenerate": 0, "tool_uses": 0}
    _save(d, state)
    print(f"{len(state['cells'])} cells; prompts in {d / 'prompts'}")


def cmd_next(a: argparse.Namespace) -> None:
    d = Path(a.dir)
    for cell, c in _load(d)["cells"].items():
        if not c["done"]:
            print(cell, d / "prompts" / f"{cell}_{c['round'] + 1}.md")


def cmd_submit(a: argparse.Namespace) -> None:
    d = Path(a.dir)
    state = _load(d)
    c = state["cells"][a.cell]
    if c["done"]:
        sys.exit(f"{a.cell} is already done")
    task, wd = _task(c["task"]), Path(c["workdir"])
    reply = Path(a.reply).read_text()
    c["round"] += 1
    c["tokens"] += a.tokens
    c["tool_uses"] += a.tool_uses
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
    d = Path(a.dir)
    state = _load(d)
    results = []
    for cell, c in state["cells"].items():
        r = Result(c["task"], c["condition"], 1, rounds=c["round"], feedback_passed=c["feedback_passed"],
                   tokens=c["tokens"], degenerate_warnings_seen=c["degenerate"])
        r.hidden_passed, r.hidden_total = hidden_score(_task(c["task"]), Path(c["workdir"]))
        expected = 2 * c["round"]  # one read + one write per round
        if c["tool_uses"] != expected:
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
    i.add_argument("--rounds", type=int, default=4); i.set_defaults(f=cmd_init)
    n = sub.add_parser("next"); n.add_argument("dir"); n.set_defaults(f=cmd_next)
    s = sub.add_parser("submit"); s.add_argument("dir"); s.add_argument("cell"); s.add_argument("reply")
    s.add_argument("--tokens", type=int, default=0); s.add_argument("--tool-uses", type=int, default=0)
    s.set_defaults(f=cmd_submit)
    r = sub.add_parser("report"); r.add_argument("dir"); r.set_defaults(f=cmd_report)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()

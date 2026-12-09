# specguard

Contracts, locked examples and degenerate-implementation checks for AI-written Python code.

specguard is built around a few ideas:

- A short spec is easier to **audit** than a long implementation.
- Checks only help if they are **independent** of the model writing the code.
- A property set that a trivial implementation also satisfies is too weak.
- When a check fails, the model needs a report it can act on, not a 60-line traceback.

Status: prototype (0.1.0).

## Install

```bash
pip install git+https://github.com/therealkeymonkey/specguard   # Python 3.11+
# or, from a clone:
pip install -e .
pip install -e '.[dev]'     # + pytest, jsonschema for the test suite
```

## Writing a spec

```python
import math
from specguard import spec, requires, ensures, prop

@spec("PRICE-001",
      intent="Order total: qty x price. 10% off over 100 units, 15% off over 500.",
      boundaries={"qty": [100, 500]})          # also tries 99/100/101 and 499/500/501
@requires(lambda qty, price: qty >= 0 and price >= 0)
@ensures(lambda result, qty, price: 0 <= result <= qty * price + 1e-9)
@ensures(lambda result, qty, price: qty > 100 or math.isclose(result, qty * price),
         desc="no discount at or below 100 units")
@prop(lambda f, qty, price: math.isclose(f(qty, 2 * price), 2 * f(qty, price)),
      desc="total scales linearly with price")
def total(qty: int, price: float) -> float: ...
```

- **`@requires`**: which inputs are valid. Invalid inputs are skipped when fuzzing.
- **`@ensures`**: a predicate over `result` and the inputs.
- **`@prop`**: a relational property. It receives `f`, the implementation, so the audit can run the same property against trivial stand-ins.

Predicates receive arguments by parameter name, and `desc=` gives a predicate a readable name in reports. `specguard.props` has ready-made properties (`idempotent`, `ordered`, `is_permutation`, `preserves_length`, `output_in_input`, ...). None of them is enough on its own.

Other `@spec` options:

- `strategies={"n": st.integers(1, 100)}` overrides the inputs inferred from type hints.
- `raises=(ValueError,)` declares exceptions the function may raise for valid inputs.
- `allow_degenerate=["identity"]` silences an audit warning for a stand-in that is genuinely a correct implementation.
- `examples=False` means no locked examples file is required.

At runtime the contracts are checked on every call only when `SPECGUARD_RUNTIME=1` is set or inside pytest with the plugin active. Otherwise the wrapper calls straight through.

## Locked examples

`specs/locked/PRICE-001.json` holds input and output cases approved by a human:

```json
{"spec": "PRICE-001",
 "cases": [{"args": [100, 2.0], "expected": 200.0, "note": "no discount at exactly 100"},
           {"args": [-1, 2.0], "raises": "ValueError"}],
 "approved_by": null, "approved_at": null, "sha256": null}
```

Anyone, including a model, can write a **draft** like this (`sha256: null`). Only `specguard lock PRICE-001` can approve it. That command shows each case next to what the current code returns, requires an interactive terminal, and asks for the spec id to be typed. It then records the approver and a sha256 of the cases. If a case or the approver is edited afterwards, the hash no longer matches and the check fails. Drafts and missing files fail too.

## Commands

```bash
specguard check [targets] [--json] [--spec ID] [--no-audit] [--strict]
specguard audit [targets] [--json]
specguard lock SPEC-ID [--as NAME]          # human only
specguard init [--claude-code] [--precommit] [--ci]
specguard hook pre-edit|post-edit           # used by the Claude Code hooks
```

`check` does three things:

1. Fuzzes `@ensures` and `@prop` with Hypothesis and reports the smallest failing input it finds.
2. Runs the locked examples.
3. Audits property strength with the stand-ins identity, constant, first element, empty and None. You can add your own with `specguard.register_standin`.

Exit codes: `0` clean, `1` errors, `3` warnings only (`--strict` turns warnings into `1`), `2` usage problem.

Targets are modules or paths. By default they come from `[tool.specguard] modules` in pyproject.toml. If that list is empty, the whole project is scanned. When scanning paths, only files that mention specguard are imported. Finding no specs at all is an error, so a misconfigured project can't pass by checking nothing.

Example `--json` output for a boundary bug:

```json
{"tool": "specguard", "ok": false, "specs": 2, "errors": 2, "warnings": 0, "findings": [
  {"level": "error", "spec": "PRICE-001", "check": "ensures",
   "message": "@ensures failed: no discount at or below 100 units",
   "intent": "Order total: ...", "input": {"qty": 100, "price": 1.0}, "got": 90.0,
   "shrunk": true, "location": "pricing.py:10"},
  {"level": "error", "spec": "PRICE-001", "check": "example", "message": "example 1 failed",
   "input": [100, 2.0], "expected": 200.0, "got": 180.0, "hint": "no discount at exactly 100"}]}
```

The JSON Schema is at `specguard.report.SCHEMA`.

## Agent integration

`specguard init` sets up a project:

- adds `[tool.specguard]` to pyproject.toml, and specguard to `[project].dependencies` if there is a `[project]` table
- creates `specs/locked/`
- adds a short conventions block to `CLAUDE.md` and `AGENTS.md`, between markers, without touching existing content. The block covers the rules, the `@spec` options and the examples file format, so an agent doesn't have to read specguard's source

Optional flags:

- `--claude-code` merges hooks into `.claude/settings.json`:
  - **PreToolUse** blocks Edit/Write on anything under `specs/locked/`.
  - **PostToolUse** runs `specguard check` after a `.py` edit. If it finds problems, it sends the JSON report back to the model (exit code 2).
- `--precommit` adds a pre-commit hook.
- `--ci` adds a GitHub Actions workflow.

The pytest plugin turns on automatically in any project with `[tool.specguard]`. It adds one test item per spec and checks contracts during your normal tests. Turn it off with `--no-specguard`.

Limits:

- The pre-edit hook only covers the edit tools. A shell command can still change a locked file, but the hash check catches that.
- `lock` refusing to run without a terminal is a speed bump, not real security. Pair it with code review of `specs/locked/`.

## Demo

```bash
cd demo/pricing && specguard check && pytest
```

The demo's examples were approved as "demo data". Re-lock them yourself if you build on it.

## Experiment

`bench/` compares two conditions on six small tasks with hidden ground-truth tests:

- **A**: plain pytest examples, with pytest output as feedback.
- **B**: specguard, with the same examples locked and `check --json` output as feedback.

```bash
python bench/run.py --check-references                 # tasks are self-consistent
python bench/run.py --fake --runs 1                    # plumbing only, no model
pip install anthropic && ANTHROPIC_API_KEY=... \
  python bench/run.py --model claude-sonnet-5-5 --runs 3 --rounds 4
```

Results go to `bench/results/` as JSON (with transcripts) and a markdown table. In condition B, warnings count as unfinished, so the model is asked to fix weak properties. Keep that in mind when comparing round counts.

## Tests

```bash
pytest
```

## Not built yet

Hallucinated-API guard, context cards, mutation-based spec strength, effect declarations, assumption ledger, reference oracles, snapshots, frozen regions, an MCP server.

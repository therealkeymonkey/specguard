# specguard

**Guardrails for AI-written Python: checks the coding agent can't quietly weaken.**

Coding agents are good at making tests pass. That isn't the same as writing correct code. An agent
that misunderstands a requirement writes wrong code and wrong tests that agree with each other. When
a test fails, it may simply edit the test. specguard is a small Python library that makes the
checks independent of the agent:

- **Contracts** state what a function must do in a few lines that a person can actually review.
  This is the part of the job where a human adds the most value.
- **Locked examples** are input/output cases a human approves. They're protected by a hash, so an
  agent can propose cases but can't change approved ones without the check failing.
- **A degenerate-implementation audit** tries trivial stand-ins (identity, a constant, "return the
  first element", empty, None) against your properties. It warns when one of them would also pass,
  meaning the properties are too weak to catch a real bug.
- **Compact JSON reports** give the agent the failing input, the expected and actual values, and a
  hint, without a traceback.
- **Agent integration**: rules in `CLAUDE.md` and `AGENTS.md`, Claude Code hooks, a pytest plugin,
  pre-commit and CI, so the checks run without relying on the agent to remember.

> **Status:** early prototype (0.1.0). The API may change. Whether it measurably improves agent
> output is still an open question. The repository includes an experiment to find out, and results
> are very welcome.

## Quick start

```bash
pip install git+https://github.com/therealkeymonkey/specguard   # Python 3.11+
cd your-project
specguard init --claude-code   # config, agent rules, hooks; add --precommit / --ci if you like
```

Write a spec:

```python
import math
from specguard import spec, requires, ensures, prop

@spec("PRICE-001",
      intent="Order total: qty x price. 10% off over 100 units, 15% off over 500.",
      boundaries={"qty": [100, 500]})        # always tries 99/100/101 and 499/500/501
@requires(lambda qty, price: qty >= 0 and price >= 0)
@ensures(lambda result, qty, price: 0 <= result <= qty * price + 1e-9)
@ensures(lambda result, qty, price: qty > 100 or math.isclose(result, qty * price),
         desc="no discount at or below 100 units")
@prop(lambda f, qty, price: math.isclose(f(qty, 2 * price), 2 * f(qty, price)),
      desc="total scales linearly with price")
def total(qty: int, price: float) -> float:
    ...
```

Add a few examples as a draft in `specs/locked/PRICE-001.json`. You can write them yourself, or let
the agent propose them:

```json
{"spec": "PRICE-001",
 "cases": [{"args": [100, 2.0], "expected": 200.0, "note": "no discount at exactly 100"},
           {"args": [101, 2.0], "expected": 181.8}],
 "approved_by": null, "approved_at": null, "sha256": null}
```

Review and approve them. Only a person at a terminal can do this:

```bash
specguard lock PRICE-001
```

Then check:

```bash
specguard check          # human-readable
specguard check --json   # for agents and tools
```

If someone writes `qty >= 100` where the spec says "over 100", the check reports it like this:

```json
{"level": "error", "spec": "PRICE-001", "check": "ensures",
 "message": "@ensures failed: no discount at or below 100 units",
 "input": {"qty": 100, "price": 1.0}, "got": 90.0, "shrunk": true, "location": "pricing.py:10"}
```

## How it works

`specguard check` runs three independent checks on every spec:

| Check | What it does | Catches |
|---|---|---|
| **Fuzz** | Generates inputs with [Hypothesis](https://hypothesis.works) from type hints, with boundary values mixed in, then tests every `@ensures` and `@prop` and shrinks any failure to the smallest input | Logic errors, off-by-one boundaries, unexpected exceptions |
| **Examples** | Runs the locked cases and verifies their hash | Misread requirements, and agents editing tests to make them pass |
| **Audit** | Runs trivial stand-in implementations against your properties | Specs too weak to catch anything |

- **Exit codes:** `0` no errors (warnings are printed but don't fail), `1` errors. With `--strict`,
  warnings fail too. `2` means a usage problem, such as `lock` run without a terminal.
- **Finding no specs at all is an error,** so a misconfigured project can't pass by checking
  nothing.

### Writing specs

- **`@requires(pred)`**: which inputs are valid. Invalid inputs are skipped when fuzzing.
- **`@ensures(pred)`**: a predicate over `result` and the inputs.
- **`@prop(pred)`**: a relational property. It receives `f`, the implementation itself, so the
  audit can run the same property against stand-ins.
- Predicates receive arguments by parameter name. `desc=` gives a predicate a readable name in
  reports.
- `specguard.props` has ready-made properties: `idempotent`, `ordered`, `is_permutation`,
  `preserves_length`, `output_in_input`, `subset_of_input`, `involution`. Each one alone is
  satisfied by some trivial implementation, and the audit will tell you which.

`@spec` options:

| Option | Purpose |
|---|---|
| `boundaries={"qty": [100]}` | Always try these values and their neighbours |
| `strategies={"n": st.integers(1, 100)}` | Override the inputs inferred from type hints |
| `raises=(ValueError,)` | Exceptions the function may raise for valid inputs |
| `allow_degenerate=["identity"]` | Silence the audit for a stand-in that is genuinely correct |
| `examples=False` | Don't require a locked examples file |

Contracts are also checked on every call when `SPECGUARD_RUNTIME=1` is set, and during pytest runs
in projects that use specguard. Otherwise the decorator calls straight through.

### Locked examples

Anyone, including an agent, can write a **draft** with `"sha256": null`. `specguard lock <ID>`:

1. shows each case next to what the current code returns
2. refuses to run without an interactive terminal
3. asks you to type the spec ID
4. records who approved it and a hash of the cases

If a case or the approver changes afterwards, the check fails. Drafts and missing files fail too.

## Using it with coding agents

`specguard init` sets up a project for agents:

- **Rules:** a short block in `CLAUDE.md` and `AGENTS.md` (read by Claude Code, Cursor, Copilot,
  Codex and others). It covers when to add a spec, how to write independent checks, the examples
  file format, and never touching approved examples.
- **Claude Code hooks** (`--claude-code`):
  - edits to `specs/locked/` are blocked
  - after each `.py` edit, `specguard check` runs and any problems go straight back to the agent
- **pytest plugin:** turns itself on in any project with `[tool.specguard]`. Each spec becomes a
  test, and contracts are checked during your normal tests. Turn it off with `--no-specguard`.
- **pre-commit** (`--precommit`) and **GitHub Actions** (`--ci`) are the backstop for every agent
  and every person.

`init` never overwrites your content. It edits marked blocks and merges settings, and running it
again changes nothing.

## Why it's designed this way

specguard grew out of a question: if AI writes the code, what should the language around it look
like? Building a new language was more work than it was worth, but several ideas survived scrutiny,
and each is a feature here:

- **Specs pay off because they can be audited, not because they're reliable.** A model writes
  confident, wrong contracts as easily as wrong code. The value is that a three-line contract is
  something a person can check and a 200-line implementation often isn't.
- **A check that shares the generator's context shares its blind spots.** Tests the agent writes
  for its own code agree with its misunderstanding. Hence examples that only a human can lock, and
  the rule against reusing the function's helpers inside checks.
- **Relational properties are useful but easy to game.** "Sorting twice equals sorting once" is
  satisfied by doing nothing. So specguard tests your properties against trivial implementations
  instead of trusting them.
- **One source for definition, several for validation.** The spec defines the behaviour. The
  fuzzer, the human-approved examples and the audit are separate checks against it.
- **Intent can't be verified by machine.** The best you can do is shrink what a person must
  personally vouch for, from thousands of lines of code down to a short spec and a few examples.

## Limits

- The pre-edit hook covers Claude Code's edit tools. A shell command can still change a locked
  file, though the hash check then fails.
- `specguard lock` refusing to run without a terminal is a speed bump, not real security. Review
  changes to `specs/locked/` like code.
- Fuzzing finds bugs; it doesn't prove their absence.
- Fit varies by kind of code:
  - **Best:** pure logic such as calculations, parsers, transforms, validation and business rules.
  - **Partial:** I/O-heavy code, which you check at mocked boundaries.
  - **Poor:** UI, concurrency and non-deterministic code.

## The experiment

`bench/` compares the same model on six small tasks, each scored by hidden tests the model never
sees:

- **A:** plain pytest examples.
- **B:** specguard, with the same examples locked and its JSON reports as feedback.

```bash
python bench/run.py --check-references           # sanity-check the tasks
pip install anthropic && ANTHROPIC_API_KEY=... python bench/run.py --runs 3 --rounds 4
```

Both scripts run code written by the model on your machine, so use a container or a throwaway VM.
First results are in [bench/RESULTS.md](bench/RESULTS.md). If you run it, please open an issue with
your results table.

## Roadmap

Ideas not built yet, in rough priority order (to be re-sorted by experiment results):

- **Hallucinated-API guard:** flag calls to functions that don't exist in the installed packages.
- **Context cards:** a compact interface summary of a module, for the agent's context.
- **Mutation-based spec strength:** measure how many deliberate bugs the spec catches.
- **Effect declarations:** no undeclared network, file or subprocess access.
- **Assumption ledger:** record assumptions in code so a person can review them.
- **Reference oracles:** compare a fast implementation against a slow, obviously correct one.
- **Behaviour snapshots:** a table of inputs and outputs for a person to approve.
- **Frozen regions:** flag edits to code an agent shouldn't touch.
- **An MCP server.**

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The most useful contributions right now are experiment
results, reports of false alarms, and new stand-ins for the audit.

```bash
git clone https://github.com/therealkeymonkey/specguard && cd specguard
pip install -e '.[dev]' && pytest
```

## License

MIT

# Experiment results

Six small tasks, each scored by hidden tests the model never saw. Two conditions:

- **A:** a pytest file of examples, with pytest output as feedback.
- **B:** specguard, with the same examples locked and `specguard check --json` as feedback.

Each condition got up to four feedback rounds. In B, weak-property warnings had to be fixed too.

The model was reached through agents told to make exactly one read (the prompt) and one write (the
reply) per round, so they couldn't see the hidden tests. Their tool calls were counted. Extra calls
were mostly attempts to use an unrelated scheduling tool, which were denied, plus one duplicate read
of the agent's own prompt. No agent read any other file. Token counts weren't available in this
setup. Driver: `bench/manual.py`.

## December 2026

| Model | Condition | Runs | Hidden tests passed | Tasks fully correct | Mean rounds |
|---|---|---|---|---|---|
| Opus 5.5 | A | 6 | 49/49 | 6/6 | 1.00 |
| Opus 5.5 | B | 6 | 49/49 | 6/6 | 1.17 |
| Haiku 5.5 | A | 18 | 147/147 | 18/18 | 1.00 |
| Haiku 5.5 | B | 18 | 147/147 | 18/18 | 2.17 |

### What it shows

- **No difference in correctness.** Every solution in both conditions passed every hidden test. Even
  the smaller model gets these tasks right from the intent and three examples, so the experiment
  can't show whether specguard prevents bugs. The tasks need to be harder.
- **specguard costs rounds.** With Haiku it averaged 2.17 rounds against 1.00. Almost all the extra
  rounds were spent fixing the spec, not the code. Of the 26 findings sent back:
  - 18 were weak-property warnings. Haiku often wrote checks like `f(x) == f(x)`, or properties a
    constant would satisfy, and the audit caught every one.
  - 6 were setup errors: `@requires` too strict for generated inputs (3 cases), or decorators
    missing or commented out (3 cases).
  - 2 were failing checks: a tolerance too tight for large amounts, and one genuine edge case in the
    rate limiter, where a tiny window rounds `now - window` back to `now`. The hidden tests didn't
    cover that edge case.
- **The audit works as designed.** It flagged every weak property set, and the models' fixes
  (coverage checks, boundary properties) were real improvements.

### Changes this suggests

- **Experiment:** harder tasks, where the intent hides traps the examples don't show, so plain tests
  actually miss bugs.
- **Library:** the most common setup failure is `@requires` rejecting too many generated inputs. A
  clearer hint, or deriving input ranges from simple `@requires` bounds, would remove a whole class
  of wasted rounds.

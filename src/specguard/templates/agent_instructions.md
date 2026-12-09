<!-- specguard:start -->
## Specs and checks (specguard)

This project uses `specguard` to check AI-written code. Follow these rules:

- Every public function with real logic gets `@spec("AREA-NNN", intent="...")`. Write the intent as one
  or two plain sentences saying what the function must do, including thresholds and edge cases.
- Add `@requires(...)` for which inputs are valid, and at least one `@ensures(...)` or `@prop(...)`
  that relates outputs to inputs. Prefer properties you can state without knowing the answer, like
  "scales linearly with price" or "output is a permutation of the input".
- Keep checks independent of the code they check: don't call the function's own helpers, regexes
  or constants from `@ensures`/`@prop`. A check that repeats the implementation's logic shares its bugs.
- If the intent names thresholds, declare them: `@spec(..., boundaries={"qty": [100, 500]})`.
- Other `@spec` options:
  - `strategies={"n": st.integers(1, 100)}` (Hypothesis strategies) controls the generated inputs
    when type hints aren't enough. If you import `hypothesis` directly, add it to the project's dependencies.
  - `raises=(ValueError,)` declares exceptions the function may raise for valid inputs.
- After changing code, run `specguard check --json` and fix every error before moving on.
  A `degenerate` warning means a trivial implementation (identity, constant, ...) would also pass
  your properties. Strengthen them instead of ignoring it.
- Example cases live in `$locked_dir/<SPEC-ID>.json`. **Never edit approved files there.**
  For a new spec, write a draft and ask the user to review it and run `specguard lock <SPEC-ID>`:

  ```json
  {"spec": "PRICE-001",
   "cases": [{"args": [100, 2.0], "expected": 200.0, "note": "no discount at exactly 100"},
             {"args": [-1, 2.0], "raises": "ValueError"}],
   "approved_by": null, "approved_at": null, "sha256": null}
  ```

  Each case has `args` (a list), optional `kwargs`, and exactly one of `expected` or `raises`
  (an exception class name). Until a human locks the file, `check` reports it as a draft.
  That error is expected, and you can't fix it yourself.
  If an approved case looks wrong, stop and explain why. Don't change the case, and don't change
  the code to work around it.
- Never run `specguard lock` yourself, and never write `approved_by`, `approved_at` or `sha256`
  in a locked file or compute its hash by any other means, even to "simulate" approval for a test.
  Approval only counts when a person gives it.

Example:

```python
@spec("PRICE-001", intent="Order total: qty x price, 10% off when qty is over 100.",
      boundaries={"qty": [100]})
@requires(lambda qty, price: qty >= 0 and price >= 0)
@ensures(lambda result, qty, price: 0 <= result <= qty * price + 1e-9)
@prop(lambda f, qty, price: math.isclose(f(qty, 2 * price), 2 * f(qty, price)))
def total(qty: int, price: float) -> float: ...
```
<!-- specguard:end -->

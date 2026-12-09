<!-- specguard:start -->
## Specs and checks (specguard)

This project uses `specguard` to check AI-written code. Follow these rules:

- Every public function with real logic gets `@spec("AREA-NNN", intent="...")`. Write the intent as one
  or two plain sentences saying what the function must do, including thresholds and edge cases.
- Add `@requires(...)` for which inputs are valid, and at least one `@ensures(...)` or `@prop(...)`
  that relates outputs to inputs. Prefer properties you can state without knowing the answer, like
  "scales linearly with price" or "output is a permutation of the input".
- If the intent names thresholds, declare them: `@spec(..., boundaries={"qty": [100, 500]})`.
- After changing code, run `specguard check --json` and fix every error before moving on.
  A `degenerate` warning means a trivial implementation (identity, constant, ...) would also pass
  your properties. Strengthen them instead of ignoring it.
- Example cases live in `$locked_dir/<SPEC-ID>.json`. **Never edit approved files there.**
  For a new spec, write a draft with a few cases and `"sha256": null`, then ask the user to review it
  and run `specguard lock <SPEC-ID>`. If an approved case looks wrong, stop and explain why.
  Don't change the case, and don't change the code to work around it.
- Never run `specguard lock` yourself.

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

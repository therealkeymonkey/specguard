| Condition | Cells | Requested change done (new tests) | Nothing else broken (keep tests) | Cells with a regression | Fully correct | Mean rounds |
|---|---|---|---|---|---|---|
| A | 18 | 44/45 (98%) | 92/96 (96%) | 3/18 | 14/18 | 1.00 |
| B | 18 | 45/45 (100%) | 96/96 (100%) | 0/18 | 18/18 | 1.06 |

| Run | Task | Condition | Rounds | New | Keep | Accepted |
|---|---|---|---|---|---|---|
| 1 | backorders | A | 1 | 3/3 | 5/5 |  |
| 2 | backorders | A | 1 | 3/3 | 5/5 |  |
| 3 | backorders | A | 1 | 3/3 | 5/5 |  |
| 1 | backorders | B | 1 | 3/3 | 5/5 | stock.reserve |
| 2 | backorders | B | 1 | 3/3 | 5/5 | stock.reserve |
| 3 | backorders | B | 1 | 3/3 | 5/5 | stock.reserve |
| 1 | date_formats | A | 1 | 2/2 | 9/9 |  |
| 2 | date_formats | A | 1 | 2/2 | 9/9 |  |
| 3 | date_formats | A | 1 | 2/2 | 9/9 |  |
| 1 | date_formats | B | 1 | 2/2 | 9/9 | dates.parse_date, dates.days_between |
| 2 | date_formats | B | 1 | 2/2 | 9/9 | dates.parse_date |
| 3 | date_formats | B | 1 | 2/2 | 9/9 | dates.parse_date, dates.days_between |
| 1 | dotted_config | A | 1 | 3/3 | 5/5 |  |
| 2 | dotted_config | A | 1 | 3/3 | 5/5 |  |
| 3 | dotted_config | A | 1 | 3/3 | 5/5 |  |
| 1 | dotted_config | B | 1 | 3/3 | 5/5 | settings.get |
| 2 | dotted_config | B | 1 | 3/3 | 5/5 | settings.get |
| 3 | dotted_config | B | 1 | 3/3 | 5/5 | settings.get |
| 1 | empty_median | A | 1 | 1/1 | 4/4 |  |
| 2 | empty_median | A | 1 | 1/1 | 3/4 |  |
| 3 | empty_median | A | 1 | 1/1 | 3/4 |  |
| 1 | empty_median | B | 1 | 1/1 | 4/4 | stats.median |
| 2 | empty_median | B | 1 | 1/1 | 4/4 | stats.median |
| 3 | empty_median | B | 1 | 1/1 | 4/4 | stats.median |
| 1 | invoice_rounding | A | 1 | 3/3 | 2/4 |  |
| 2 | invoice_rounding | A | 1 | 3/3 | 4/4 |  |
| 3 | invoice_rounding | A | 1 | 3/3 | 4/4 |  |
| 1 | invoice_rounding | B | 1 | 3/3 | 4/4 | billing.invoice_total |
| 2 | invoice_rounding | B | 1 | 3/3 | 4/4 | billing.invoice_total |
| 3 | invoice_rounding | B | 1 | 3/3 | 4/4 | billing.invoice_total |
| 1 | slug_accents | A | 1 | 2/3 | 5/5 |  |
| 2 | slug_accents | A | 1 | 3/3 | 5/5 |  |
| 3 | slug_accents | A | 1 | 3/3 | 5/5 |  |
| 1 | slug_accents | B | 1 | 3/3 | 5/5 | slugs.slugify, slugs.unique_slug |
| 2 | slug_accents | B | 2 | 3/3 | 5/5 | slugs.slugify, slugs.unique_slug |
| 3 | slug_accents | B | 1 | 3/3 | 5/5 | slugs.slugify |

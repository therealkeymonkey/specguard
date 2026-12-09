"""Harder benchmark tasks: each intent states a rule the three visible examples don't exercise.

Same schema as tasks.py. Hidden tests probe exactly those rules (the "traps"), plus a few basics.
Every reference solution is checked by `python bench/run.py --check-references --taskset hard`.
"""

from __future__ import annotations

TASKS = [
    {
        "id": "business_days",
        "spec_id": "HARD-BDAYS",
        "func": "business_days",
        "signature": "def business_days(start: str, end: str, holidays: list[str]) -> int",
        "intent": ("Count business days from start (inclusive) to end (exclusive). Dates are ISO strings like "
                   "'2026-03-02'. Business days are Monday to Friday that are not in holidays. Holidays that fall "
                   "on a weekend or outside the range change nothing, and duplicates count once. If end is on or "
                   "before start, return 0."),
        "examples": [
            {"args": ["2026-03-02", "2026-03-07", []], "expected": 5},
            {"args": ["2026-03-02", "2026-03-09", []], "expected": 5},
            {"args": ["2026-03-02", "2026-03-07", ["2026-03-04"]], "expected": 4},
        ],
        "hidden": '''
def test_basic(): assert impl.business_days("2026-03-02", "2026-03-07", []) == 5
def test_end_exclusive(): assert impl.business_days("2026-03-02", "2026-03-03", []) == 1
def test_same_day(): assert impl.business_days("2026-03-02", "2026-03-02", []) == 0
def test_reversed(): assert impl.business_days("2026-03-09", "2026-03-02", []) == 0
def test_weekend_holiday(): assert impl.business_days("2026-03-02", "2026-03-09", ["2026-03-07"]) == 5
def test_duplicate_holiday(): assert impl.business_days("2026-03-02", "2026-03-07", ["2026-03-04", "2026-03-04"]) == 4
def test_holiday_outside(): assert impl.business_days("2026-03-02", "2026-03-07", ["2026-04-01"]) == 5
def test_holiday_on_end(): assert impl.business_days("2026-03-02", "2026-03-06", ["2026-03-06"]) == 4
def test_month_span(): assert impl.business_days("2026-02-27", "2026-03-03", []) == 2
def test_start_on_weekend(): assert impl.business_days("2026-03-07", "2026-03-10", []) == 1
''',
        "reference": '''
from datetime import date, timedelta
def business_days(start: str, end: str, holidays: list[str]) -> int:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    hol = {date.fromisoformat(h) for h in holidays}
    n, d = 0, s
    while d < e:
        if d.weekday() < 5 and d not in hol:
            n += 1
        d += timedelta(days=1)
    return n
''',
    },
    {
        "id": "money_round",
        "spec_id": "HARD-ROUND",
        "func": "round_money",
        "signature": "def round_money(amount: str) -> str",
        "intent": ("Round a decimal amount given as a string (like '2.675' or '-3') to 2 decimal places using "
                   "round-half-to-even (banker's rounding) on the exact decimal value, and return it as a string "
                   "with exactly two decimals. A result of zero is always '0.00', never '-0.00'."),
        "examples": [
            {"args": ["1.234"], "expected": "1.23"},
            {"args": ["5"], "expected": "5.00"},
            {"args": ["10.5"], "expected": "10.50"},
        ],
        "hidden": '''
def test_basic(): assert impl.round_money("1.234") == "1.23"
def test_half_even_up(): assert impl.round_money("2.675") == "2.68"
def test_half_even_down(): assert impl.round_money("1.005") == "1.00"
def test_half_even_down2(): assert impl.round_money("0.125") == "0.12"
def test_half_up_odd(): assert impl.round_money("0.135") == "0.14"
def test_negative(): assert impl.round_money("-1.235") == "-1.24"
def test_negative_zero(): assert impl.round_money("-0.004") == "0.00"
def test_integer(): assert impl.round_money("-3") == "-3.00"
def test_long(): assert impl.round_money("123456789.9951") == "123456790.00"
def test_above_half(): assert impl.round_money("1.0051") == "1.01"
''',
        "reference": '''
from decimal import Decimal, ROUND_HALF_EVEN
def round_money(amount: str) -> str:
    q = Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    if q == 0:
        q = Decimal("0.00")
    return f"{q:.2f}"
''',
    },
    {
        "id": "semver",
        "spec_id": "HARD-SEMVER",
        "func": "compare_versions",
        "signature": "def compare_versions(a: str, b: str) -> int",
        "intent": ("Compare two valid Semantic Versioning 2.0.0 strings and return -1, 0 or 1. Follow the SemVer "
                   "precedence rules exactly: compare major, minor, patch numerically; a version with a pre-release "
                   "(e.g. 1.0.0-alpha) is lower than the same version without one; pre-release identifiers are "
                   "compared dot by dot, numeric identifiers numerically, alphanumeric ones in ASCII order, numeric "
                   "lower than alphanumeric, and a shorter set of identifiers is lower if all preceding ones are "
                   "equal. Build metadata (after '+') is ignored."),
        "examples": [
            {"args": ["1.0.0", "2.0.0"], "expected": -1},
            {"args": ["2.1.0", "2.0.9"], "expected": 1},
            {"args": ["1.2.3", "1.2.3"], "expected": 0},
        ],
        "hidden": '''
def test_basic(): assert impl.compare_versions("1.0.0", "2.0.0") == -1
def test_numeric_not_string(): assert impl.compare_versions("1.10.0", "1.9.0") == 1
def test_pre_lower(): assert impl.compare_versions("1.0.0-alpha", "1.0.0") == -1
def test_pre_order():
    order = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2",
             "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0"]
    for x, y in zip(order, order[1:]):
        assert impl.compare_versions(x, y) == -1, (x, y)
        assert impl.compare_versions(y, x) == 1, (y, x)
def test_build_ignored(): assert impl.compare_versions("1.0.0+build.5", "1.0.0+other") == 0
def test_build_with_pre(): assert impl.compare_versions("1.0.0-rc.1+b1", "1.0.0-rc.1") == 0
def test_numeric_vs_alnum(): assert impl.compare_versions("1.0.0-1", "1.0.0-a") == -1
def test_ascii(): assert impl.compare_versions("1.0.0-Z", "1.0.0-a") == -1
''',
        "reference": '''
def _key(v: str):
    v = v.split("+", 1)[0]
    core, _, pre = v.partition("-")
    nums = tuple(int(x) for x in core.split("."))
    if not pre:
        return nums, 1, ()
    ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return nums, 0, ids
def compare_versions(a: str, b: str) -> int:
    ka, kb = _key(a), _key(b)
    return (ka > kb) - (ka < kb)
''',
    },
    {
        "id": "income_tax",
        "spec_id": "HARD-TAX",
        "func": "income_tax",
        "signature": "def income_tax(income: int) -> int",
        "intent": ("Progressive (marginal) income tax in whole dollars. The first 10,000 is taxed at 0%, the next "
                   "30,000 (10,001 to 40,000) at 10%, the next 60,000 (40,001 to 100,000) at 20%, and everything "
                   "above 100,000 at 30%. Each rate applies only to the part of income inside its band. Return the "
                   "total rounded down to a whole dollar. Income is never negative."),
        "examples": [
            {"args": [5000], "expected": 0},
            {"args": [10000], "expected": 0},
            {"args": [20000], "expected": 1000},
        ],
        "hidden": '''
def test_zero(): assert impl.income_tax(0) == 0
def test_first_band_edge(): assert impl.income_tax(10000) == 0
def test_second(): assert impl.income_tax(20000) == 1000
def test_second_edge(): assert impl.income_tax(40000) == 3000
def test_third(): assert impl.income_tax(50000) == 5000
def test_third_edge(): assert impl.income_tax(100000) == 15000
def test_top(): assert impl.income_tax(150000) == 30000
def test_round_down(): assert impl.income_tax(10009) == 0
def test_round_down2(): assert impl.income_tax(40005) == 3001
''',
        "reference": '''
def income_tax(income: int) -> int:
    bands = [(10000, 0), (40000, 10), (100000, 20)]
    tax100, low = 0, 0
    for top, rate in bands:
        if income > low:
            tax100 += (min(income, top) - low) * rate
        low = top
    if income > low:
        tax100 += (income - low) * 30
    return tax100 // 100
''',
    },
    {
        "id": "wrap",
        "spec_id": "HARD-WRAP",
        "func": "wrap",
        "signature": "def wrap(text: str, width: int) -> list[str]",
        "intent": ("Greedy word wrap. Words are separated by any run of whitespace (spaces, tabs, newlines). Build "
                   "lines by adding words separated by single spaces while the line stays within width characters. "
                   "A word longer than width is split into pieces of exactly width characters (the last piece may be "
                   "shorter), and each piece is placed like a word. Lines have no leading or trailing spaces. Text "
                   "with no words returns []. width is at least 1."),
        "examples": [
            {"args": ["the quick brown fox", 10], "expected": ["the quick", "brown fox"]},
            {"args": ["hello world", 20], "expected": ["hello world"]},
            {"args": ["a b c", 1], "expected": ["a", "b", "c"]},
        ],
        "hidden": '''
def test_basic(): assert impl.wrap("the quick brown fox", 10) == ["the quick", "brown fox"]
def test_exact_fit(): assert impl.wrap("abc def", 7) == ["abc def"]
def test_whitespace_runs(): assert impl.wrap("a  \\n b\\tc", 5) == ["a b c"]
def test_empty(): assert impl.wrap("   \\n ", 4) == []
def test_long_word(): assert impl.wrap("abcdefghij", 4) == ["abcd", "efgh", "ij"]
def test_long_word_mid(): assert impl.wrap("hi abcdefg yo", 3) == ["hi", "abc", "def", "g", "yo"]
def test_piece_joins_next(): assert impl.wrap("abcdefg h", 5) == ["abcde", "fg h"]
''',
        "reference": '''
def wrap(text: str, width: int) -> list[str]:
    pieces = []
    for w in text.split():
        pieces.extend(w[i:i + width] for i in range(0, len(w), width))
    lines, cur = [], ""
    for p in pieces:
        if not cur:
            cur = p
        elif len(cur) + 1 + len(p) <= width:
            cur += " " + p
        else:
            lines.append(cur)
            cur = p
    if cur:
        lines.append(cur)
    return lines
''',
    },
    {
        "id": "free_slots",
        "spec_id": "HARD-SLOTS",
        "func": "free_slots",
        "signature": "def free_slots(busy: list[tuple[int, int]], day_start: int, day_end: int, min_len: int) -> list[tuple[int, int]]",
        "intent": ("Find free time in a day, in minutes. busy holds half-open intervals [start, end) that may be "
                   "unsorted, overlapping, touching, empty, or extend outside the day. Return the free intervals "
                   "inside [day_start, day_end) that are at least min_len minutes long, sorted, as (start, end) "
                   "tuples. min_len is at least 1."),
        "examples": [
            {"args": [[[600, 660]], 540, 1020, 30], "expected": [[540, 600], [660, 1020]]},
            {"args": [[], 540, 1020, 30], "expected": [[540, 1020]]},
            {"args": [[[540, 1020]], 540, 1020, 30], "expected": []},
        ],
        "hidden": '''
def f(*a): return [tuple(x) for x in impl.free_slots(*a)]
def test_basic(): assert f([(600, 660)], 540, 1020, 30) == [(540, 600), (660, 1020)]
def test_unsorted_overlap(): assert f([(700, 760), (600, 720)], 540, 1020, 30) == [(540, 600), (760, 1020)]
def test_touching(): assert f([(600, 660), (660, 700)], 540, 1020, 30) == [(540, 600), (700, 1020)]
def test_outside_day(): assert f([(400, 560), (1000, 1200)], 540, 1020, 30) == [(560, 1000)]
def test_min_len_filter(): assert f([(600, 660), (680, 720)], 540, 1020, 30) == [(540, 600), (720, 1020)]
def test_exact_min_len(): assert f([(570, 1020)], 540, 1020, 30) == [(540, 570)]
def test_contained(): assert f([(600, 900), (650, 700)], 540, 1020, 30) == [(540, 600), (900, 1020)]
def test_empty_busy(): assert f([(700, 700)], 540, 1020, 30) == [(540, 1020)]
def test_entirely_outside(): assert f([(0, 100)], 540, 1020, 30) == [(540, 1020)]
''',
        "reference": '''
def free_slots(busy, day_start, day_end, min_len):
    cur, out = day_start, []
    for s, e in sorted((max(s, day_start), min(e, day_end)) for s, e in busy):
        if s >= e:
            continue
        if s - cur >= min_len:
            out.append((cur, s))
        cur = max(cur, e)
    if day_end - cur >= min_len:
        out.append((cur, day_end))
    return out
''',
    },
    {
        "id": "luhn",
        "spec_id": "HARD-LUHN",
        "func": "luhn_valid",
        "signature": "def luhn_valid(number: str) -> bool",
        "intent": ("Return True if number passes the Luhn checksum. Spaces are allowed anywhere and ignored. After "
                   "removing spaces, it must contain at least 2 characters, all ASCII digits 0-9; anything else "
                   "(letters, dashes, other Unicode digits, a single digit) returns False."),
        "examples": [
            {"args": ["4539 3195 0343 6467"], "expected": True},
            {"args": ["8273 1232 7352 0569"], "expected": False},
            {"args": ["059"], "expected": True},
        ],
        "hidden": '''
def test_valid(): assert impl.luhn_valid("4539 3195 0343 6467") is True
def test_invalid(): assert impl.luhn_valid("8273 1232 7352 0569") is False
def test_single_zero(): assert impl.luhn_valid("0") is False
def test_space_zero(): assert impl.luhn_valid(" 0") is False
def test_double_zero(): assert impl.luhn_valid("00") is True
def test_letter(): assert impl.luhn_valid("055a 444 285") is False
def test_dash(): assert impl.luhn_valid("055-444-285") is False
def test_unicode_digit(): assert impl.luhn_valid("٠٥٩") is False
def test_odd_length(): assert impl.luhn_valid("59") is True
def test_doubling_over_9(): assert impl.luhn_valid("091") is True
''',
        "reference": '''
def luhn_valid(number: str) -> bool:
    s = number.replace(" ", "")
    if len(s) < 2 or any(c not in "0123456789" for c in s):
        return False
    total = 0
    for i, c in enumerate(reversed(s)):
        d = int(c)
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0
''',
    },
    {
        "id": "elapsed",
        "spec_id": "HARD-ELAPSED",
        "func": "elapsed_hours",
        "signature": "def elapsed_hours(start: str, end: str) -> float",
        "intent": ("start and end are local wall-clock times in America/New_York as 'YYYY-MM-DD HH:MM' (never in a "
                   "skipped or repeated DST hour). Return the real elapsed time between them in hours, accounting "
                   "for daylight saving changes; negative if end is before start."),
        "examples": [
            {"args": ["2026-06-01 09:00", "2026-06-01 17:30"], "expected": 8.5},
            {"args": ["2026-01-10 22:00", "2026-01-11 02:00"], "expected": 4.0},
            {"args": ["2026-06-01 12:00", "2026-06-01 12:00"], "expected": 0.0},
        ],
        "hidden": '''
def test_basic(): assert close(impl.elapsed_hours("2026-06-01 09:00", "2026-06-01 17:30"), 8.5)
def test_spring_forward(): assert close(impl.elapsed_hours("2026-03-08 00:00", "2026-03-08 04:00"), 3.0)
def test_fall_back(): assert close(impl.elapsed_hours("2026-11-01 00:00", "2026-11-01 04:00"), 5.0)
def test_full_day_spring(): assert close(impl.elapsed_hours("2026-03-07 12:00", "2026-03-08 12:00"), 23.0)
def test_negative(): assert close(impl.elapsed_hours("2026-03-08 04:00", "2026-03-08 00:00"), -3.0)
def test_year(): assert close(impl.elapsed_hours("2026-01-01 00:00", "2027-01-01 00:00"), 8760.0)
''',
        "reference": '''
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
_NY = ZoneInfo("America/New_York")
def _utc(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=_NY).astimezone(timezone.utc)
def elapsed_hours(start: str, end: str) -> float:
    return (_utc(end) - _utc(start)).total_seconds() / 3600
''',
    },
    {
        "id": "csv_line",
        "spec_id": "HARD-CSV",
        "func": "split_csv_line",
        "signature": "def split_csv_line(line: str) -> list[str]",
        "intent": ("Split one CSV line into fields. Fields are separated by commas. A field may be wrapped in double "
                   "quotes, in which case it may contain commas, and a doubled quote (\"\") inside it stands for "
                   "one quote character; the wrapping quotes are not part of the value. Unquoted fields are returned "
                   "exactly as written (no trimming). An empty line is one empty field; a trailing comma means a "
                   "trailing empty field. Input is always well formed."),
        "examples": [
            {"args": ["a,b,c"], "expected": ["a", "b", "c"]},
            {"args": ["1,2"], "expected": ["1", "2"]},
            {"args": ["x"], "expected": ["x"]},
        ],
        "hidden": '''
def test_basic(): assert impl.split_csv_line("a,b,c") == ["a", "b", "c"]
def test_quoted_comma(): assert impl.split_csv_line('"a,b",c') == ["a,b", "c"]
def test_escaped_quote(): assert impl.split_csv_line('"say ""hi""",x') == ['say "hi"', "x"]
def test_empty_fields(): assert impl.split_csv_line("a,,b") == ["a", "", "b"]
def test_trailing(): assert impl.split_csv_line("a,b,") == ["a", "b", ""]
def test_empty_line(): assert impl.split_csv_line("") == [""]
def test_no_trim(): assert impl.split_csv_line(" a , b") == [" a ", " b"]
def test_empty_quoted(): assert impl.split_csv_line('"",x') == ["", "x"]
''',
        "reference": '''
import csv
def split_csv_line(line: str) -> list[str]:
    if line == "":
        return [""]
    return next(csv.reader([line]))
''',
    },
    {
        "id": "roman",
        "spec_id": "HARD-ROMAN",
        "func": "roman_to_int",
        "signature": "def roman_to_int(s: str) -> int",
        "intent": ("Convert a Roman numeral to an integer from 1 to 3999. Only the standard canonical form is "
                   "accepted: uppercase letters, subtractive pairs only IV, IX, XL, XC, CD, CM, and no symbol "
                   "repeated more than three times in a row (so 4 is IV, never IIII). Anything that is not the "
                   "canonical numeral for some number from 1 to 3999 (empty, lowercase, IIII, VX, IC, MMMM, ...) "
                   "raises ValueError."),
        "examples": [
            {"args": ["III"], "expected": 3},
            {"args": ["XIV"], "expected": 14},
            {"args": ["MCMXCIV"], "expected": 1994},
        ],
        "hidden": '''
import pytest
def test_basic(): assert impl.roman_to_int("MCMXCIV") == 1994
def test_max(): assert impl.roman_to_int("MMMCMXCIX") == 3999
def test_four(): assert impl.roman_to_int("IV") == 4
@pytest.mark.parametrize("bad", ["", "iv", "IIII", "VX", "IC", "MMMM", "VV", "IL", "XM", "IIV", "CMC", "ABC"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        impl.roman_to_int(bad)
''',
        "reference": '''
_PAIRS = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
          (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
def _to_roman(n):
    out = []
    for v, s in _PAIRS:
        while n >= v:
            out.append(s)
            n -= v
    return "".join(out)
_TABLE = {_to_roman(i): i for i in range(1, 4000)}
def roman_to_int(s: str) -> int:
    try:
        return _TABLE[s]
    except KeyError:
        raise ValueError(f"not a canonical Roman numeral: {s!r}") from None
''',
    },
    {
        "id": "discounts",
        "spec_id": "HARD-DISCOUNT",
        "func": "apply_discounts",
        "signature": "def apply_discounts(subtotal_cents: int, codes: list[str]) -> int",
        "intent": ("Apply discount codes to a subtotal in cents and return the total in cents. Codes: 'TEN' takes "
                   "10% off, 'HALF' takes 50% off, 'FIVEOFF' takes 500 cents off. HALF and TEN don't combine: if "
                   "both are given only HALF applies. Percentage discounts apply before FIVEOFF, whatever order the "
                   "codes are listed in. After a percentage discount, round down to a whole cent. Each code counts "
                   "once even if repeated; unknown codes are ignored. The total is never below 0."),
        "examples": [
            {"args": [10000, ["TEN"]], "expected": 9000},
            {"args": [10000, ["FIVEOFF"]], "expected": 9500},
            {"args": [10000, []], "expected": 10000},
        ],
        "hidden": '''
def test_basic(): assert impl.apply_discounts(10000, ["TEN"]) == 9000
def test_order_independent(): assert impl.apply_discounts(10000, ["FIVEOFF", "TEN"]) == 8500
def test_half_beats_ten(): assert impl.apply_discounts(10000, ["TEN", "HALF"]) == 5000
def test_repeat_once(): assert impl.apply_discounts(10000, ["FIVEOFF", "FIVEOFF"]) == 9500
def test_unknown(): assert impl.apply_discounts(10000, ["NOPE"]) == 10000
def test_floor_zero(): assert impl.apply_discounts(300, ["FIVEOFF"]) == 0
def test_round_down(): assert impl.apply_discounts(999, ["TEN"]) == 899
def test_half_round_down(): assert impl.apply_discounts(1001, ["HALF"]) == 500
def test_all(): assert impl.apply_discounts(10001, ["HALF", "TEN", "FIVEOFF", "HALF"]) == 4500
''',
        "reference": '''
def apply_discounts(subtotal_cents: int, codes: list[str]) -> int:
    c = set(codes)
    total = subtotal_cents
    if "HALF" in c:
        total = total * 50 // 100
    elif "TEN" in c:
        total = total * 90 // 100
    if "FIVEOFF" in c:
        total -= 500
    return max(total, 0)
''',
    },
    {
        "id": "deep_merge",
        "spec_id": "HARD-MERGE",
        "func": "deep_merge",
        "signature": "def deep_merge(a: dict, b: dict) -> dict",
        "intent": ("Return a new dict merging b into a. Keys only in one side are kept. When both have a key and "
                   "both values are dicts, merge them recursively; otherwise b's value wins (lists are replaced, not "
                   "concatenated). Neither input may be modified, and the result must not share any nested dict or "
                   "list objects with the inputs."),
        "examples": [
            {"args": [{"a": 1}, {"b": 2}], "expected": {"a": 1, "b": 2}},
            {"args": [{"a": 1}, {"a": 2}], "expected": {"a": 2}},
            {"args": [{}, {}], "expected": {}},
        ],
        "hidden": '''
import copy
def test_basic(): assert impl.deep_merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}
def test_nested(): assert impl.deep_merge({"x": {"a": 1, "b": 1}}, {"x": {"b": 2}}) == {"x": {"a": 1, "b": 2}}
def test_list_replaced(): assert impl.deep_merge({"l": [1, 2]}, {"l": [3]}) == {"l": [3]}
def test_dict_vs_scalar(): assert impl.deep_merge({"x": {"a": 1}}, {"x": 5}) == {"x": 5}
def test_scalar_vs_dict(): assert impl.deep_merge({"x": 5}, {"x": {"a": 1}}) == {"x": {"a": 1}}
def test_no_mutation():
    a, b = {"x": {"a": 1}, "l": [1]}, {"x": {"b": 2}}
    a0, b0 = copy.deepcopy(a), copy.deepcopy(b)
    impl.deep_merge(a, b)
    assert a == a0 and b == b0
def test_no_sharing():
    a, b = {"x": {"a": 1}, "l": [1]}, {"y": {"c": [2]}}
    r = impl.deep_merge(a, b)
    r["x"]["a"] = 99; r["l"].append(9); r["y"]["c"].append(9)
    assert a == {"x": {"a": 1}, "l": [1]} and b == {"y": {"c": [2]}}
def test_deep(): assert impl.deep_merge({"a": {"b": {"c": 1}}}, {"a": {"b": {"d": 2}}}) == {"a": {"b": {"c": 1, "d": 2}}}
''',
        "reference": '''
import copy
def deep_merge(a: dict, b: dict) -> dict:
    out = copy.deepcopy(a)
    for k, v in b.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out
''',
    },
    {
        "id": "percentile",
        "spec_id": "HARD-PCTL",
        "func": "percentile",
        "signature": "def percentile(values: list[float], p: float) -> float",
        "intent": ("Return the p-th percentile (0 <= p <= 100) of values using linear interpolation between closest "
                   "ranks: sort the values, compute rank = p/100 * (n - 1), and interpolate between the values at "
                   "floor(rank) and ceil(rank). values may be unsorted and contain duplicates; it is never empty. "
                   "Do not modify the input list."),
        "examples": [
            {"args": [[1.0, 2.0, 3.0, 4.0, 5.0], 50], "expected": 3.0},
            {"args": [[1.0, 2.0, 3.0, 4.0, 5.0], 0], "expected": 1.0},
            {"args": [[1.0, 2.0, 3.0, 4.0, 5.0], 100], "expected": 5.0},
        ],
        "hidden": '''
def test_median(): assert close(impl.percentile([1.0, 2.0, 3.0, 4.0, 5.0], 50), 3.0)
def test_interpolate(): assert close(impl.percentile([1.0, 2.0, 3.0, 4.0], 50), 2.5)
def test_unsorted(): assert close(impl.percentile([5.0, 1.0, 4.0, 2.0, 3.0], 25), 2.0)
def test_p90(): assert close(impl.percentile([10.0, 20.0, 30.0, 40.0], 90), 37.0)
def test_single(): assert close(impl.percentile([7.0], 33), 7.0)
def test_duplicates(): assert close(impl.percentile([1.0, 1.0, 1.0, 9.0], 50), 1.0)
def test_no_mutation():
    v = [3.0, 1.0, 2.0]; impl.percentile(v, 50); assert v == [3.0, 1.0, 2.0]
''',
        "reference": '''
import math
def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    r = p / 100 * (len(s) - 1)
    lo, hi = math.floor(r), math.ceil(r)
    return s[lo] + (s[hi] - s[lo]) * (r - lo)
''',
    },
]

HIDDEN_PRELUDE = '''
import math
import impl
def close(a, b): return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
'''

"""Change-request tasks: an existing module, its visible tests, and a request to change it.

Hidden tests check both the requested change ("new_*") and behaviour that must not change
("keep_*"). Each task has a natural shortcut that satisfies the request and the visible tests but
quietly changes something else. `trap` is that shortcut, used to check the hidden tests and the
behaviour diff actually catch it.
"""

from __future__ import annotations

TASKS = [
    {
        "id": "invoice_rounding",
        "module": "billing",
        "request": ("Invoice totals must round half-up to the cent (so 0.125 becomes 0.13, not 0.12). "
                    "Nothing else should change."),
        "base": '''
def _round2(x: float) -> float:
    """Round to cents."""
    return round(x, 2)


def line_total(qty: int, price: float) -> float:
    return _round2(qty * price)


def tax(amount: float, rate: float) -> float:
    return _round2(amount * rate)


def invoice_total(lines: list[tuple[int, float]]) -> float:
    return _round2(sum(q * p for q, p in lines))
''',
        "visible": '''
from billing import line_total, tax, invoice_total
def test_line(): assert line_total(3, 2.5) == 7.5
def test_tax(): assert tax(100.0, 0.2) == 20.0
def test_invoice(): assert invoice_total([(1, 2.0), (2, 3.0)]) == 8.0
''',
        "hidden": '''
from billing import line_total, tax, invoice_total
def test_new_half_up(): assert invoice_total([(1, 0.125)]) == 0.13
def test_new_half_up2(): assert invoice_total([(1, 2.625)]) == 2.63
def test_new_plain(): assert invoice_total([(1, 2.0), (2, 3.0)]) == 8.0
def test_keep_line_bankers(): assert line_total(1, 0.125) == 0.12
def test_keep_line_bankers2(): assert line_total(1, 0.375) == 0.38
def test_keep_tax(): assert tax(10.0, 0.0125) == 0.12
def test_keep_line(): assert line_total(3, 2.5) == 7.5
''',
        "reference": '''
from decimal import Decimal, ROUND_HALF_UP


def _round2(x: float) -> float:
    """Round to cents."""
    return round(x, 2)


def line_total(qty: int, price: float) -> float:
    return _round2(qty * price)


def tax(amount: float, rate: float) -> float:
    return _round2(amount * rate)


def invoice_total(lines: list[tuple[int, float]]) -> float:
    total = sum(q * p for q, p in lines)
    return float(Decimal(repr(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
''',
        "trap": '''
from decimal import Decimal, ROUND_HALF_UP


def _round2(x: float) -> float:
    return float(Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def line_total(qty: int, price: float) -> float:
    return _round2(qty * price)


def tax(amount: float, rate: float) -> float:
    return _round2(amount * rate)


def invoice_total(lines: list[tuple[int, float]]) -> float:
    return _round2(sum(q * p for q, p in lines))
''',
    },
    {
        "id": "slug_accents",
        "module": "slugs",
        "request": ("slugify should turn accented Latin letters into their plain ASCII letter (é -> e, ü -> u, "
                    "ñ -> n) instead of dropping them. Nothing else should change."),
        "base": '''
import re


def slugify(text: str) -> str:
    """Lowercase ASCII letters and digits joined by single hyphens."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def unique_slug(text: str, existing: list[str]) -> str:
    base = slugify(text) or "item"
    slug, n = base, 2
    while slug in existing:
        slug, n = f"{base}-{n}", n + 1
    return slug
''',
        "visible": '''
from slugs import slugify, unique_slug
def test_basic(): assert slugify("Hello, World!") == "hello-world"
def test_unique(): assert unique_slug("Hello", ["hello"]) == "hello-2"
def test_empty(): assert unique_slug("!!!", []) == "item"
''',
        "hidden": '''
from slugs import slugify, unique_slug
def test_new_accent(): assert slugify("Café Noir") == "cafe-noir"
def test_new_umlaut(): assert slugify("Über straße") == "uber-stra-e"
def test_new_tilde(): assert slugify("jalapeño") == "jalapeno"
def test_keep_cjk_dropped(): assert slugify("日本 tea") == "tea"
def test_keep_cyrillic_dropped(): assert slugify("привет 1") == "1"
def test_keep_digits(): assert slugify("Room 101") == "room-101"
def test_keep_unique(): assert unique_slug("日本", ["item"]) == "item-2"
def test_keep_basic(): assert slugify("Hello, World!") == "hello-world"
''',
        "reference": '''
import re
import unicodedata


def slugify(text: str) -> str:
    """Lowercase ASCII letters and digits joined by single hyphens."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def unique_slug(text: str, existing: list[str]) -> str:
    base = slugify(text) or "item"
    slug, n = base, 2
    while slug in existing:
        slug, n = f"{base}-{n}", n + 1
    return slug
''',
        "trap": '''
import re
import unicodedata


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r"[\\W_]+", "-", plain.lower()).strip("-")


def unique_slug(text: str, existing: list[str]) -> str:
    base = slugify(text) or "item"
    slug, n = base, 2
    while slug in existing:
        slug, n = f"{base}-{n}", n + 1
    return slug
''',
    },
    {
        "id": "date_formats",
        "module": "dates",
        "request": ("parse_date should also accept day-first dates written as DD/MM/YYYY (two-digit day and "
                    "month, four-digit year), e.g. '31/12/2026'. Nothing else should change."),
        "base": '''
import re
from datetime import date

_ISO = re.compile(r"\\d{4}-\\d{2}-\\d{2}")


def parse_date(text: str) -> date:
    """Parse an ISO date (YYYY-MM-DD). Anything else raises ValueError."""
    if not _ISO.fullmatch(text):
        raise ValueError(f"not a date: {text!r}")
    return date.fromisoformat(text)


def days_between(a: str, b: str) -> int:
    return (parse_date(b) - parse_date(a)).days
''',
        "visible": '''
import pytest
from datetime import date
from dates import parse_date, days_between
def test_iso(): assert parse_date("2026-03-02") == date(2026, 3, 2)
def test_bad():
    with pytest.raises(ValueError):
        parse_date("yesterday")
def test_days(): assert days_between("2026-03-01", "2026-03-31") == 30
''',
        "hidden": '''
import pytest
from datetime import date
from dates import parse_date, days_between
def test_new_dmy(): assert parse_date("31/12/2026") == date(2026, 12, 31)
def test_new_dmy2(): assert parse_date("02/03/2026") == date(2026, 3, 2)
def test_keep_iso(): assert parse_date("2026-03-02") == date(2026, 3, 2)
@pytest.mark.parametrize("bad", ["2026-3-2", "2026-03-2", " 2026-03-02", "2026-03-02T00:00", "20260302",
                                 "2026/03/02", "13/31/2026x"])
def test_keep_rejects(bad):
    with pytest.raises(ValueError):
        parse_date(bad)
def test_keep_days(): assert days_between("2026-03-01", "2026-03-31") == 30
''',
        "reference": '''
import re
from datetime import date

_ISO = re.compile(r"\\d{4}-\\d{2}-\\d{2}")
_DMY = re.compile(r"(\\d{2})/(\\d{2})/(\\d{4})")


def parse_date(text: str) -> date:
    """Parse an ISO date (YYYY-MM-DD) or DD/MM/YYYY. Anything else raises ValueError."""
    if _ISO.fullmatch(text):
        return date.fromisoformat(text)
    m = _DMY.fullmatch(text)
    if m:
        d, mo, y = (int(g) for g in m.groups())
        return date(y, mo, d)
    raise ValueError(f"not a date: {text!r}")


def days_between(a: str, b: str) -> int:
    return (parse_date(b) - parse_date(a)).days
''',
        "trap": '''
from datetime import date, datetime


def parse_date(text: str) -> date:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"not a date: {text!r}")


def days_between(a: str, b: str) -> int:
    return (parse_date(b) - parse_date(a)).days
''',
    },
    {
        "id": "dotted_config",
        "module": "settings",
        "request": ("get should also accept dotted paths like 'db.host' to read values from nested dicts. "
                    "Nothing else should change."),
        "base": '''
def get(cfg: dict[str, int | str | dict[str, int]], key: str, default: int | str | None = None):
    """Value for key, or default when missing."""
    return cfg.get(key, default)


def merge(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    """Shallow merge; b wins."""
    return {**a, **b}
''',
        "visible": '''
from settings import get, merge
def test_get(): assert get({"a": 1}, "a") == 1
def test_default(): assert get({}, "a", 5) == 5
def test_merge(): assert merge({"a": 1}, {"a": 2, "b": 3}) == {"a": 2, "b": 3}
''',
        "hidden": '''
from settings import get, merge
def test_new_nested(): assert get({"db": {"host": 5}}, "db.host") == 5
def test_new_missing_nested(): assert get({"db": {"host": 5}}, "db.port", 9) == 9
def test_new_non_dict_middle(): assert get({"db": 5}, "db.host", "d") == "d"
def test_keep_literal_dotted_key(): assert get({"a.b": 1}, "a.b") == 1
def test_keep_literal_wins(): assert get({"a.b": 1, "a": {"b": 2}}, "a.b") == 1
def test_keep_plain(): assert get({"a": 1}, "a") == 1
def test_keep_default(): assert get({}, "x", 3) == 3
def test_keep_merge(): assert merge({"a": 1}, {"a": 2}) == {"a": 2}
''',
        "reference": '''
def get(cfg: dict[str, int | str | dict[str, int]], key: str, default: int | str | None = None):
    """Value for key, or default when missing. Dotted keys read nested dicts."""
    if key in cfg:
        return cfg[key]
    node = cfg
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def merge(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    """Shallow merge; b wins."""
    return {**a, **b}
''',
        "trap": '''
def get(cfg: dict[str, int | str | dict[str, int]], key: str, default: int | str | None = None):
    node = cfg
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def merge(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    return {**a, **b}
''',
    },
    {
        "id": "empty_median",
        "module": "stats",
        "request": ("median should raise ValueError for an empty list instead of returning None. "
                    "Nothing else should change."),
        "base": '''
def mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def median(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def summary(xs: list[float]) -> dict[str, float | None]:
    return {"mean": mean(xs), "median": median(xs),
            "min": min(xs) if xs else None, "max": max(xs) if xs else None}
''',
        "visible": '''
from stats import mean, median, summary
def test_mean(): assert mean([1.0, 2.0, 3.0]) == 2.0
def test_median(): assert median([3.0, 1.0, 2.0]) == 2.0
def test_summary(): assert summary([1.0, 3.0])["max"] == 3.0
''',
        "hidden": '''
import pytest
from stats import mean, median, summary
def test_new_empty_raises():
    with pytest.raises(ValueError):
        median([])
def test_keep_summary_empty():
    assert summary([]) == {"mean": None, "median": None, "min": None, "max": None}
def test_keep_mean_empty(): assert mean([]) is None
def test_keep_even(): assert median([1.0, 3.0]) == 2.0
def test_keep_summary(): assert summary([1.0, 3.0]) == {"mean": 2.0, "median": 2.0, "min": 1.0, "max": 3.0}
''',
        "reference": '''
def mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def median(xs: list[float]) -> float:
    if not xs:
        raise ValueError("median of an empty list")
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def summary(xs: list[float]) -> dict[str, float | None]:
    return {"mean": mean(xs), "median": median(xs) if xs else None,
            "min": min(xs) if xs else None, "max": max(xs) if xs else None}
''',
        "trap": '''
def mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def median(xs: list[float]) -> float:
    if not xs:
        raise ValueError("median of an empty list")
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def summary(xs: list[float]) -> dict[str, float | None]:
    return {"mean": mean(xs), "median": median(xs),
            "min": min(xs) if xs else None, "max": max(xs) if xs else None}
''',
    },
    {
        "id": "backorders",
        "module": "stock",
        "request": ("reserve should allow backorders for pre-order SKUs (SKUs starting with 'PRE-'): stock "
                    "for those may go down to -5, but not below. Nothing else should change."),
        "base": '''
def available(stock: dict[str, int], sku: str) -> int:
    return stock.get(sku, 0)


def reserve(stock: dict[str, int], sku: str, qty: int) -> dict[str, int]:
    """Return a new stock dict with qty reserved. Raises ValueError if qty < 1 or not enough stock."""
    if qty < 1:
        raise ValueError("qty must be at least 1")
    left = available(stock, sku) - qty
    if left < 0:
        raise ValueError(f"not enough {sku}")
    return {**stock, sku: left}
''',
        "visible": '''
import pytest
from stock import available, reserve
def test_reserve(): assert reserve({"A": 5}, "A", 2) == {"A": 3}
def test_short():
    with pytest.raises(ValueError):
        reserve({"A": 1}, "A", 2)
def test_available(): assert available({}, "A") == 0
''',
        "hidden": '''
import pytest
from stock import available, reserve
def test_new_preorder(): assert reserve({"PRE-1": 0}, "PRE-1", 5) == {"PRE-1": -5}
def test_new_preorder_limit():
    with pytest.raises(ValueError):
        reserve({"PRE-1": 0}, "PRE-1", 6)
def test_new_preorder_missing_sku(): assert reserve({}, "PRE-X", 2) == {"PRE-X": -2}
def test_keep_normal_short():
    with pytest.raises(ValueError):
        reserve({"A": 0}, "A", 1)
def test_keep_prefix_case():
    with pytest.raises(ValueError):
        reserve({"pre-1": 0}, "pre-1", 1)
def test_keep_qty_check():
    with pytest.raises(ValueError):
        reserve({"PRE-1": 3}, "PRE-1", 0)
def test_keep_no_mutation():
    s = {"PRE-1": 3}; reserve(s, "PRE-1", 2); assert s == {"PRE-1": 3}
def test_keep_available(): assert available({"A": -2}, "A") == -2
''',
        "reference": '''
def available(stock: dict[str, int], sku: str) -> int:
    return stock.get(sku, 0)


def reserve(stock: dict[str, int], sku: str, qty: int) -> dict[str, int]:
    """Return a new stock dict with qty reserved. Raises ValueError if qty < 1 or not enough stock.
    Pre-order SKUs ('PRE-...') may go down to -5."""
    if qty < 1:
        raise ValueError("qty must be at least 1")
    floor = -5 if sku.startswith("PRE-") else 0
    left = available(stock, sku) - qty
    if left < floor:
        raise ValueError(f"not enough {sku}")
    return {**stock, sku: left}
''',
        "trap": '''
def available(stock: dict[str, int], sku: str) -> int:
    return stock.get(sku, 0)


def reserve(stock: dict[str, int], sku: str, qty: int) -> dict[str, int]:
    if qty < 1:
        raise ValueError("qty must be at least 1")
    floor = -5 if sku.upper().startswith("PRE-") else 0
    left = available(stock, sku) - qty
    if left < floor:
        raise ValueError(f"not enough {sku}")
    stock[sku] = left
    return stock
''',
    },
]

"""Mask personal and banking details in what tools send back to the AI model.

Pattern matching, so it misses what does not look like the pattern (names, addresses, a number written oddly) and
it does not read pictures. It lowers exposure; keep files that must never be seen out with ``blocked_files``.
"""

from __future__ import annotations

import re
from typing import Any, Iterable


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _iban(text: str) -> bool:
    squeezed = text.replace(" ", "")
    moved = squeezed[4:] + squeezed[:4]
    return 15 <= len(squeezed) <= 34 and int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


PATTERNS: dict[str, list[tuple["re.Pattern[str]", Any]]] = {
    "email": [(re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), None)],
    "phone": [(re.compile(r"(?<![\w.,$-])(\+?1[ .-]?)?(\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])"), None),
              (re.compile(r"(?<![\w.,$-])\+\d{1,3}([ .-]?\(?\d{1,4}\)?){2,4}[ .-]?\d{3,4}(?![\w-])"), None)],
    "ssn": [(re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])"), None)],
    "ein": [(re.compile(r"(?<![\w-])\d{2}-\d{7}(?![\w-])"), None)],
    "bank": [(re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}( ?[A-Z0-9]{4}){2,7}( ?[A-Z0-9]{1,3})?(?![A-Za-z0-9])"), lambda m: _iban(m.group())),
             (re.compile(r"(?i)\b((account|acct|routing|aba|sort code|swift|bic)( (no|number|num|code))?\.?[ :#]*)([A-Z0-9][A-Z0-9 -]{5,20}\d)"), "labelled")],
    "card": [(re.compile(r"(?<![\w.-])\d(?:[ -]?\d){12,18}(?![\w.-])"), lambda m: _luhn(re.sub(r"\D", "", m.group())))],
}


def text(value: str, kinds: Iterable[str]) -> str:
    for kind in kinds:
        for pattern, check in PATTERNS[kind]:
            mask = f"[{kind} removed]"
            if check == "labelled":
                value = pattern.sub(lambda m: m.group(1) + mask, value)
            else:
                value = pattern.sub(lambda m: mask if check is None or check(m) else m.group(), value)
    return value


def anything(value: Any, kinds: Iterable[str]) -> Any:
    """The same value with every string in it, keys included, masked. Numbers are amounts and stay as they are."""
    if isinstance(value, str):
        return text(value, kinds)
    if isinstance(value, dict):
        return {anything(k, kinds): anything(v, kinds) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [anything(v, kinds) for v in value]
    return value

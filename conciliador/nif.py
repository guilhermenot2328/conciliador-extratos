"""Portuguese tax number (NIF) helpers."""

from __future__ import annotations

import re

_NIF_RE = re.compile(r"(?<!\d)(\d{9})(?!\d)")


def nif_check_digit(first8: str) -> int:
    """Return the check digit for the first 8 digits of a NIF (mod 11 rule)."""
    total = sum(int(d) * w for d, w in zip(first8, range(9, 1, -1)))
    rest = total % 11
    return 0 if rest < 2 else 11 - rest


def is_valid_nif(value: str | None) -> bool:
    """True if ``value`` is a 9-digit NIF with a valid check digit."""
    if not value:
        return False
    digits = re.sub(r"\D", "", str(value))
    if len(digits) != 9 or digits[0] not in "1235689":
        return False
    return nif_check_digit(digits[:8]) == int(digits[8])


def find_nifs(text: str) -> list[str]:
    """Valid NIFs found anywhere in a free-text bank description."""
    return [m for m in _NIF_RE.findall(text or "") if is_valid_nif(m)]

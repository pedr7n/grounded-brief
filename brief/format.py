"""Brazilian number formatting: R$ 1.234,56, +2,85%, -0,12 p.p.

Rounding is half-up on the decimal value, so 0.125 becomes 0,13 (Python's own
rounding works on binary floats and would give 0,12).
"""

from decimal import ROUND_HALF_UP, Decimal


def _digits(x: float | Decimal, places: int) -> tuple[bool, str]:
    """Return (is_negative, "1.234,56") for x rounded to `places` decimals."""
    q = Decimal(str(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    us = f"{abs(q):,.{places}f}"
    br = us.replace(",", "_").replace(".", ",").replace("_", ".")
    return q < 0, br


def _signed(x: float | Decimal, places: int) -> str:
    negative, digits = _digits(x, places)
    if negative:
        return f"-{digits}"
    if Decimal(str(x)).quantize(Decimal(1).scaleb(-places)) == 0:
        return digits
    return f"+{digits}"


def money(x: float | Decimal) -> str:
    """47200000 -> "R$ 47.200.000,00"."""
    negative, digits = _digits(x, 2)
    return f"{'-' if negative else ''}R$ {digits}"


def percent(x: float | Decimal, places: int = 2, signed: bool = True) -> str:
    """2.85 -> "+2,85%". Unsigned for shares of a whole: 45 -> "45,0%" with places=1."""
    if signed:
        return f"{_signed(x, places)}%"
    negative, digits = _digits(x, places)
    return f"{'-' if negative else ''}{digits}%"


def points(x: float | Decimal) -> str:
    """Percentage points, always signed: 1.44 -> "+1,44 p.p."."""
    return f"{_signed(x, 2)} p.p."

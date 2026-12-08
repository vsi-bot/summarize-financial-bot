"""Format angka gaya riset berbahasa Indonesia: Rp45,75 triliun, USD683,3 juta, 17,2%, +37,2%."""
import math


def idn(x: float, d: int = 1) -> str:
    """1234.5 -> '1.234,5' (titik ribuan, koma desimal)."""
    s = f"{abs(x):,.{d}f}"
    return s.replace(",", "#").replace(".", ",").replace("#", ".")


def money(value_scaled: float, unit: str) -> str:
    """Nilai dalam satuan sheet Data ('IDR Bn' / 'USD Mn') -> teks narasi."""
    if value_scaled is None or (isinstance(value_scaled, float) and math.isnan(value_scaled)):
        return "n.a."
    v = abs(value_scaled)
    if unit.startswith("IDR"):
        x = round(v, 1)
        return f"Rp{idn(x / 1000, 2)} triliun" if x >= 1000 else f"Rp{idn(x, 1)} miliar"
    cur = unit.split()[0]
    x = round(v, 1)
    return f"{cur}{idn(x / 1000, 2)} miliar" if x >= 1000 else f"{cur}{idn(x, 1)} juta"


def pct(x: float | None, d: int = 1, signed: bool = False) -> str:
    """Rasio desimal -> persen. 0.172 -> '17,2%'."""
    if x is None:
        return "n.m."
    sign = ("+" if x >= 0 else "-") if signed else ("-" if x < 0 else "")
    return f"{sign}{idn(abs(x) * 100, d)}%"


def mult(x: float | None, d: int = 2) -> str:
    return "n.m." if x is None else f"{'-' if x < 0 else ''}{idn(x, d)}x"


def growth(cur, base):
    """Pertumbuhan; None bila basis nol/negatif atau tanda berubah (dinilai lewat status)."""
    if cur is None or base is None or base == 0 or (cur < 0) != (base < 0) or base < 0:
        return None
    return cur / base - 1


def growth_status(cur, base) -> str | None:
    """Label kondisi untuk pertumbuhan yang tidak bisa dihitung sebagai persentase."""
    if cur is None or base is None:
        return None
    if base < 0 <= cur:
        return "turnaround"
    if base > 0 > cur:
        return "to_loss"
    if base < 0 and cur < 0:
        return "loss"
    if base == 0:
        return "nm"
    return None


def safe_div(a, b):
    if a is None or b in (None, 0):
        return None
    return a / b

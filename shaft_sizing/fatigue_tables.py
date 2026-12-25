"""Yorulma hesabı tabloları: boyut faktörü b0 ve yüzey faktörü b1 (doğrusal interpolasyon)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# b0: mil çapı [mm] → boyut faktörü
B0_DIAMETERS_MM = (10.0, 15.0, 20.0, 30.0, 40.0, 60.0, 120.0)
B0_VALUES = (1.00, 0.98, 0.95, 0.90, 0.85, 0.80, 0.75)

# b1: çekme dayanımı Rm [MPa] → yüzey faktörü
B1_RM_MPA = (300.0, 400.0, 500.0, 600.0, 700.0, 800.0, 1000.0)
B1_TABLE: dict[str, tuple[float, ...]] = {
    "cok_ince_parlatilmis": (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0),
    "parlatilmis": (1.0, 0.99, 0.985, 0.98, 0.975, 0.972, 0.97),
    "taslanmis": (0.97, 0.96, 0.95, 0.94, 0.935, 0.932, 0.93),
    "ince_talas": (0.93, 0.92, 0.91, 0.90, 0.89, 0.885, 0.88),
    "kaba_talas": (0.91, 0.90, 0.88, 0.86, 0.84, 0.82, 0.78),
    "tufalli": (0.80, 0.74, 0.67, 0.61, 0.56, 0.51, 0.43),
}
SURFACE_NAMES: dict[str, str] = {
    "cok_ince_parlatilmis": "çok ince parlatılmış",
    "parlatilmis": "parlatılmış",
    "taslanmis": "taşlanmış",
    "ince_talas": "ince talaş",
    "kaba_talas": "kaba talaş",
    "tufalli": "tufallı",
}

_TR_ASCII = str.maketrans({"ç": "c", "ş": "s", "ı": "i", "ğ": "g", "ö": "o", "ü": "u",
                           "Ç": "c", "Ş": "s", "I": "i", "İ": "i", "Ğ": "g", "Ö": "o", "Ü": "u"})


@dataclass(frozen=True)
class TableValue:
    value: float
    out_of_range: bool   # girdi tablo aralığı dışındaysa uç değer kullanılmıştır


def ascii_key(name: str) -> str:
    """Adın Türkçe harfsiz, küçük harfli yazılışı ('İnce Talaş' → 'ince_talas')."""
    return "_".join(name.translate(_TR_ASCII).lower().replace("-", " ").split())


def normalize_surface(name: str) -> str | None:
    """Yüzey adını tablo anahtarına çevirir ('ince talaş' → 'ince_talas'). Bulunamazsa None."""
    key = ascii_key(name)
    return key if key in B1_TABLE else None


def _interp(x: float, xs: tuple[float, ...], ys: tuple[float, ...]) -> TableValue:
    out = x < xs[0] or x > xs[-1]
    return TableValue(float(np.interp(x, xs, ys)), out)


def size_factor(diameter: float) -> TableValue:
    """b0(d); d [m]."""
    return _interp(diameter * 1e3, B0_DIAMETERS_MM, B0_VALUES)


def surface_factor(surface_key: str, tensile_strength: float) -> TableValue:
    """b1(yüzey, Rm); Rm [Pa]."""
    return _interp(tensile_strength / 1e6, B1_RM_MPA, B1_TABLE[surface_key])

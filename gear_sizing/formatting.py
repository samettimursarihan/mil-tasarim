"""Sayıların Türkçe yazımı (mil paketindeki fmt'ye ek)."""

from __future__ import annotations

import math

from shaft_sizing.report import fmt


def plain(value: float) -> str:
    """Girilen ya da tablodan gelen sayı: gereksiz sıfır ve üs yazmadan ('5000000', '0,375')."""
    text = fmt(value, 8)
    return text.rstrip("0").rstrip(",")


def significant(value: float, digits: int = 5) -> str:
    """En az bu kadar anlamlı basamak, en az iki ondalık."""
    if value == 0:
        return "0"
    return fmt(value, max(2, digits - 1 - math.floor(math.log10(abs(value)))))

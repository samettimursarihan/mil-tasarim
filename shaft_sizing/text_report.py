"""Terminal raporlarının ortak yazım yardımcıları: sayılar, tablo, formül satırı, bölümler."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from .report import fmt

Out = Callable[[str], None]
Section = tuple[str, Callable[[Out], None]]


def plain(value: float) -> str:
    """Girilen ya da tablodan gelen sayı: gereksiz sıfır ve üs yazmadan ('5000000', '0,375')."""
    text = fmt(value, 8)
    return text.rstrip("0").rstrip(",")


def significant(value: float, digits: int = 5) -> str:
    """En az bu kadar anlamlı basamak, en az iki ondalık."""
    if value == 0:
        return "0"
    return fmt(value, max(2, digits - 1 - math.floor(math.log10(abs(value)))))


def _deg(angle: float, digits: int = 4) -> str:
    return f"{fmt(math.degrees(angle), digits)}°"


def _heading(out: Out, text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


class JoinedLine(str):
    """Üstündekinden ayrılmayan satır (tablo satırı, formülün altındaki sayılar); PDF'te sayfa bununla başlamaz."""
    joined = True


def _table(out: Out, rows: Sequence[Sequence[str]], left: int = 1) -> None:
    """Sütunları hizalı tablo; ilk `left` sütun sola, ötekiler sağa dayalı."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for number, row in enumerate(rows):
        cells = [c.ljust(w) if i < left else c.rjust(w) for i, (c, w) in enumerate(zip(row, widths))]
        text = "  ".join(cells).rstrip()
        out(JoinedLine(text) if number else text)


def _formula(out: Out, name: str, formula: str, *steps: str, indent: str = "") -> None:
    """'ad = formül' satırı, altında '= sayılar = sonuç' satırları."""
    out(f"{indent}{name} = {formula}")
    for step in steps:
        out(f"{indent}{' ' * len(name)} = {step}")


def print_sections(sections: Sequence[Section], out: Out) -> None:
    """Bölümleri kesintisiz numarayla yazar."""
    for number, (title, body) in enumerate(sections, start=1):
        _heading(out, f"{number}. {title}")
        body(out)

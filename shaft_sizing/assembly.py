"""Kademeli mil geometrisi: oturma kademesi, sığma, montaj yönü ve çakışma. SI birimleri."""

from __future__ import annotations

from dataclasses import dataclass

from .models import ShaftStep

GEOM_TOL = 1e-9   # [m] sığma ve çakışma karşılaştırmalarında tolerans

SIDE_LEFT = "sol"
SIDE_RIGHT = "sağ"
SIDE_BOTH = "iki uçtan"


class InputError(ValueError):
    """Kullanıcıya gösterilecek Türkçe girdi hatası."""


class DesignError(ValueError):
    """Tasarım girdisi tutarsız: hesap yapılamaz (Türkçe mesaj)."""


def mm(value: float, digits: int = 1) -> str:
    return f"{value * 1e3:.{digits}f}".replace(".", ",")


def num_mm(value: float) -> str:
    """m → mm; gereksiz sıfır yazmadan, virgüllü."""
    return f"{value * 1e3:g}".replace(".", ",")


def sorted_steps(steps: tuple[ShaftStep, ...]) -> list[ShaftStep]:
    return sorted(steps, key=lambda s: s.start)


def seat_step_index(steps: tuple[ShaftStep, ...], x: float, label: str) -> int:
    """x konumundaki elemanın oturduğu kademenin indeksi (sıralı listede).

    x tam iki kademenin sınırındaysa oturma kademesi belirsizdir → DesignError.
    """
    ordered = sorted_steps(steps)
    touching = [i for i, s in enumerate(ordered) if s.start - GEOM_TOL <= x <= s.end + GEOM_TOL]
    if not touching:
        raise DesignError(f"{label} (x = {mm(x)} mm) hiçbir kademenin içinde değil.")
    if len(touching) > 1:
        raise DesignError(f"{label} tam kademe geçişinde (x = {mm(x)} mm); eleman bir kademenin "
                          "içine oturmalı.")
    return touching[0]


def fits_in_step(step: ShaftStep, start: float, end: float) -> bool:
    """[start, end] aralığı kademenin içinde mi? Sınıra tam değmek sığar sayılır."""
    return start >= step.start - GEOM_TOL and end <= step.end + GEOM_TOL


def mounting_sides(steps: tuple[ShaftStep, ...], seat_index: int) -> tuple[bool, bool]:
    """(soldan takılabilir, sağdan takılabilir).

    Oturma kademesinden mil ucuna kadar o taraftaki hiçbir kademe çapı oturma çapından
    büyük olmamalı.
    """
    ordered = sorted_steps(steps)
    d_seat = ordered[seat_index].diameter
    left = all(s.diameter <= d_seat + GEOM_TOL for s in ordered[:seat_index])
    right = all(s.diameter <= d_seat + GEOM_TOL for s in ordered[seat_index + 1:])
    return left, right


def side_text(left: bool, right: bool) -> str | None:
    if left and right:
        return SIDE_BOTH
    if left:
        return SIDE_LEFT
    if right:
        return SIDE_RIGHT
    return None


@dataclass(frozen=True)
class AxialSpan:
    """Mil ekseni boyunca bir elemanın kapladığı aralık [m]."""
    label: str
    start: float
    end: float


def overlaps(a: AxialSpan, b: AxialSpan) -> bool:
    """Üst üste binme var mı? Uç uca değmek serbest."""
    return a.start < b.end - GEOM_TOL and b.start < a.end - GEOM_TOL


def find_collisions(spans: list[AxialSpan]) -> list[tuple[AxialSpan, AxialSpan]]:
    result = []
    for i, a in enumerate(spans):
        for b in spans[i + 1:]:
            if overlaps(a, b):
                result.append((a, b))
    return result

"""Kademeli mil geometrisi: oturma kademesi, sığma, montaj yönü, çakışma ve omuzlar. SI birimleri."""

from __future__ import annotations

from dataclasses import dataclass, replace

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


def require_hub_in_step(step: ShaftStep, x: float, width: float, label: str, rule: str) -> None:
    """x'e ortalanmış göbek oturduğu kademeye sığmıyorsa DesignError. rule: mesajın sonundaki kural."""
    start, end = x - width / 2, x + width / 2
    if not fits_in_step(step, start, end):
        raise DesignError(f"{label}: göbek ({mm(start)}–{mm(end)} mm) oturduğu kademeye ({mm(step.start)}–{mm(step.end)} "
                          f"mm, Ø{num_mm(step.diameter)}) sığmıyor; {rule}.")


def mounting_sides(steps: tuple[ShaftStep, ...], seat_index: int, bore: float | None = None,
                   passable: tuple[int, ...] = ()) -> tuple[bool, bool]:
    """(soldan takılabilir, sağdan takılabilir).

    Oturma kademesinden mil ucuna kadar o taraftaki hiçbir kademe çapı, elemanın deliğinden büyük olmamalı.
    bore: deliğin çapı; verilmezse oturma kademesinin çapı. passable: çapı büyük olsa da geçilen kademelerin
    sıraları (göbeğin profiliyle kamalı kademeler).
    """
    ordered = sorted_steps(steps)
    if bore is None:
        bore = ordered[seat_index].diameter
    clear = [i in passable or s.diameter <= bore + GEOM_TOL for i, s in enumerate(ordered)]
    return all(clear[:seat_index]), all(clear[seat_index + 1:])


def side_text(left: bool, right: bool) -> str | None:
    if left and right:
        return SIDE_BOTH
    if left:
        return SIDE_LEFT
    if right:
        return SIDE_RIGHT
    return None


def next_diameter(steps: tuple[ShaftStep, ...], seat_index: int, side: int) -> tuple[float, float | None]:
    """Oturma kademesinin solunda (side = −1) ya da sağında (+1) çapın değiştiği yer ve oradaki çap.

    O yanda başka çap yoksa (mil ucunun konumu, None).
    """
    ordered = sorted_steps(steps)
    seat = edge = ordered[seat_index]
    for step in ordered[seat_index + 1:] if side > 0 else reversed(ordered[:seat_index]):
        if abs(step.diameter - seat.diameter) > GEOM_TOL:
            return (edge.end if side > 0 else edge.start), step.diameter
        edge = step
    return (edge.end if side > 0 else edge.start), None


@dataclass(frozen=True)
class AxialSupport:
    """Bir elemanın ya da sabit yatağın, eksenel kuvvetin bir yönünde dayandığı yüz."""
    label: str                   # '1. dişli' | 'A yatağı'
    owner: str                   # '1. dişlinin' | 'A yatağının'
    force: float                 # bu yöndeki en büyük kuvvet [N]
    ratio: float                 # hangi yük durumu
    direction: int               # kuvvetin yönü: +1 sağa, −1 sola
    side: int                    # dayandığı yüz: +1 sağ, −1 sol
    seat_diameter: float
    boundary: float              # o yanda çapın değiştiği yer ya da mil ucu [m]
    neighbour: float | None      # o yandaki ilk farklı çap; None: mil ucu
    gap: float | None            # omuz ile yüz arası [m]; omuz yoksa ya da genişlik bilinmiyorsa None
    between: tuple[str, ...] = ()        # omuzdan önce aynı çapta duran öbür parçalar; kuvvet omza onlardan geçer

    @property
    def has_shoulder(self) -> bool:
        return self.neighbour is not None and self.neighbour > self.seat_diameter


def axial_support(steps: tuple[ShaftStep, ...], x: float, label: str, owner: str, force: float, ratio: float,
                  direction: int, side: int, width: float | None,
                  parts: tuple[tuple[str, float], ...] = ()) -> AxialSupport:
    """x: elemanın konumu, width: göbek ya da rulman genişliği (bilinmiyorsa None), parts: mildeki parçalar."""
    index = seat_step_index(steps, x, label)
    boundary, neighbour = next_diameter(steps, index, side)
    support = AxialSupport(label, owner, force, ratio, direction, side, sorted_steps(steps)[index].diameter,
                           boundary, neighbour, None)
    if not support.has_shoulder:
        return support
    near = sorted((side * (p - x), name) for name, p in parts
                  if side * (p - x) > GEOM_TOL and side * (boundary - p) > GEOM_TOL)
    support = replace(support, between=tuple(name for _, name in near))
    if width is None:
        return support
    return replace(support, gap=max(0.0, round(side * (boundary - x) - width / 2, 9)))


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

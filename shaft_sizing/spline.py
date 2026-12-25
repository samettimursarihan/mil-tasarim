"""Kamalı mil (paralel yanlı, ISO 14): profil seçimi ve yan yüzey basıncı. SI birimleri.

Elemanın oturduğu kademenin çapı kamaların dış çapı D'dir; kamalar kademe boyunca açılır. Dayanım ve rijitlik
iç çapla (d) hesaplanır: strength_steps. Geometri (yuvarlatma, montaj, omuz, STEP, çizim) kademenin kendi çapını kullanır.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .assembly import GEOM_TOL, DesignError, mm, num_mm, require_hub_in_step, seat_step_index, sorted_steps
from .calculations import torque_from_power
from .elements import element_names
from .models import ShaftInput, ShaftStep, SplineInput

STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"
LIGHT, MEDIUM = "hafif seri", "orta seri"

CENTERING_INNER, CENTERING_SIDE = "inner", "side"
# merkezleme → yükü taşıyan kamaların payı k
LOAD_SHARES: dict[str, float] = {CENTERING_INNER: 0.75, CENTERING_SIDE: 0.9}
CENTERING_NAMES: dict[str, str] = {CENTERING_INNER: "içten", CENTERING_SIDE: "yandan"}


@dataclass(frozen=True)
class SplineProfile:
    teeth: int                   # z
    inner: float                 # d [m]
    outer: float                 # D [m]
    width: float                 # kama genişliği B [m]
    series: str                  # LIGHT | MEDIUM

    @property
    def name(self) -> str:
        """'8×36×42' (z×d×D)."""
        return f"{self.teeth}×{num_mm(self.inner)}×{num_mm(self.outer)}"

    @property
    def mean_radius(self) -> float:
        """r_m = (d + D)/4."""
        return (self.inner + self.outer) / 4.0

    @property
    def height(self) -> float:
        """Kamanın yük taşıyan yüksekliği h = (D − d)/2."""
        return (self.outer - self.inner) / 2.0

    @property
    def area(self) -> float:
        """Kesit alanı: iç daire ve z kama. Kamanın kenarları paralel, altı ve üstü yaydır."""
        def half_strip(radius: float) -> float:      # ∫√(R² − t²)dt, t = 0 … B/2
            t = self.width / 2.0
            return (t * math.sqrt(radius**2 - t**2) + radius**2 * math.asin(t / radius)) / 2.0
        tooth = 2.0 * (half_strip(self.outer / 2.0) - half_strip(self.inner / 2.0))
        return math.pi * self.inner**2 / 4.0 + self.teeth * tooth


_MM = 1e-3
SPLINE_TABLE: tuple[SplineProfile, ...] = tuple(     # z, d, D, B [mm]
    SplineProfile(z, d * _MM, big * _MM, b * _MM, series)
    for series, rows in (
        (LIGHT, ((6, 23, 26, 6), (6, 26, 30, 6), (6, 28, 32, 7), (8, 32, 36, 6), (8, 36, 40, 7), (8, 42, 46, 8),
                 (8, 46, 50, 9), (8, 52, 58, 10), (8, 56, 62, 10), (8, 62, 68, 12), (10, 72, 78, 12), (10, 82, 88, 12),
                 (10, 92, 98, 14), (10, 102, 108, 16), (10, 112, 120, 18))),
        (MEDIUM, ((6, 11, 14, 3), (6, 13, 16, 3.5), (6, 16, 20, 4), (6, 18, 22, 5), (6, 21, 25, 5), (6, 23, 28, 6),
                  (6, 26, 32, 6), (6, 28, 34, 7), (8, 32, 38, 6), (8, 36, 42, 7), (8, 42, 48, 8), (8, 46, 54, 9),
                  (8, 52, 60, 10), (8, 56, 65, 10), (8, 62, 72, 12), (10, 72, 82, 12), (10, 82, 92, 12),
                  (10, 92, 102, 14), (10, 102, 112, 16), (10, 112, 125, 18))),
    ) for z, d, big, b in rows)


def profiles_for(outer: float, label: str) -> tuple[SplineProfile, ...]:
    """Dış çapı uyan profiller, önce hafif seri. Tabloda yoksa DesignError."""
    found = tuple(p for p in SPLINE_TABLE if abs(p.outer - outer) <= GEOM_TOL)
    if not found:
        valid = ", ".join(num_mm(d) for d in sorted({p.outer for p in SPLINE_TABLE}))
        raise DesignError(f"{label}: kademe çapı Ø{num_mm(outer)} mm kamalı mil tablosunda (ISO 14) yok. Geçerli dış "
                          f"çaplar [mm]: {valid}.")
    return found


@dataclass(frozen=True)
class SplineCheck:
    """Denenen bir profilin yan yüzey hesabı."""
    profile: SplineProfile
    force: float                 # Ft, kamaların ortasındaki çevre kuvveti [N]
    pressure: float              # p [Pa]
    required_length: float       # l_ger [m]
    status: str


def check_profile(profile: SplineProfile, torque: float, hub_width: float, share: float, p_allow: float) -> SplineCheck:
    """share: yükü taşıyan kamaların payı k."""
    force = torque / profile.mean_radius
    per_length = profile.height * profile.teeth * share
    pressure = force / (per_length * hub_width)
    ok = pressure <= p_allow * (1.0 + 1e-12)
    return SplineCheck(profile, force, pressure, force / (per_length * p_allow), STATUS_OK if ok else STATUS_FAIL)


@dataclass(frozen=True)
class SplineResult:
    spec: SplineInput
    x: float                     # elemanın konumu
    element: str                 # kamalı milin bağladığı elemanın adı
    seat_index: int
    seat: ShaftStep              # kamalı kademe; çapı dış çap D'dir
    torque: float
    tried: tuple[SplineCheck, ...]       # denenen profiller; sonuncusu seçilendir

    @property
    def chosen(self) -> SplineCheck:
        return self.tried[-1]

    @property
    def profile(self) -> SplineProfile:
        return self.chosen.profile

    @property
    def force(self) -> float:
        return self.chosen.force

    @property
    def pressure(self) -> float:
        return self.chosen.pressure

    @property
    def required_length(self) -> float:
        return self.chosen.required_length

    @property
    def status(self) -> str:
        return self.chosen.status

    @property
    def share(self) -> float:
        return LOAD_SHARES[self.spec.centering]

    @property
    def reasons(self) -> tuple[str, ...]:
        if self.status == STATUS_OK:
            return ()
        return (f"yan yüzey basıncı {self.pressure / 1e6:.2f} > {self.spec.p_allow / 1e6:g} MPa".replace(".", ","),)

    @property
    def hub_start(self) -> float:
        return self.x - self.spec.hub_width / 2

    @property
    def hub_end(self) -> float:
        return self.x + self.spec.hub_width / 2


def select_spline(spec: SplineInput, x: float, torque: float, steps: tuple[ShaftStep, ...],
                  element: str = "Dişli") -> SplineResult:
    """Kademenin dış çapına uyan profil. İki profil varsa hafif seri yetmediğinde orta seri denenir."""
    label = f"{spec.name} ({element.lower()})"
    index = seat_step_index(steps, x, element)
    seat = sorted_steps(steps)[index]
    profiles = profiles_for(seat.diameter, label)
    require_hub_in_step(seat, x, spec.hub_width, label, "göbek kamalı kademenin içinde kalmalı")
    tried: list[SplineCheck] = []
    for profile in profiles:
        tried.append(check_profile(profile, abs(torque), spec.hub_width, LOAD_SHARES[spec.centering], spec.p_allow))
        if tried[-1].status == STATUS_OK:
            break
    return SplineResult(spec, x, element, index, seat, abs(torque), tuple(tried))


def select_splines(inp: ShaftInput) -> tuple[SplineResult, ...]:
    """Tasarımdaki kamalı miller. Kamalı kademede yatak ya da öbür eleman varsa DesignError."""
    if not inp.splines:
        return ()
    names, torque = element_names(inp), torque_from_power(inp.power, inp.omega)
    results = []
    for spec in inp.splines:
        i = spec.element_index
        r = select_spline(spec, inp.elements[i].x, torque, inp.fatigue.steps, names[i])
        others = (("A yatağı", inp.bearing_a_x), ("B yatağı", inp.bearing_b_x),
                  (names[1 - i].lower(), inp.elements[1 - i].x))
        for other, x in others:
            if r.seat.start + GEOM_TOL < x < r.seat.end - GEOM_TOL:
                raise DesignError(f"{spec.name} ({names[i].lower()}): {num_mm(r.seat.start)}–{num_mm(r.seat.end)} mm "
                                  f"kademesinde {other} (x = {mm(x)} mm) da var. Kamalı kademede başka parça olamaz; "
                                  "kademeyi ikiye bölün.")
        results.append(r)
    return tuple(results)


def step_profiles(inp: ShaftInput) -> tuple[tuple[ShaftStep, SplineProfile | None], ...]:
    """Soldan sağa kademeler (dış çapla) ve kamalı olanların profili."""
    profiles = {r.seat_index: r.profile for r in select_splines(inp)}
    return tuple((s, profiles.get(i)) for i, s in enumerate(sorted_steps(inp.fatigue.steps)))


def strength_steps(inp: ShaftInput) -> tuple[ShaftStep, ...]:
    """Dayanım ve rijitlik hesabının kademeleri: kamalı kademede çap yerine kamaların iç çapı."""
    if not inp.splines:
        return inp.fatigue.steps
    return tuple(s if p is None else replace(s, diameter=p.inner) for s, p in step_profiles(inp))


def spline_ends(inp: ShaftInput) -> tuple[float, ...]:
    """Kamaların, dış çapın değişmediği bir kademe sınırında bittiği yerler."""
    if not inp.splines:
        return ()
    pairs = step_profiles(inp)
    return tuple(a.end for (a, pa), (b, pb) in zip(pairs, pairs[1:])
                 if abs(a.diameter - b.diameter) <= GEOM_TOL and pa != pb)

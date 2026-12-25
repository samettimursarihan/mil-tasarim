"""Sıkı geçme: H7 delik ile r6 … z6 milden uygun olanın seçimi. SI birimleri; ekrana yazmaz.

Mil dolu, göbek D_G dış çaplı düz halkadır; gerilmeler elastiktir. Sıkılıklar (U, Z, G) çapta ölçülür.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .assembly import (
    GEOM_TOL,
    DesignError,
    num_mm,
    require_hub_in_step,
    seat_step_index,
    sorted_steps,
)
from .calculations import worst
from .fatigue import STATUS_FAIL, SectionCase, axial_stress, bending_stress, torsion_equivalent_stress
from .models import PressFitInput, ShaftStep

STATUS_OK = "UYGUN"
FITS = ("H7/r6", "H7/s6", "H7/t6", "H7/u6", "H7/x6", "H7/z6")      # gevşekten sıkıya
SHAFT_POISSON = 0.3
ROUGHNESS_LOSS = 0.8         # G = 0,8·(Rz_mil + Rz_göbek)
ROOM_TEMPERATURE = 20.0      # [°C]
HOT, TOO_HOT = 200.0, 350.0  # [°C] DIN 7190: sementasyonlu çelik ve yapı çeliği için üst sınır


@dataclass(frozen=True)
class FitZone:
    """ISO 286: d_low < d ≤ d_high için toleranslar ve millerin alt sapmaları ei."""
    d_low: float
    d_high: float
    it7: float
    it6: float
    lower: tuple[float | None, ...]      # FITS sırasıyla ei; None: o çapta yok


def _zone(low: float, high: float, it7: float, it6: float, *lower: float | None) -> FitZone:
    return FitZone(low * 1e-3, high * 1e-3, it7 * 1e-6, it6 * 1e-6,
                   tuple(None if v is None else v * 1e-6 for v in lower))


FIT_TABLE = (                # mm | µm: IT7, IT6, ei (r, s, t, u, x, z)
    _zone(10, 14, 18, 11, 23, 28, None, 33, 40, 50),
    _zone(14, 18, 18, 11, 23, 28, None, 33, 45, 60),
    _zone(18, 24, 21, 13, 28, 35, None, 41, 54, 73),
    _zone(24, 30, 21, 13, 28, 35, 41, 48, 64, 88),
    _zone(30, 40, 25, 16, 34, 43, 48, 60, 80, 112),
    _zone(40, 50, 25, 16, 34, 43, 54, 70, 97, 136),
    _zone(50, 65, 30, 19, 41, 53, 66, 87, 122, 172),
    _zone(65, 80, 30, 19, 43, 59, 75, 102, 146, 210),
    _zone(80, 100, 35, 22, 51, 71, 91, 124, 178, 258),
    _zone(100, 120, 35, 22, 54, 79, 104, 144, 210, 310),
)


@dataclass(frozen=True)
class ShaftMaterial:
    yield_strength: float        # Re [Pa]
    e_modulus: float = 210e9
    density: float = 7850.0


LEFT_EDGE, MIDDLE, RIGHT_EDGE = "göbeğin sol kenarı", "göbeğin ortası", "göbeğin sağ kenarı"


@dataclass(frozen=True)
class SeatLoad:
    """Göbeğin altındaki bir mil kesitinde, bir yük durumundaki iç kuvvetler."""
    place: str                   # LEFT_EDGE | MIDDLE | RIGHT_EDGE
    x: float
    case: SectionCase


@dataclass(frozen=True)
class FitCandidate:
    """Bir geçmenin en gevşek (kayma) ve en sıkı (dayanım, montaj) hali."""
    name: str
    lower: float                 # ei [m]
    u_min: float                 # en küçük sıkılık [m]
    u_max: float                 # en büyük sıkılık [m]
    z_min: float                 # U_min'den kayıplar düşünce kalan sıkılık [m]
    p_min: float                 # [Pa]
    slip_safety: float           # S_kayma
    z_max: float                 # U_maks'tan pürüz kaybı düşünce; mil dururken [m]
    p_max: float                 # [Pa]
    hub_stress: float            # göbeğin iç yüzünde von Mises [Pa]
    hub_safety: float            # S_göbek
    shaft_stress: float          # milde von Mises, en elverişsiz kesit ve yük durumu [Pa]
    shaft_safety: float          # S_mil
    shaft_load: SeatLoad | None  # S_mil'i belirleyen kesit ve durum
    temperature: float           # göbeğin ısıtılacağı sıcaklık [°C]
    press_force: float           # presleme kuvveti [N]


@dataclass(frozen=True)
class PressFitResult:
    spec: PressFitInput
    x: float                     # elemanın konumu [m]
    element: str                 # 'Dişli', '2. kasnak'
    seat_index: int
    seat: ShaftStep
    diameter: float              # d [m]
    zone: FitZone
    shaft: ShaftMaterial
    omega: float                 # [rad/s]
    torque: float                # tam tork [N·m]
    axial: float                 # Fa [N]
    force: float                 # F [N]
    compliance: float            # K [1/Pa]
    roughness_loss: float        # G [m]
    hub_growth: float            # u_G [m]
    shaft_growth: float          # u_M [m]
    p_required: float            # p_ger [Pa]
    z_required: float            # Z_ger [m]
    u_required: float            # U_ger [m]
    candidates: tuple[FitCandidate, ...]
    fit: str | None              # seçilen geçme; None: hiçbiri kaymaya yetmiyor
    status: str
    reasons: tuple[str, ...]
    loads: tuple[SeatLoad, ...] = ()

    @property
    def edges_above_middle(self) -> tuple[SeatLoad, ...]:
        """Göbeğin, bileşke eğilme momenti ortadakinden büyük olan kenarları (moment yük durumlarının en büyüğü)."""
        def largest(place: str) -> SeatLoad | None:
            return max((v for v in self.loads if v.place == place), key=lambda v: v.case.moment, default=None)
        middle = largest(MIDDLE)
        return tuple(edge for edge in map(largest, (LEFT_EDGE, RIGHT_EDGE))
                     if edge is not None and edge.case.moment > middle.case.moment * (1.0 + 1e-9))

    @property
    def rotation_loss(self) -> float:
        """ΔU_ω: dönerken kaybolan sıkılık [m]."""
        return 2.0 * (self.hub_growth - self.shaft_growth)

    @property
    def hub_start(self) -> float:
        return self.x - self.spec.hub_width / 2

    @property
    def hub_end(self) -> float:
        return self.x + self.spec.hub_width / 2

    @property
    def chosen(self) -> FitCandidate | None:
        return next((c for c in self.candidates if c.name == self.fit), None)

    @property
    def heat_note(self) -> str | None:
        """Isıtma sıcaklığı 200 °C'yi aşıyor ama 350 °C'yi aşmıyorsa malzeme sınırları."""
        if self.chosen is None or not HOT < self.chosen.temperature <= TOO_HOT:
            return None
        return (f"{self.spec.name}: göbek takılırken {self.chosen.temperature:.0f} °C'ye ısıtılır. Üst sınırlar: yapı "
                "çeliği 350, ıslah çeliği 300, yüzeyi sertleştirilmiş çelik 250, sementasyonlu çelik 200 °C (DIN 7190).")

    @property
    def heat_warning(self) -> str | None:
        if self.chosen is None or self.chosen.temperature <= TOO_HOT:
            return None
        return (f"{self.spec.name}: göbeğin {self.chosen.temperature:.0f} °C'ye ısıtılması gerekir, 350 °C'lik üst sınırı "
                "aşıyor (DIN 7190). Presle takın, mili de soğutun ya da daha gevşek geçme seçin.")


# ------------------------------------------------------------------ temel formüller

def fit_zone(diameter: float, label: str) -> FitZone:
    """alt < d ≤ üst kuralıyla tolerans aralığı. Tablo dışı → DesignError."""
    for zone in FIT_TABLE:
        if zone.d_low + GEOM_TOL < diameter <= zone.d_high + GEOM_TOL:
            return zone
    raise DesignError(f"{label}: mil çapı Ø{num_mm(diameter)} mm geçme tablosunun dışında "
                      f"({num_mm(FIT_TABLE[0].d_low)} < d ≤ {num_mm(FIT_TABLE[-1].d_high)} mm).")


def slip_force(torque: float, axial: float, diameter: float) -> float:
    """F = √((2T/d)² + Fa²): geçmenin sürtünmeyle taşıyacağı kuvvet [N]."""
    return math.hypot(2.0 * torque / diameter, axial)


def compliance(q: float, e_hub: float, nu_hub: float, e_shaft: float, nu_shaft: float = SHAFT_POISSON) -> float:
    """K = (1/E_G)·[(1 + Q²)/(1 − Q²) + ν_G] + (1/E_M)·(1 − ν_M), Z = p·d·K [1/Pa]."""
    return ((1.0 + q * q) / (1.0 - q * q) + nu_hub) / e_hub + (1.0 - nu_shaft) / e_shaft


def hub_growth(density: float, omega: float, a: float, c: float, e: float, nu: float) -> float:
    """Dönen halkanın iç yüzünün radyal yer değiştirmesi; a iç, c dış yarıçap [m]."""
    return density * omega**2 * a * ((1.0 - nu) * a * a + (3.0 + nu) * c * c) / (4.0 * e)


def shaft_growth(density: float, omega: float, a: float, e: float, nu: float = SHAFT_POISSON) -> float:
    """Dönen dolu milin yüzeyinin radyal yer değiştirmesi [m]."""
    return density * omega**2 * a**3 * (1.0 - nu) / (4.0 * e)


def hub_equivalent_stress(pressure: float, q: float) -> float:
    """Göbeğin iç yüzünde von Mises gerilmesi: σ_göbek = p·√(3 + Q⁴)/(1 − Q²)."""
    return pressure * math.sqrt(3.0 + q**4) / (1.0 - q * q)


def shaft_equivalent_stress(pressure: float, diameter: float, load: SeatLoad | None) -> float:
    """σ_mil = √((σ_e + |σ_ç| + p)² + 3τ²)."""
    if load is None:
        return pressure
    c = load.case
    return math.hypot(bending_stress(c.moment, diameter) + axial_stress(c.axial, diameter) + pressure,
                      torsion_equivalent_stress(c.torque, diameter))


def mounting_temperature(interference: float, diameter: float, expansion: float) -> float:
    """Takma boşluğu d/1000 ile göbeğin ısıtılacağı sıcaklık: t = 20 + (U + d/1000)/(α_G·d) [°C]."""
    return ROOM_TEMPERATURE + (interference + diameter / 1000.0) / (expansion * diameter)


def _safety(limit: float, stress: float) -> float:
    return limit / stress if stress > 0 else math.inf


def _enough(value: float, limit: float) -> bool:
    return value >= limit * (1.0 - 1e-12)


def _below(value: float, limit: float) -> str:
    """'1,05 < 1,2'; yuvarlayınca eşit görünüyorsa basamak artar."""
    digits = 2
    while digits < 8 and float(f"{value:.{digits}f}") >= limit:
        digits += 1
    return f"{value:.{digits}f} < {limit:g}".replace(".", ",")


# ------------------------------------------------------------------ seçim

def select_press_fit(spec: PressFitInput, x: float, torque: float, axial: float, steps: tuple[ShaftStep, ...],
                     shaft: ShaftMaterial, omega: float = 0.0, loads: tuple[SeatLoad, ...] = (),
                     element: str = "Dişli") -> PressFitResult:
    """Kaymaya yeten en gevşek geçme ya da spec.fit ile verilen geçme, emniyetleriyle.

    axial: elemanın eksenel kuvveti Fa. loads: göbeğin kenarlarında ve ortasında milin iç kuvvetleri.
    """
    label = f"{spec.name} ({element.lower()})"
    index = seat_step_index(steps, x, element)
    seat = sorted_steps(steps)[index]
    d, b, mu = seat.diameter, spec.hub_width, spec.friction
    zone = fit_zone(d, label)
    require_hub_in_step(seat, x, b, label, "göbek tek kademeye oturmalı")
    if spec.hub_outer <= d + GEOM_TOL:
        raise DesignError(f"{label}: göbek dış çapı ({num_mm(spec.hub_outer)} mm) oturduğu mil çapından "
                          f"(Ø{num_mm(d)}) büyük olmalı.")
    if spec.fit is not None and zone.lower[FITS.index(spec.fit)] is None:
        raise DesignError(f"{label}: {spec.fit} geçmesi Ø{num_mm(d)} mm'de yok; t6 yalnız 24 mm'den büyük çaplarda "
                          "kullanılır. Başka geçme ya da 'auto' (Otomatik) seçin.")

    q = d / spec.hub_outer
    area = math.pi * d * b
    force = slip_force(torque, axial, d)
    k = compliance(q, spec.hub_e, spec.hub_poisson, shaft.e_modulus)
    lost = ROUGHNESS_LOSS * (spec.rz_shaft + spec.rz_hub)
    u_hub = hub_growth(spec.hub_density, omega, d / 2, spec.hub_outer / 2, spec.hub_e, spec.hub_poisson)
    u_shaft = shaft_growth(shaft.density, omega, d / 2, shaft.e_modulus)
    spin = 2.0 * (u_hub - u_shaft)
    p_required = spec.slip_safety * force / (area * mu)
    z_required = p_required * d * k

    def candidate(name: str, lower: float) -> FitCandidate:
        u_min, u_max = lower - zone.it7, lower + zone.it6
        z_min, z_max = max(0.0, u_min - lost - spin), max(0.0, u_max - lost)      # mil dururken dönme kaybı yok
        p_min, p_max = z_min / (d * k), z_max / (d * k)
        weakest = worst(loads, lambda v: shaft_equivalent_stress(p_max, d, v)) if loads else None
        hub, solid = hub_equivalent_stress(p_max, q), shaft_equivalent_stress(p_max, d, weakest)
        return FitCandidate(
            name=name, lower=lower, u_min=u_min, u_max=u_max, z_min=z_min, p_min=p_min,
            slip_safety=area * mu * p_min / force, z_max=z_max, p_max=p_max,
            hub_stress=hub, hub_safety=_safety(spec.hub_yield, hub),
            shaft_stress=solid, shaft_safety=_safety(shaft.yield_strength, solid), shaft_load=weakest,
            temperature=mounting_temperature(u_max, d, spec.hub_expansion),
            press_force=area * mu * p_max)

    candidates = tuple(candidate(name, lower) for name, lower in zip(FITS, zone.lower) if lower is not None)
    if spec.fit is not None:
        chosen = next(c for c in candidates if c.name == spec.fit)
    else:       # dayanım seçime girmez: daha sıkısı gerilmeyi yalnız artırır
        chosen = next((c for c in candidates if _enough(c.slip_safety, spec.slip_safety)), None)

    if chosen is None:
        last = candidates[-1]
        reasons = [f"hiçbir geçme kaymaya yetmiyor (en sıkısı {last.name}: S = "
                   f"{_below(last.slip_safety, spec.slip_safety)})"]
    else:
        reasons = [f"{name} {_below(value, limit)}" for name, value, limit in (
            ("kaymaya karşı emniyet", chosen.slip_safety, spec.slip_safety),
            ("göbek akma emniyeti", chosen.hub_safety, spec.yield_safety),
            ("mil akma emniyeti", chosen.shaft_safety, spec.yield_safety)) if not _enough(value, limit)]
    return PressFitResult(
        spec=spec, x=x, element=element, seat_index=index, seat=seat, diameter=d, zone=zone, shaft=shaft, omega=omega,
        torque=torque, axial=axial, force=force, compliance=k, roughness_loss=lost, hub_growth=u_hub,
        shaft_growth=u_shaft, p_required=p_required, z_required=z_required,
        u_required=z_required + lost + spin, candidates=candidates, fit=chosen.name if chosen is not None else None,
        status=STATUS_FAIL if reasons else STATUS_OK, reasons=tuple(reasons), loads=loads)

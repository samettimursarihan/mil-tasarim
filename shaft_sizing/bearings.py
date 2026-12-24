"""Sabit bilyalı rulman seçimi (yalnız radyal yük). SI birimleri; ömür milyon devir ve saat."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .assembly import GEOM_TOL, DesignError, fits_in_step, mm, num_mm, seat_step_index, sorted_steps
from .models import BearingSpec, ShaftStep

STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"


def life_million_revs(speed_rpm: float, life_hours: float) -> float:
    """L = 60·n·Lh/10⁶ [milyon devir]."""
    return 60.0 * speed_rpm * life_hours / 1e6


def required_dynamic_load(force: float, life_mrev: float) -> float:
    """C_gerekli = F·L^(1/3) [N]."""
    return force * life_mrev ** (1.0 / 3.0)


def actual_life_hours(dynamic_load: float, force: float, speed_rpm: float) -> float:
    """Lh = (C/F)³·10⁶/(60n) [saat]. F = 0 → ∞."""
    if force == 0.0:
        return math.inf
    return (dynamic_load / force) ** 3 * 1e6 / (60.0 * speed_rpm)


def static_safety(static_load: float, force: float) -> float:
    """s0 = C0/F. F = 0 → ∞."""
    return math.inf if force == 0.0 else static_load / force


@dataclass(frozen=True)
class Candidate:
    spec: BearingSpec
    fits: bool
    strong_enough: bool


@dataclass(frozen=True)
class BearingResult:
    label: str                   # 'A' / 'B'
    x: float
    force: float                 # [N]
    seat_index: int
    seat: ShaftStep
    life_mrev: float
    c_required: float            # [N]
    candidates: tuple[Candidate, ...]
    selected: BearingSpec | None
    life_hours: float | None     # seçilen rulmanın gerçek ömrü
    s0: float | None
    status: str
    reasons: tuple[str, ...]

    @property
    def unloaded(self) -> bool:
        return self.force == 0.0


def select_bearing(label: str, x: float, force: float, steps: tuple[ShaftStep, ...],
                   catalog: tuple[BearingSpec, ...], speed_rpm: float, life_hours: float) -> BearingResult:
    """İç çapı uyan, C ≥ C_gerekli ve kademeye sığan rulmanlardan dış çapı en küçük olanı seçer."""
    idx = seat_step_index(steps, x, f"Yatak {label}")
    seat = sorted_steps(steps)[idx]
    same_bore = [b for b in catalog if abs(b.bore - seat.diameter) <= GEOM_TOL]
    if not same_bore:
        bores = sorted({round(b.bore * 1e3, 6) for b in catalog})
        listed = ", ".join(f"{d:g}" for d in bores)
        raise DesignError(f"Yatak {label}: kademe çapı Ø{num_mm(seat.diameter)} mm için katalogda rulman yok. "
                          f"Katalogdaki iç çaplar: {listed} mm.")

    force = abs(force)
    l_mrev = life_million_revs(speed_rpm, life_hours)
    c_req = required_dynamic_load(force, l_mrev)

    candidates = tuple(
        Candidate(b, fits_in_step(seat, x - b.width / 2, x + b.width / 2), b.dynamic_load >= c_req)
        for b in sorted(same_bore, key=lambda b: (b.outer, -b.dynamic_load))
    )
    ok = [c for c in candidates if c.fits and c.strong_enough]
    reasons: list[str] = []
    if ok:
        best = min(ok, key=lambda c: (c.spec.outer, -c.spec.dynamic_load)).spec
        life = actual_life_hours(best.dynamic_load, force, speed_rpm)
        s0 = static_safety(best.static_load, force)
        status = STATUS_OK
        if s0 < 1.0:
            status = STATUS_FAIL
            reasons.append(f"statik emniyet s0 = {s0:.2f} < 1".replace(".", ","))
        return BearingResult(label, x, force, idx, seat, l_mrev, c_req, candidates, best, life, s0,
                             status, tuple(reasons))

    if not any(c.fits for c in candidates):
        narrowest = min(b.width for b in same_bore)
        reasons.append(f"kademeye sığan rulman yok (kademe {mm(seat.start)}–{mm(seat.end)} mm, "
                       f"en dar rulman B = {mm(narrowest)} mm)")
    else:
        best_c = max(c.spec.dynamic_load for c in candidates if c.fits)
        reasons.append(f"C yetersiz: sığan rulmanlarda en büyük C = {best_c:.0f} N < C_gerekli = {c_req:.0f} N")
    return BearingResult(label, x, force, idx, seat, l_mrev, c_req, candidates, None, None, None,
                         STATUS_FAIL, tuple(reasons))

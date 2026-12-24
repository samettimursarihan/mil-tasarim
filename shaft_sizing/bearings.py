"""Rulman seçimi: sabit bilyalı ve silindirik makaralı (NU). SI birimleri; ömür milyon devir ve saat.

Eksenel yük yoksa eşdeğer yük radyal yüktür. Varsa P ve P0 her aday için ayrı bulunur, çünkü e ve Y rulmanın
kendi f0/C0 oranına bağlıdır. Makaralı rulman yalnız serbest yatakta kullanılır, eksenel yük taşımaz.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from .assembly import (
    GEOM_TOL,
    DesignError,
    InputError,
    fits_in_step,
    mm,
    num_mm,
    seat_step_index,
    sorted_steps,
)
from .calculations import worst
from .models import BearingSpec, ShaftStep

STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"
# L = (C/P)^p ve en küçük s0 (V. Temiz, Rulmanlı Yataklar)
LIFE_EXPONENT = 3.0
LIFE_EXPONENTS = {"ball": LIFE_EXPONENT, "roller": 10.0 / 3.0}
STATIC_LIMITS = {"ball": 1.0, "roller": 1.5}
BEARING_KIND_NAMES = {"ball": "sabit bilyalı", "roller": "silindirik makaralı"}
# NU 2 ve 3 serileri (SKF kataloğu)
ROLLER_MIN_LOAD = 0.02                            # gerekli en küçük radyal yük / C
ROLLER_SLOPE_LIMIT = math.radians(4.0 / 60.0)     # iki bilezik arasındaki en büyük eğim, 4′ [rad]
RADIAL_FACTOR = 0.56         # X, Fa/Fr > e iken
# q = f0·Fa/C0 → (q, e, Y), normal boşluk (V. Temiz, Rulmanlı Yataklar)
AXIAL_TABLE = ((0.3, 0.22, 2.0), (0.5, 0.24, 1.8), (0.9, 0.28, 1.6), (1.6, 0.32, 1.4), (3.0, 0.36, 1.2), (6.0, 0.43, 1.0))
TOO_MUCH_AXIAL = "eksenel yük bu rulman için fazla"


def life_million_revs(speed_rpm: float, life_hours: float) -> float:
    """L = 60·n·Lh/10⁶ [milyon devir]."""
    return 60.0 * speed_rpm * life_hours / 1e6


def required_dynamic_load(force: float, life_mrev: float, exponent: float = LIFE_EXPONENT) -> float:
    """C_gerekli = P·L^(1/p) [N]."""
    return force * life_mrev ** (1.0 / exponent)


def actual_life_hours(dynamic_load: float, force: float, speed_rpm: float, exponent: float = LIFE_EXPONENT) -> float:
    """Lh = (C/P)^p·10⁶/(60n) [saat]. P = 0 → ∞."""
    if force == 0.0:
        return math.inf
    return (dynamic_load / force) ** exponent * 1e6 / (60.0 * speed_rpm)


def static_safety(static_load: float, force: float) -> float:
    """s0 = C0/P0. P0 = 0 → ∞."""
    return math.inf if force == 0.0 else static_load / force


class BearingLoad(NamedTuple):
    """Yatağın bir yük durumundaki yükü."""
    ratio: float             # r
    radial: float            # Fr [N]
    axial: float             # Fa [N]


class EquivalentLoad(NamedTuple):
    """Bir rulmanın bir yük durumundaki eşdeğer yükleri. Eksenel yük yoksa q, e ve y 0'dır."""
    load: BearingLoad
    q: float                 # f0·Fa/C0
    e: float
    y: float                 # tablodaki Y
    p: float                 # P [N]
    p0: float                # P0 [N]

    @property
    def combined(self) -> bool:
        """Fa/Fr > e: eksenel yük eşdeğer yüke girer."""
        return self.load.axial > self.e * self.load.radial


def axial_factors(q: float) -> tuple[float, float] | None:
    """(e, Y), doğrusal ara değerle. q < 0,3 ise ilk sütun; q > 6 ise tablo dışı, None."""
    if q > AXIAL_TABLE[-1][0]:
        return None
    if q <= AXIAL_TABLE[0][0]:
        return AXIAL_TABLE[0][1:]
    for (q1, e1, y1), (q2, e2, y2) in zip(AXIAL_TABLE, AXIAL_TABLE[1:]):
        if q <= q2:
            u = (q - q1) / (q2 - q1)
            return e1 + u * (e2 - e1), y1 + u * (y2 - y1)
    return None


def equivalent_load(load: BearingLoad, f0: float | None, static_load: float) -> EquivalentLoad | None:
    """P ve P0. Eksenel yük tablo için fazlaysa (q > 6) None."""
    fr, fa = load.radial, load.axial
    if fa == 0.0:
        return EquivalentLoad(load, 0.0, 0.0, 0.0, fr, fr)
    q = f0 * fa / static_load
    factors = axial_factors(q)
    if factors is None:
        return None
    e, y = factors
    p = max(fr, RADIAL_FACTOR * fr + y * fa) if fa > e * fr else fr
    return EquivalentLoad(load, q, e, y, p, max(fr, 0.6 * fr + 0.5 * fa))


@dataclass(frozen=True)
class Candidate:
    spec: BearingSpec
    fits: bool
    strong_enough: bool
    c_required: float | None = None              # None: eksenel yük bu rulman için fazla
    dynamic: EquivalentLoad | None = None        # P'si en büyük yük durumu
    static: EquivalentLoad | None = None         # P0'ı en büyük yük durumu
    s0: float | None = None

    @property
    def static_ok(self) -> bool:
        """s0 bu rulman türünün sınırını sağlıyor mu? Eksenel yük fazlaysa s0 hesaplanmaz, True."""
        return self.s0 is None or self.s0 >= STATIC_LIMITS[self.spec.kind]


@dataclass(frozen=True)
class BearingResult:
    label: str                   # 'A' / 'B'
    x: float
    force: float                 # en büyük radyal yük [N]
    seat_index: int
    seat: ShaftStep
    life_mrev: float
    c_required: float            # [N]; eksenel yük varsa seçilen (yoksa C'si en büyük) adayınki
    candidates: tuple[Candidate, ...]
    selected: BearingSpec | None
    life_hours: float | None     # seçilen rulmanın gerçek ömrü
    s0: float | None
    status: str
    reasons: tuple[str, ...]
    loads: tuple[BearingLoad, ...] = ()

    @property
    def kind(self) -> str:
        """Rulman türü: 'ball' | 'roller'."""
        return self.candidates[0].spec.kind

    @property
    def unloaded(self) -> bool:
        return self.force == 0.0 and not self.has_axial

    @property
    def has_axial(self) -> bool:
        return any(load.axial for load in self.loads)

    @property
    def governing_load(self) -> BearingLoad:
        """Radyal yükü en büyük olan durum."""
        return worst(self.loads, lambda load: load.radial)

    @property
    def warnings(self) -> tuple[str, ...]:
        """Makaralı rulmanda yük çok küçükse uyarı."""
        if self.kind != "roller" or self.selected is None:
            return ()
        needed = ROLLER_MIN_LOAD * self.selected.dynamic_load
        if self.force >= needed:
            return ()
        force = f"{self.force:.1f}".replace(".", ",")
        return (f"Yatak {self.label}: en büyük yük Fr = {force} N, {self.selected.name} için gerekli en küçük yükten "
                f"(0,02·C = {needed:.0f} N) az. Makaralar kayabilir, bilyalı rulman daha uygun.",)

    @property
    def chosen(self) -> Candidate | None:
        return next((c for c in self.candidates if c.spec is self.selected), None)


def _evaluate(spec: BearingSpec, fits: bool, loads: Sequence[BearingLoad], life_mrev: float) -> Candidate:
    found = [equivalent_load(load, spec.f0, spec.static_load) for load in loads]
    if None in found:
        return Candidate(spec, fits, False)
    dynamic, static = worst(found, lambda v: v.p), worst(found, lambda v: v.p0)
    c_req = required_dynamic_load(dynamic.p, life_mrev, LIFE_EXPONENTS[spec.kind])
    return Candidate(spec, fits, spec.dynamic_load >= c_req, c_req, dynamic, static,
                     static_safety(spec.static_load, static.p0))


def select_bearing(label: str, x: float, force: float, steps: tuple[ShaftStep, ...],
                   catalog: tuple[BearingSpec, ...], speed_rpm: float, life_hours: float,
                   loads: Sequence[BearingLoad] = ()) -> BearingResult:
    """İç çapı uyan, kademeye sığan, C'si ve s0'ı yeten rulmanlardan dış çapı en küçük olanı seçer.

    C'si yeten var ama hiçbirinin s0'ı yetmiyorsa bunlardan C0'ı en büyük olanı seçer, sonuç YETERSİZ olur.
    catalog: tek türden rulmanlar; ömür üssü ve s0 sınırı bu türe göredir.
    loads: yük durumlarındaki radyal ve eksenel yükler; verilmezse yalnız radyal yük `force` vardır.
    """
    idx = seat_step_index(steps, x, f"Yatak {label}")
    seat = sorted_steps(steps)[idx]
    same_bore = [b for b in catalog if abs(b.bore - seat.diameter) <= GEOM_TOL]
    if not same_bore:
        bores = sorted({round(b.bore * 1e3, 6) for b in catalog})
        listed = ", ".join(f"{d:g}" for d in bores)
        kind = f"{BEARING_KIND_NAMES['roller']} " if any(b.kind == "roller" for b in catalog) else ""
        raise DesignError(f"Yatak {label}: kademe çapı Ø{num_mm(seat.diameter)} mm için katalogda {kind}rulman yok. "
                          f"Katalogdaki iç çaplar: {listed} mm.")

    loads = tuple(loads) or (BearingLoad(1.0, abs(force), 0.0),)
    if any(load.axial for load in loads) and (missing := [b.name for b in same_bore if b.f0 is None]):
        raise InputError(f"Yatak {label} eksenel yük taşıyor ama katalogda şu rulmanların 'f0' değeri yok: "
                         f"{', '.join(missing)}. Kataloğa 'f0' ekleyin.")
    l_mrev = life_million_revs(speed_rpm, life_hours)
    candidates = tuple(
        _evaluate(b, fits_in_step(seat, x - b.width / 2, x + b.width / 2), loads, l_mrev)
        for b in sorted(same_bore, key=lambda b: (b.outer, -b.dynamic_load))
    )
    strong = [c for c in candidates if c.fits and c.strong_enough]
    ok = [c for c in strong if c.static_ok]
    fitting = [c for c in candidates if c.fits]
    rated = [c for c in fitting if c.c_required is not None]
    if ok:
        best = min(ok, key=lambda c: (c.spec.outer, -c.spec.dynamic_load))
    elif strong:
        best = max(strong, key=lambda c: c.spec.static_load)
    else:
        best = max(rated or [c for c in candidates if c.c_required is not None],
                   key=lambda c: c.spec.dynamic_load, default=None)
    c_req = best.c_required if best is not None else math.inf
    common = {"label": label, "x": x, "force": max(load.radial for load in loads), "seat_index": idx, "seat": seat,
              "life_mrev": l_mrev, "c_required": c_req, "candidates": candidates, "loads": loads}

    reasons: list[str] = []
    if strong:
        life = actual_life_hours(best.spec.dynamic_load, best.dynamic.p, speed_rpm, LIFE_EXPONENTS[best.spec.kind])
        if not ok:
            limit = STATIC_LIMITS[best.spec.kind]
            digits = 2 if round(best.s0, 2) < limit else 4      # yuvarlanan değer sınıra eşit görünmesin
            reasons.append(f"statik emniyet s0 = {best.s0:.{digits}f} < {limit:g}".replace(".", ","))
        return BearingResult(**common, selected=best.spec, life_hours=life, s0=best.s0,
                             status=STATUS_OK if ok else STATUS_FAIL, reasons=tuple(reasons))

    if not fitting:
        narrowest = min(b.width for b in same_bore)
        reasons.append(f"kademeye sığan rulman yok (kademe {mm(seat.start)}–{mm(seat.end)} mm, "
                       f"en dar rulman B = {mm(narrowest)} mm)")
    elif not rated:
        reasons.append("eksenel yük kademeye sığan rulmanlar için fazla (f0·Fa/C0 > 6)")
    else:
        reasons.append(f"C yetersiz: sığan rulmanlarda en büyük C = {best.spec.dynamic_load:.0f} N < "
                       f"C_gerekli = {c_req:.0f} N")
    return BearingResult(**common, selected=None, life_hours=None, s0=None, status=STATUS_FAIL,
                         reasons=tuple(reasons))

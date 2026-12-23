"""5. aşama: sehim, eğim, kritik devirler ve burulma açısı. SI birimleri.

Mil, Euler-Bernoulli kiriş elemanlarıyla modellenir; yataklar rijit basit mesnettir. Sehim,
dişli kuvvetinin (Ft ve Fr bileşkesi) yönünde artıdır; eğim θ = dy/dx.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np

from .assembly import GEOM_TOL, mm, sorted_steps
from .cad_checks import KIND_WARNING, Notice, num_mm
from .fatigue import MISSING_SUFFIX, STATUS_FAIL
from .models import ShaftInput, ShaftResult, ShaftStep
from .selection import STATUS_OK

MIN_ELEMENTS = 60        # en büyük eleman boyu = mil boyu / MIN_ELEMENTS
MODE_COUNT = 3
NOT_COMPUTED = "rijitlik hesaplanmadı"
LIMIT_TOL = 1e-9         # sınır karşılaştırmalarında bağıl tolerans
RPM = 60.0 / (2.0 * math.pi)


def second_moment(d: float) -> float:
    """I = πd⁴/64; burulmada Ip = 2I."""
    return math.pi * d ** 4 / 64


def area(d: float) -> float:
    return math.pi * d ** 2 / 4


def tr(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def tr_g(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def tr_int(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def sci(value: float, digits: int = 3) -> str:
    """2.879e-4 → 2,879·10⁻⁴"""
    if value == 0:
        return "0"
    mantissa, exponent = f"{value:.{digits}e}".split("e")
    power = str(int(exponent)).translate(str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹"))
    return f"{mantissa.replace('.', ',').replace('-', '−')}·10{power}"


# --------------------------------------------------------------------------- kiriş modeli

@dataclass(frozen=True)
class Beam:
    """Ağ ve sistem matrisleri. Serbestlik sırası: y0, θ0, y1, θ1, …"""
    x: np.ndarray
    stiffness: np.ndarray
    mass: np.ndarray
    free: np.ndarray

    def node(self, position: float) -> int:
        i = int(np.argmin(np.abs(self.x - position)))
        assert abs(self.x[i] - position) <= 2 * GEOM_TOL, "konum bir düğüm değil"
        return i


class Peak(NamedTuple):
    x: float
    value: float


def make_nodes(points: list[float], max_length: float) -> np.ndarray:
    """Verilen noktalar düğüm olur; araları en çok max_length boyunda eşit bölünür."""
    fixed: list[float] = []
    for p in sorted(points):
        if not fixed or p - fixed[-1] > GEOM_TOL:
            fixed.append(p)
    nodes = [fixed[0]]
    for a, b in zip(fixed, fixed[1:]):
        n = max(1, math.ceil((b - a) / max_length - 1e-9))
        nodes += [a + (b - a) * i / n for i in range(1, n)] + [b]
    return np.array(nodes)


def build_beam(steps: tuple[ShaftStep, ...], supports: tuple[float, float], points: list[float],
               e_modulus: float, density: float, masses: list[tuple[float, float]],
               max_length: float | None = None) -> Beam:
    """Rijitlik matrisi ve tutarlı kütle matrisi. masses: (konum, noktasal kütle)."""
    ordered = sorted_steps(steps)
    start, end = ordered[0].start, ordered[-1].end
    if max_length is None:
        max_length = (end - start) / MIN_ELEMENTS
    x = make_nodes([start, end, *(s.end for s in ordered), *supports, *points, *(p for p, _ in masses)], max_length)
    size = 2 * len(x)
    k, m = np.zeros((size, size)), np.zeros((size, size))
    for i, (a, b) in enumerate(zip(x, x[1:])):
        length, middle = b - a, (a + b) / 2
        d = next(s.diameter for s in ordered if s.start <= middle <= s.end)
        l2 = length * length
        dof = slice(2 * i, 2 * i + 4)
        k[dof, dof] += e_modulus * second_moment(d) / length ** 3 * np.array([
            [12, 6 * length, -12, 6 * length],
            [6 * length, 4 * l2, -6 * length, 2 * l2],
            [-12, -6 * length, 12, -6 * length],
            [6 * length, 2 * l2, -6 * length, 4 * l2]])
        m[dof, dof] += density * area(d) * length / 420 * np.array([
            [156, 22 * length, 54, -13 * length],
            [22 * length, 4 * l2, 13 * length, -3 * l2],
            [54, 13 * length, 156, -22 * length],
            [-13 * length, -3 * l2, -22 * length, 4 * l2]])
    fixed = {2 * int(np.argmin(np.abs(x - s))) for s in supports}
    beam = Beam(x, k, m, np.array([i for i in range(size) if i not in fixed]))
    for position, mass in masses:
        i = 2 * beam.node(position)
        m[i, i] += mass
    return beam


def solve_deflection(beam: Beam, loads: list[tuple[float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """K·u = F; düğümlerdeki sehim [m] ve eğim [rad]."""
    force = np.zeros(len(beam.stiffness))
    for position, value in loads:
        force[2 * beam.node(position)] += value
    u = np.zeros_like(force)
    u[beam.free] = np.linalg.solve(beam.stiffness[np.ix_(beam.free, beam.free)], force[beam.free])
    return u[0::2], u[1::2]


def natural_frequencies(beam: Beam, count: int = MODE_COUNT) -> list[float]:
    """En küçük `count` doğal açısal frekans [rad/s].

    K = L·Lᵀ ile L⁻¹·M·L⁻ᵀ matrisinin özdeğerleri 1/ω²'dir. Böylece kütlesiz serbestlikler
    (ör. mil kütlesi sıfır) sorun çıkarmaz; onlara karşılık gelen frekans sonsuzdur.
    """
    index = np.ix_(beam.free, beam.free)
    lower = np.linalg.cholesky(beam.stiffness[index])
    half = np.linalg.solve(lower, beam.mass[index])
    flexibility = np.linalg.solve(lower, half.T)
    values = np.linalg.eigvalsh((flexibility + flexibility.T) / 2)[::-1][:count]
    floor = 1e-12 * max(values[0], 0.0)
    return [1 / math.sqrt(v) if v > floor else math.inf for v in values]


def peaks(beam: Beam, y: np.ndarray, slope: np.ndarray, start: float, end: float) -> tuple[Peak, Peak]:
    """[start, end] aralığında mutlak değerce en büyük sehim ve eğim (eleman içleri dahil)."""
    best_y, best_t = Peak(start, 0.0), Peak(start, 0.0)
    for i, (a, b) in enumerate(zip(beam.x, beam.x[1:])):
        if b <= start + GEOM_TOL or a >= end - GEOM_TOL:
            continue
        length = b - a
        t0, t1 = slope[i] * length, slope[i + 1] * length
        dy = y[i + 1] - y[i]
        # y(s) = c0 + c1·s + c2·s² + c3·s³, s = 0…1
        c0, c1, c2, c3 = y[i], t0, 3 * dy - 2 * t0 - t1, t0 + t1 - 2 * dy
        candidates = [0.0, 1.0]
        inflection = [-c2 / (3 * c3)] if c3 != 0 else []
        disc = c2 * c2 - 3 * c3 * c1
        if disc >= 0:
            q = -(c2 + math.copysign(math.sqrt(disc), c2))
            candidates += [r for r in ([q / (3 * c3)] if c3 != 0 else []) + ([c1 / q] if q != 0 else [])]
        for s in candidates:
            value = c0 + s * (c1 + s * (c2 + s * c3))
            if 0 <= s <= 1 and abs(value) > abs(best_y.value):
                best_y = Peak(float(a + s * length), float(value))
        for s in [0.0, 1.0, *inflection]:
            value = (c1 + s * (2 * c2 + 3 * s * c3)) / length
            if 0 <= s <= 1 and abs(value) > abs(best_t.value):
                best_t = Peak(float(a + s * length), float(value))
    return best_y, best_t


# --------------------------------------------------------------------------- sonuç

@dataclass(frozen=True)
class CriticalSpeed:
    mode: int                    # 1, 2, 3
    speed: float                 # n_kr [d/dk]
    ratio: float                 # n/n_kr
    in_zone: bool

    @property
    def status(self) -> str:
        return STATUS_FAIL if self.in_zone else STATUS_OK


@dataclass(frozen=True)
class TwistSegment:
    start: float
    end: float
    diameter: float
    rate: float                  # T/(G·Ip) [rad/m]

    @property
    def angle(self) -> float:
        return self.rate * (self.end - self.start)


@dataclass(frozen=True)
class StiffnessResult:
    beam: Beam
    y: np.ndarray                # düğümlerde sehim [m]
    slope: np.ndarray            # düğümlerde eğim [rad]
    load: float                  # dişli kuvveti [N]
    span: float                  # yataklar arası l [m]
    y_gear: float
    y_coupling: float
    y_left: Peak                 # A yatağının solunda, yataklar arasında ve B'nin sağında en büyük sehim
    y_span: Peak
    y_right: Peak
    slope_a: float
    slope_b: float
    slope_max: Peak
    deflection_limit: float      # [m]
    slope_limit: float           # [rad]
    speed: float                 # n [d/dk]
    critical: tuple[CriticalSpeed, ...]
    zone: tuple[float, float]
    hand_stiffness: float        # c = F/y [N/m]
    hand_speed: float | None     # yalnız dişli kütlesiyle n_kr [d/dk]; kütle 0 ise None
    twist: tuple[TwistSegment, ...]
    twist_limit: float           # [rad/m]
    twist_diameter: float        # sınırı sağlayan düz mil çapı [m]
    places: tuple[tuple[str, float], ...]   # (ad, konum)

    @property
    def y_max(self) -> Peak:
        return max((self.y_span, self.y_left, self.y_right), key=lambda p: abs(p.value))

    @property
    def angle(self) -> float:
        return sum(s.angle for s in self.twist)

    @property
    def twist_mean(self) -> float:
        return self.angle / sum(s.end - s.start for s in self.twist)

    @property
    def twist_worst(self) -> TwistSegment:
        return max(self.twist, key=lambda s: s.rate)

    @property
    def deflection_ok(self) -> bool:
        return not exceeds(self.y_max.value, self.deflection_limit)

    @property
    def slope_ok(self) -> bool:
        return not exceeds(self.slope_max.value, self.slope_limit)

    @property
    def speed_ok(self) -> bool:
        return not any(c.in_zone for c in self.critical)

    @property
    def twist_ok(self) -> bool:
        return not exceeds(self.twist_worst.rate, self.twist_limit)

    @property
    def status(self) -> str:
        return STATUS_OK if self.deflection_ok and self.slope_ok and self.speed_ok else STATUS_FAIL

    def place(self, x: float) -> str:
        """Konumun adı: 'dişli', 'sağ uç' … ya da 'x = 95,9 mm'."""
        for name, position in self.places:
            if abs(x - position) <= 2 * GEOM_TOL:
                return name
        return f"x = {mm(x)} mm"

    @property
    def reasons(self) -> tuple[str, ...]:
        """YETERSİZ gerekçeleri: hangi sınır, nerede, ne kadar aşıldı."""
        result = []
        y_limit = f"sınır {num_mm(self.deflection_limit)} mm"
        for title, p in (("yataklar arasında", self.y_span), ("A yatağının solunda", self.y_left),
                         ("B yatağının sağında", self.y_right)):
            if exceeds(p.value, self.deflection_limit):
                name = self.place(p.x)
                where = name if name.startswith("x =") else f"{name}, x = {mm(p.x)} mm"
                result.append(f"Rijitlik: {title} sehim {tr(abs(p.value) * 1e3, 4)} mm ({where}), "
                              f"{y_limit}; sınırın {tr(abs(p.value) / self.deflection_limit, 2)} katı")
        slopes = [("A yatağında", self.slope_a), ("B yatağında", self.slope_b)]
        if abs(self.slope_max.value) > max(abs(v) for _, v in slopes) * (1 + 1e-6):
            slopes.append((f"x = {mm(self.slope_max.x)} mm'de", self.slope_max.value))
        for title, value in slopes:
            if exceeds(value, self.slope_limit):
                result.append(f"Rijitlik: {title} eğim {sci(abs(value))} rad, sınır {tr_g(self.slope_limit)} rad; "
                              f"sınırın {tr(abs(value) / self.slope_limit, 2)} katı")
        for c in self.critical:
            if c.in_zone:
                result.append(f"Rijitlik: devir n = {tr_int(self.speed)} d/dk, {c.mode}. kritik devrin "
                              f"({tr_int(c.speed)} d/dk) bölgesinde; n/n_kr = {tr(c.ratio, 3)}, "
                              f"yasak bölge {self.zone_text}")
        return tuple(result)

    @property
    def zone_text(self) -> str:
        return f"{tr_g(self.zone[0])}–{tr_g(self.zone[1])}"

    @property
    def twist_text(self) -> str:
        w = self.twist_worst
        return (f"Burulma: ortalama {tr(self.twist_mean, 4)}, en büyük {tr(w.rate, 4)} rad/m "
                f"(Ø{num_mm(w.diameter)} kademesi); önerilen sınır {tr_g(self.twist_limit)} rad/m.")

    @property
    def notices(self) -> tuple[Notice, ...]:
        result = []
        low, high = self.zone
        first, last = self.critical[0], self.critical[-1]
        if self.speed_ok and first.ratio > high:
            result.append(Notice(KIND_WARNING, (
                f"Mil yol alırken rezonanstan geçer: n = {tr_int(self.speed)} d/dk, birinci kritik devrin "
                f"({tr_int(first.speed)} d/dk) {tr(first.ratio, 2)} katı.")))
        if last.ratio > low:
            result.append(Notice(KIND_WARNING, (
                f"n = {tr_int(self.speed)} d/dk, {last.mode}. kritik devrin {tr_g(low)} katını aşıyor; "
                "daha yüksek modlar kontrol edilmedi.")))
        if not self.twist_ok:
            result.append(Notice(KIND_WARNING, self.twist_text))
        return tuple(result)


def exceeds(value: float, limit: float) -> bool:
    return abs(value) > limit * (1 + LIMIT_TOL)


def twist_segments(steps: tuple[ShaftStep, ...], x1: float, x2: float, torque: float,
                   g_modulus: float) -> tuple[TwistSegment, ...]:
    lo, hi = min(x1, x2), max(x1, x2)
    result = []
    for s in sorted_steps(steps):
        a, b = max(s.start, lo), min(s.end, hi)
        if b - a > GEOM_TOL:
            result.append(TwistSegment(a, b, s.diameter, torque / (g_modulus * 2 * second_moment(s.diameter))))
    return tuple(result)


def analyze_stiffness(inp: ShaftInput, res: ShaftResult, max_length: float | None = None) -> StiffnessResult:
    st, fat = inp.stiffness, inp.fatigue
    if st is None or fat is None:
        raise ValueError("Rijitlik hesabı için 'stiffness' bloğu ve 'fatigue.steps' (kademeler) gerekli.")
    xa, xb, xg, xc = inp.bearing_a_x, inp.bearing_b_x, inp.gear.x, inp.coupling.x
    beam = build_beam(fat.steps, (xa, xb), [xg, xc], st.e_modulus, st.density,
                      [(xg, st.gear_mass), (xc, st.coupling_mass)], max_length)
    load = math.hypot(res.tangential_force, res.radial_force)
    y, slope = solve_deflection(beam, [(xg, load)])
    start, end = float(beam.x[0]), float(beam.x[-1])

    y_left, _ = peaks(beam, y, slope, start, xa)
    y_span, _ = peaks(beam, y, slope, xa, xb)
    y_right, _ = peaks(beam, y, slope, xb, end)
    _, slope_max = peaks(beam, y, slope, start, end)
    slope_a, slope_b = float(slope[beam.node(xa)]), float(slope[beam.node(xb)])
    # Yüksüz konsol uç doğru kalır; en büyük eğim yataktakine eşitse yatağın konumu yazılır.
    for x, value in ((xa, slope_a), (xb, slope_b)):
        if abs(value) >= abs(slope_max.value) * (1 - 1e-6):
            slope_max = Peak(x, value)
            break

    speed = inp.omega * RPM
    low, high = st.critical_low, st.critical_high
    critical = []
    for mode, omega in enumerate(natural_frequencies(beam), start=1):
        ratio = inp.omega / omega
        in_zone = low * (1 - LIMIT_TOL) <= ratio <= high * (1 + LIMIT_TOL)
        critical.append(CriticalSpeed(mode, omega * RPM, ratio, in_zone))

    y_gear = float(y[beam.node(xg)])
    hand_stiffness = load / y_gear
    torque = res.torque
    return StiffnessResult(
        beam=beam, y=y, slope=slope, load=load, span=xb - xa,
        y_gear=y_gear, y_coupling=float(y[beam.node(xc)]),
        y_left=y_left, y_span=y_span, y_right=y_right,
        slope_a=slope_a, slope_b=slope_b, slope_max=slope_max,
        deflection_limit=st.deflection_ratio * (xb - xa), slope_limit=st.slope_limit,
        speed=speed, critical=tuple(critical), zone=(low, high),
        hand_stiffness=hand_stiffness,
        hand_speed=math.sqrt(hand_stiffness / st.gear_mass) * RPM if st.gear_mass > 0 else None,
        twist=twist_segments(fat.steps, xg, xc, torque, st.g_modulus), twist_limit=st.twist_limit,
        twist_diameter=(32 * torque / (math.pi * st.g_modulus * st.twist_limit)) ** 0.25,
        places=(("A yatağı", xa), ("B yatağı", xb), ("dişli", xg), ("kaplin", xc), ("sol uç", start),
                ("sağ uç", end)),
    )


def mark_not_computed(overall: str) -> str:
    """Genel sonuca 'rijitlik hesaplanmadı' ekini koyar."""
    if overall.endswith(")"):
        return f"{overall[:-1]}, {NOT_COMPUTED})"
    return f"{overall} ({NOT_COMPUTED})"


def combine_overall(base: str, stiffness: StiffnessResult | None) -> str:
    """Önceki aşamaların genel sonucuna rijitlik kararını katar; '(eksik kesit var)' eki korunur."""
    if stiffness is None or stiffness.status != STATUS_FAIL:
        return base
    return STATUS_FAIL + (MISSING_SUFFIX if base.endswith(MISSING_SUFFIX) else "")

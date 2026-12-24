"""5. aşama: sehim, eğim, kritik devirler ve burulma açısı. SI birimleri.

Mil, kayma şekil değişimini ve kesitlerin dönme eylemsizliğini içeren Timoshenko kiriş elemanlarıyla
modellenir; kayma etkisi kapatılırsa basit kiriş teorisi (Euler-Bernoulli) kullanılır. Yataklar rijit
basit mesnettir. Sehim, dişli kuvvetinin (Ft ve Fr bileşkesi) yönünde artıdır; eğim θ kesitin dönmesidir.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np

from .assembly import GEOM_TOL, mm, num_mm, sorted_steps
from .cad_checks import KIND_WARNING, Notice
from .fatigue import MISSING_SUFFIX, STATUS_FAIL
from .models import ShaftInput, ShaftResult, ShaftStep
from .selection import STATUS_OK

MIN_ELEMENTS = 120       # en büyük eleman boyu = mil boyu / MIN_ELEMENTS
MODE_COUNT = 3
BANDWIDTH = 3            # bir serbestlik en çok 3 sıra ötedekine bağlıdır (komşu düğümün eğimi)
NOT_COMPUTED = "rijitlik hesaplanmadı"
LIMIT_TOL = 1e-9         # sınır karşılaştırmalarında bağıl tolerans
RPM = 60.0 / (2.0 * math.pi)


def second_moment(d: float) -> float:
    """I = πd⁴/64; burulmada Ip = 2I."""
    return math.pi * d ** 4 / 64


def area(d: float) -> float:
    return math.pi * d ** 2 / 4


def poisson_ratio(e_modulus: float, g_modulus: float) -> float:
    """ν = E/(2G) − 1."""
    return e_modulus / (2 * g_modulus) - 1


def shear_coefficient(nu: float) -> float:
    """Dolu dairesel kesitin kayma katsayısı κ = 6(1+ν)/(7+6ν)."""
    return 6 * (1 + nu) / (7 + 6 * nu)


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
    shear: np.ndarray            # elemanların kayma sayısı φ; basit kiriş teorisinde 0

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


def element_matrices(d: float, length: float, e_modulus: float, density: float,
                     g_modulus: float | None) -> tuple[np.ndarray, np.ndarray, float]:
    """Elemanın (rijitlik matrisi, tutarlı kütle matrisi, φ) değerleri.

    φ = 12EI/(κ·G·A·L²). g_modulus None ise basit kiriş teorisi: φ = 0, dönme eylemsizliği yok.
    """
    inertia, l2 = second_moment(d), length * length
    f = 0.0
    if g_modulus is not None:
        kappa = shear_coefficient(poisson_ratio(e_modulus, g_modulus))
        f = 12 * e_modulus * inertia / (kappa * g_modulus * area(d) * l2)
    k = e_modulus * inertia / (length ** 3 * (1 + f)) * np.array([
        [12, 6 * length, -12, 6 * length],
        [6 * length, (4 + f) * l2, -6 * length, (2 - f) * l2],
        [-12, -6 * length, 12, -6 * length],
        [6 * length, (2 - f) * l2, -6 * length, (4 + f) * l2]])

    a = 13 / 35 + 7 * f / 10 + f ** 2 / 3
    b = (11 / 210 + 11 * f / 120 + f ** 2 / 24) * length
    c = 9 / 70 + 3 * f / 10 + f ** 2 / 6
    e = (13 / 420 + 3 * f / 40 + f ** 2 / 24) * length
    g = (1 / 105 + f / 60 + f ** 2 / 120) * l2
    h = (1 / 140 + f / 60 + f ** 2 / 120) * l2
    m = density * area(d) * length / (1 + f) ** 2 * np.array([
        [a, b, c, -e],
        [b, g, e, -h],
        [c, e, a, -b],
        [-e, -h, -b, g]])
    if g_modulus is not None:       # kesitlerin dönme eylemsizliği
        p = 6 / 5
        q = (1 / 10 - f / 2) * length
        r = (2 / 15 + f / 6 + f ** 2 / 3) * l2
        s = (1 / 30 + f / 6 - f ** 2 / 6) * l2
        m += density * inertia / (length * (1 + f) ** 2) * np.array([
            [p, q, -p, q],
            [q, r, -q, -s],
            [-p, -q, p, -q],
            [q, -s, -q, r]])
    return k, m, f


def build_beam(steps: tuple[ShaftStep, ...], supports: tuple[float, float], points: list[float],
               e_modulus: float, density: float, masses: list[tuple[float, float]],
               max_length: float | None = None, g_modulus: float | None = None) -> Beam:
    """Rijitlik matrisi ve tutarlı kütle matrisi. masses: (konum, noktasal kütle).

    g_modulus verilirse kayma etkisi hesaba katılır, verilmezse basit kiriş teorisi kullanılır.
    """
    ordered = sorted_steps(steps)
    start, end = ordered[0].start, ordered[-1].end
    if max_length is None:
        max_length = (end - start) / MIN_ELEMENTS
    x = make_nodes([start, end, *(s.end for s in ordered), *supports, *points, *(p for p, _ in masses)], max_length)
    size = 2 * len(x)
    k, m = np.zeros((size, size)), np.zeros((size, size))
    shear = np.zeros(len(x) - 1)
    for i, (a, b) in enumerate(zip(x, x[1:])):
        middle = (a + b) / 2
        d = next(s.diameter for s in ordered if s.start <= middle <= s.end)
        dof = slice(2 * i, 2 * i + 4)
        ke, me, shear[i] = element_matrices(d, b - a, e_modulus, density, g_modulus)
        k[dof, dof] += ke
        m[dof, dof] += me
    fixed = {2 * int(np.argmin(np.abs(x - s))) for s in supports}
    beam = Beam(x, k, m, np.array([i for i in range(size) if i not in fixed]), shear)
    for position, mass in masses:
        i = 2 * beam.node(position)
        m[i, i] += mass
    return beam


def solve_lower(lower: np.ndarray, rhs: np.ndarray) -> np.ndarray:
    """L·x = b; L bantlı alt üçgen matris. Genel çözücüden çok daha hızlıdır."""
    x = np.array(rhs, dtype=float)
    for i in range(len(x)):
        j = max(0, i - BANDWIDTH)
        x[i] = (x[i] - lower[i, j:i] @ x[j:i]) / lower[i, i]
    return x


def solve_deflection(beam: Beam, loads: list[tuple[float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """K·u = F, K = L·Lᵀ; düğümlerdeki sehim [m] ve eğim [rad]."""
    force = np.zeros(len(beam.stiffness))
    for position, value in loads:
        force[2 * beam.node(position)] += value
    u = np.zeros_like(force)
    lower = np.linalg.cholesky(beam.stiffness[np.ix_(beam.free, beam.free)])
    half = solve_lower(lower, force[beam.free])
    u[beam.free] = solve_lower(lower.T[::-1, ::-1], half[::-1])[::-1]     # üst üçgen: sıra ters çevrilir
    return u[0::2], u[1::2]


def natural_frequencies(beam: Beam, count: int = MODE_COUNT) -> list[float]:
    """En küçük `count` doğal açısal frekans [rad/s].

    K = L·Lᵀ ile L⁻¹·M·L⁻ᵀ matrisinin özdeğerleri 1/ω²'dir. Böylece kütlesiz serbestlikler
    (ör. mil kütlesi sıfır) sorun çıkarmaz; onlara karşılık gelen frekans sonsuzdur.
    """
    index = np.ix_(beam.free, beam.free)
    lower = np.linalg.cholesky(beam.stiffness[index])
    half = solve_lower(lower, beam.mass[index])
    flexibility = solve_lower(lower, half.T)
    values = np.linalg.eigvalsh((flexibility + flexibility.T) / 2)[::-1][:count]
    floor = 1e-12 * max(values[0], 0.0)
    return [1 / math.sqrt(v) if v > floor else math.inf for v in values]


def element_curves(beam: Beam, y: np.ndarray, slope: np.ndarray, i: int) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """i. elemanın içinde y(u) ve θ(u) polinomlarının katsayıları (u = 0…1, artan üs sırasıyla)."""
    length, f = beam.x[i + 1] - beam.x[i], beam.shear[i]
    t1, t2 = slope[i] * length, slope[i + 1] * length
    dy, m = y[i + 1] - y[i], 1 / (1 + f)
    return ((y[i], m * (f * dy + (1 + f / 2) * t1 - f / 2 * t2),
             m * (3 * dy - (2 + f / 2) * t1 - (1 - f / 2) * t2), m * (t1 + t2 - 2 * dy)),
            (slope[i], m * (6 * dy - (4 + f) * t1 - (2 - f) * t2) / length, m * (3 * (t1 + t2) - 6 * dy) / length))


def evaluate(coefficients: Sequence[float], u):
    """Polinomun u'daki değeri (sayı ya da dizi)."""
    value = 0.0
    for c in reversed(coefficients):
        value = value * u + c
    return value


def stationary_points(coefficients: Sequence[float]) -> list[float]:
    """İkinci ya da üçüncü derece polinomda türevin 0 ile 1 arasındaki kökleri."""
    _, c1, c2, c3 = (*coefficients, 0.0)[:4]
    disc = c2 * c2 - 3 * c3 * c1
    if disc < 0:
        return []
    q = -(c2 + math.copysign(math.sqrt(disc), c2))
    roots = ([q / (3 * c3)] if c3 != 0 else []) + ([c1 / q] if q != 0 else [])
    return [u for u in roots if 0 <= u <= 1]


def peaks(beam: Beam, y: np.ndarray, slope: np.ndarray, start: float, end: float) -> tuple[Peak, Peak]:
    """[start, end] aralığında mutlak değerce en büyük sehim ve eğim (eleman içleri dahil)."""
    best = [Peak(start, 0.0), Peak(start, 0.0)]
    for i, (a, b) in enumerate(zip(beam.x, beam.x[1:])):
        if b <= start + GEOM_TOL or a >= end - GEOM_TOL:
            continue
        for j, curve in enumerate(element_curves(beam, y, slope, i)):
            for u in (0.0, 1.0, *stationary_points(curve)):
                value = evaluate(curve, u)
                if abs(value) > abs(best[j].value):
                    best[j] = Peak(float(a + u * (b - a)), float(value))
    return best[0], best[1]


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


class Bending(NamedTuple):
    """Bir kiriş modelinin sehim ve titreşim çözümü."""
    beam: Beam
    y: np.ndarray                # düğümlerde sehim [m]
    slope: np.ndarray            # düğümlerde kesit dönmesi [rad]
    y_left: Peak                 # A yatağının solunda, yataklar arasında ve B'nin sağında en büyük sehim
    y_span: Peak
    y_right: Peak
    frequencies: list[float]     # [rad/s]

    @property
    def y_max(self) -> Peak:
        return max((self.y_span, self.y_left, self.y_right), key=lambda p: abs(p.value))


class SimpleBeam(NamedTuple):
    """Karşılaştırma için basit kiriş teorisinin sonuçları."""
    y_gear: float
    y_max: Peak
    first_speed: float           # n_kr1 [d/dk]


@dataclass(frozen=True)
class StiffnessResult:
    bending: Bending
    simple: SimpleBeam | None    # kayma etkisi kapalıysa None
    load: float                  # dişli kuvveti [N]
    span: float                  # yataklar arası l [m]
    y_gear: float
    y_coupling: float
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
    def beam(self) -> Beam:
        return self.bending.beam

    @property
    def y(self) -> np.ndarray:
        return self.bending.y

    @property
    def slope(self) -> np.ndarray:
        return self.bending.slope

    @property
    def y_left(self) -> Peak:
        return self.bending.y_left

    @property
    def y_span(self) -> Peak:
        return self.bending.y_span

    @property
    def y_right(self) -> Peak:
        return self.bending.y_right

    @property
    def y_max(self) -> Peak:
        return self.bending.y_max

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


def solve_bending(inp: ShaftInput, load: float, shear: bool, max_length: float | None = None) -> Bending:
    """Sehim ve doğal frekanslar. shear False ise basit kiriş teorisi."""
    st, fat = inp.stiffness, inp.fatigue
    xa, xb, xg, xc = inp.bearing_a_x, inp.bearing_b_x, inp.gear.x, inp.coupling.x
    beam = build_beam(fat.steps, (xa, xb), [xg, xc], st.e_modulus, st.density,
                      [(xg, st.gear_mass), (xc, st.coupling_mass)], max_length, st.g_modulus if shear else None)
    y, slope = solve_deflection(beam, [(xg, load)])
    borders = (float(beam.x[0]), xa, xb, float(beam.x[-1]))
    parts = (peaks(beam, y, slope, a, b)[0] for a, b in zip(borders, borders[1:]))
    return Bending(beam, y, slope, *parts, natural_frequencies(beam))


def analyze_stiffness(inp: ShaftInput, res: ShaftResult, max_length: float | None = None) -> StiffnessResult:
    st, fat = inp.stiffness, inp.fatigue
    if st is None or fat is None:
        raise ValueError("Rijitlik hesabı için 'stiffness' bloğu ve 'fatigue.steps' (kademeler) gerekli.")
    xa, xb, xg, xc = inp.bearing_a_x, inp.bearing_b_x, inp.gear.x, inp.coupling.x
    load = math.hypot(res.tangential_force, res.radial_force)
    bending = solve_bending(inp, load, st.shear_deformation, max_length)
    beam, y, slope = bending.beam, bending.y, bending.slope
    start, end = float(beam.x[0]), float(beam.x[-1])
    simple = None
    if st.shear_deformation:
        other = solve_bending(inp, load, False, max_length)
        simple = SimpleBeam(float(other.y[other.beam.node(xg)]), other.y_max, other.frequencies[0] * RPM)

    _, slope_max = peaks(beam, y, slope, start, end)
    slope_a, slope_b = float(slope[beam.node(xa)]), float(slope[beam.node(xb)])
    # Yüksüz uç doğru kalır, eğim orada değişmez; en büyük eğim yatakta ya da dişlide başlıyorsa o konum yazılır.
    for x, value in ((xa, slope_a), (xb, slope_b), (xg, float(slope[beam.node(xg)]))):
        if abs(value) >= abs(slope_max.value) * (1 - 1e-6):
            slope_max = Peak(x, value)
            break

    speed = inp.omega * RPM
    low, high = st.critical_low, st.critical_high
    critical = []
    for mode, omega in enumerate(bending.frequencies, start=1):
        ratio = inp.omega / omega
        in_zone = low * (1 - LIMIT_TOL) <= ratio <= high * (1 + LIMIT_TOL)
        critical.append(CriticalSpeed(mode, omega * RPM, ratio, in_zone))

    y_gear = float(y[beam.node(xg)])
    hand_stiffness = load / y_gear
    torque = res.torque
    return StiffnessResult(
        bending=bending, simple=simple, load=load, span=xb - xa,
        y_gear=y_gear, y_coupling=float(y[beam.node(xc)]),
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

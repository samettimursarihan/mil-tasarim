"""5. aşama: sehim, eğim, kritik devirler ve burulma açısı. SI birimleri.

Mil, kayma şekil değişimini ve kesitlerin dönme eylemsizliğini içeren Timoshenko kiriş elemanlarıyla
modellenir; kayma etkisi kapatılırsa basit kiriş teorisi (Euler-Bernoulli) kullanılır. Yataklar rijit
basit mesnettir. Eğim θ kesitin dönmesidir.

Bütün kuvvetler tek düzlemdeyse sehim ve eğim o düzlemde işaretli verilir (artı: ilk kuvvetin yönü). Değilse
düşey ve yatay düzlem ayrı çözülür, sonuçlar bileşkenin büyüklüğüdür. Her yük durumu ayrı çözülür; raporlanan
ve sınırla karşılaştırılan değer durumların en büyüğüdür.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

import numpy as np

from .assembly import GEOM_TOL, mm, num_mm, sorted_steps
from .bearings import ROLLER_SLOPE_LIMIT
from .cad_checks import KIND_WARNING, Notice
from .calculations import worst
from .elements import element_names
from .fatigue import MISSING_SUFFIX, STATUS_FAIL
from .models import PointForce, ShaftInput, ShaftResult, ShaftStep
from .selection import STATUS_OK
from .spline import step_profiles, strength_steps

MIN_ELEMENTS = 120       # en büyük eleman boyu = mil boyu / MIN_ELEMENTS
MODE_COUNT = 3
BANDWIDTH = 3            # bir serbestlik en çok 3 sıra ötedekine bağlıdır (komşu düğümün eğimi)
NOT_COMPUTED = "rijitlik hesaplanmadı"
LIMIT_TOL = 1e-9         # sınır karşılaştırmalarında bağıl tolerans
PLANE_TOL = 1e-9         # iki vektör arasındaki açının sinüsü bundan küçükse aynı düzlemdedirler
SAMPLES = 17             # bileşke eğrinin en büyüğü aranırken eleman başına örnek sayısı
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
    ratio: float = 1.0           # hangi yük durumu (r = T/T_max)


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


def solve_deflection(beam: Beam, loads: Sequence[tuple[float, float]],
                     couples: Sequence[tuple[float, float]] = ()) -> tuple[np.ndarray, np.ndarray]:
    """K·u = F, K = L·Lᵀ; düğümlerdeki sehim [m] ve eğim [rad].

    couples: (konum, ΔM) çiftleri; ΔM eğilme momentindeki sıçramadır, dönme serbestliğine −ΔM olarak girer.
    """
    force = np.zeros(len(beam.stiffness))
    for position, value in loads:
        force[2 * beam.node(position)] += value
    for position, value in couples:
        force[2 * beam.node(position) + 1] -= value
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


def resultant_peaks(beam: Beam, parts: Sequence[tuple[np.ndarray, np.ndarray]], start: float,
                    end: float) -> tuple[Peak, Peak]:
    """[start, end] aralığında iki düzlemdeki sehmin ve eğimin bileşkesi en çok nerede, ne kadar?

    Bileşke polinom değildir: elemanlar örneklenir, en büyüğe yakın örneklerin çevresi altın oranla daraltılır.
    """
    inside = [i for i, (a, b) in enumerate(zip(beam.x, beam.x[1:])) if b > start + GEOM_TOL and a < end - GEOM_TOL]
    if not inside:
        return Peak(start, 0.0), Peak(start, 0.0)
    curves = [[element_curves(beam, y, slope, i) for y, slope in parts] for i in inside]
    u = np.linspace(0.0, 1.0, SAMPLES)
    result = []
    for j in range(2):
        def size(row, t):
            return np.sqrt(sum(evaluate(plane[j], t) ** 2 for plane in curves[row]))
        sampled = np.array([size(row, u) for row in range(len(inside))])
        top, best = float(sampled.max()), Peak(start, 0.0)
        if top == 0.0:
            result.append(best)
            continue
        for row in np.nonzero(sampled.max(axis=1) >= 0.98 * top)[0]:
            k = int(np.argmax(sampled[row]))
            low, high = u[max(k - 1, 0)], u[min(k + 1, SAMPLES - 1)]
            place = golden_maximum(lambda t, row=row: size(row, t), low, high)
            a, b = beam.x[inside[row]], beam.x[inside[row] + 1]
            for t in (u[k], place):
                value = float(size(row, t))
                if value > best.value:
                    best = Peak(float(a + t * (b - a)), value)
        result.append(best)
    return result[0], result[1]


def golden_maximum(f, low: float, high: float) -> float:
    """Tek tepeli f'nin [low, high] aralığında en büyük olduğu yer."""
    g = (math.sqrt(5.0) - 1.0) / 2.0
    c, d = high - g * (high - low), low + g * (high - low)
    fc, fd = f(c), f(d)
    while high - low > 1e-9:
        if fc >= fd:
            high, d, fd = d, c, fc
            c = high - g * (high - low)
            fc = f(c)
        else:
            low, c, fc = c, d, fd
            d = low + g * (high - low)
            fd = f(d)
    return (low + high) / 2.0


# --------------------------------------------------------------------------- yük durumları

def plane_direction(forces: Sequence[PointForce]) -> tuple[float, float] | None:
    """Mile dik bütün kuvvetler ve ΔM'ler aynı düzlemdeyse ilk kuvvetin birim vektörü (y, z), değilse None."""
    vectors = [(f.fy, f.fz) for f in forces] + [(f.my, f.mz) for f in forces]
    vectors = [v for v in vectors if v != (0.0, 0.0)]
    if not vectors:
        return 1.0, 0.0
    size = math.hypot(*vectors[0])
    uy, uz = vectors[0][0] / size, vectors[0][1] / size
    if any(abs(vy * uz - vz * uy) > PLANE_TOL * math.hypot(vy, vz) for vy, vz in vectors):
        return None
    return uy, uz


@dataclass(frozen=True)
class CaseBending:
    """Bir yük durumunun sehim ve eğimi. İki düzlemde değerler bileşkenin büyüklüğüdür."""
    ratio: float                 # r
    beam: Beam
    parts: tuple[tuple[np.ndarray, np.ndarray], ...]     # düğümlerde (sehim, eğim); tek düzlemde bir çift,
    #                                                      iki düzlemde (düşey, yatay) iki çift
    direction: tuple[float, float] | None    # tek düzlemde artı yön (y, z)
    y_elements: tuple[Peak, Peak]
    y_left: Peak                 # A yatağının solunda, yataklar arasında ve B'nin sağında en büyük sehim
    y_span: Peak
    y_right: Peak
    slope_a: Peak
    slope_b: Peak
    slope_max: Peak

    def components(self, quantity: int, x: float) -> tuple[float, ...]:
        """x düğümünde sehmin (0) ya da eğimin (1) bileşenleri."""
        node = self.beam.node(x)
        return tuple(float(part[quantity][node]) for part in self.parts)

    def deflection_at(self, x: float) -> tuple[float, ...]:
        """Sehmin bileşenleri; x düğüm olmak zorunda değil."""
        i = min(max(int(np.searchsorted(self.beam.x, x)) - 1, 0), len(self.beam.x) - 2)
        u = (x - self.beam.x[i]) / (self.beam.x[i + 1] - self.beam.x[i])
        return tuple(float(evaluate(element_curves(self.beam, *part, i)[0], u)) for part in self.parts)

    @property
    def y_max(self) -> Peak:
        return max((self.y_span, self.y_left, self.y_right), key=lambda p: abs(p.value))


def solve_case(beam: Beam, ratio: float, forces: Sequence[PointForce], direction: tuple[float, float] | None,
               bearings: tuple[float, float], elements: tuple[float, float]) -> CaseBending:
    """direction: tek düzlemli çözümde artı yön; None ise düşey ve yatay düzlem ayrı çözülür."""
    if direction is None:
        parts = tuple(solve_deflection(beam, [(f.x, getattr(f, force)) for f in forces],
                                       [(f.x, getattr(f, couple)) for f in forces])
                      for force, couple in (("fy", "my"), ("fz", "mz")))
    else:
        def signed(a: float, b: float) -> float:
            return math.copysign(math.hypot(a, b), a * direction[0] + b * direction[1])
        parts = (solve_deflection(beam, [(f.x, signed(f.fy, f.fz)) for f in forces],
                                  [(f.x, signed(f.my, f.mz)) for f in forces]),)

    def between(start: float, end: float) -> tuple[Peak, Peak]:
        found = peaks(beam, *parts[0], start, end) if len(parts) == 1 else resultant_peaks(beam, parts, start, end)
        return tuple(p._replace(ratio=ratio) for p in found)

    def at(quantity: int, x: float) -> Peak:
        values = [float(part[quantity][beam.node(x)]) for part in parts]
        return Peak(x, values[0] if len(values) == 1 else math.hypot(*values), ratio)

    xa, xb = bearings
    start, end = float(beam.x[0]), float(beam.x[-1])
    _, slope_max = between(start, end)
    # Yüksüz uç doğru kalır, eğim orada değişmez; en büyük eğim yatakta ya da elemanda başlıyorsa o konum yazılır.
    for x in (xa, xb, *elements):
        if abs(at(1, x).value) >= abs(slope_max.value) * (1 - 1e-6):
            slope_max = at(1, x)
            break
    return CaseBending(ratio, beam, parts, direction, tuple(at(0, x) for x in elements),
                       between(start, xa)[0], between(xa, xb)[0], between(xb, end)[0], at(1, xa), at(1, xb), slope_max)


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
    profile: str = ""            # kamalı kademede kama profili; diameter o zaman iç çaptır

    @property
    def angle(self) -> float:
        return self.rate * (self.end - self.start)

    @property
    def place(self) -> str:
        """'Ø35 kademesi' ya da '6×26×30 kademesi'."""
        return f"{self.profile or f'Ø{num_mm(self.diameter)}'} kademesi"


class SimpleBeam(NamedTuple):
    """Karşılaştırma için basit kiriş teorisinin sonuçları."""
    y_gear: float                # karşılaştırılan elemanda sehim
    y_max: Peak
    first_speed: float           # n_kr1 [d/dk]


@dataclass(frozen=True)
class StiffnessResult:
    beam: Beam
    cases: tuple[CaseBending, ...]   # yük durumları, ilki r = 1
    simple: SimpleBeam | None    # kayma etkisi kapalıysa None
    load: float                  # ilk kuvvetin büyüklüğü [N]
    span: float                  # yataklar arası l [m]
    deflection_limit: float      # [m]
    slope_limit: float           # [rad]
    speed: float                 # n [d/dk]
    critical: tuple[CriticalSpeed, ...]
    zone: tuple[float, float]
    hand_index: int | None       # el kontrolünün yapıldığı eleman (0, 1); dişli ve kasnak yoksa None
    hand_stiffness: float | None # c = 1/δ₁₁: o noktadaki birim kuvvetin aynı noktadaki sehmi [N/m]
    hand_speed: float | None     # yalnız o elemanın kütlesiyle n_kr [d/dk]; kütle 0 ise None
    twist: tuple[TwistSegment, ...]
    twist_limit: float           # [rad/m]
    twist_diameter: float        # sınırı sağlayan düz mil çapı [m]
    names: tuple[str, str]       # elemanların adları
    kinds: tuple[str, str]
    places: tuple[tuple[str, float], ...]   # (ad, konum)
    roller_at: str | None = None            # makaralı rulmanın yatağı: 'A' | 'B'; yoksa None

    @property
    def two_planes(self) -> bool:
        """Kuvvetler tek düzlemde değil: değerler bileşkenin büyüklüğü."""
        return len(self.cases[0].parts) > 1

    def _worst(self, name: str) -> Peak:
        """Yük durumlarının mutlak değerce en büyüğü."""
        return worst([getattr(c, name) for c in self.cases], lambda p: abs(p.value))

    @property
    def y_elements(self) -> tuple[Peak, Peak]:
        return tuple(worst([c.y_elements[i] for c in self.cases], lambda p: abs(p.value)) for i in (0, 1))

    @property
    def main_index(self) -> int:
        """İlk dişli ya da kasnak; ikisi de yoksa ilk eleman."""
        return next((i for i, k in enumerate(self.kinds) if k != "coupling"), 0)

    @property
    def y_gear(self) -> float:
        """İlk dişlideki sehim; dişli yoksa ilk elemandaki."""
        return self.y_elements[self.kinds.index("gear") if "gear" in self.kinds else 0].value

    @property
    def y_coupling(self) -> float:
        """İlk kaplindeki sehim; kaplin yoksa ikinci elemandaki."""
        return self.y_elements[self.kinds.index("coupling") if "coupling" in self.kinds else 1].value

    @property
    def y_left(self) -> Peak:
        return self._worst("y_left")

    @property
    def y_span(self) -> Peak:
        return self._worst("y_span")

    @property
    def y_right(self) -> Peak:
        return self._worst("y_right")

    @property
    def y_max(self) -> Peak:
        return max((self.y_span, self.y_left, self.y_right), key=lambda p: abs(p.value))

    @property
    def at_a(self) -> Peak:
        """A yatağında eğim."""
        return self._worst("slope_a")

    @property
    def at_b(self) -> Peak:
        return self._worst("slope_b")

    @property
    def slope_a(self) -> float:
        return self.at_a.value

    @property
    def slope_b(self) -> float:
        return self.at_b.value

    @property
    def slope_max(self) -> Peak:
        return self._worst("slope_max")

    def case(self, ratio: float) -> CaseBending:
        return next(c for c in self.cases if c.ratio == ratio)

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
                where += ratio_text(p.ratio)
                result.append(f"Rijitlik: {title} sehim {tr(abs(p.value) * 1e3, 4)} mm ({where}), "
                              f"{y_limit}; sınırın {tr(abs(p.value) / self.deflection_limit, 2)} katı")
        slopes = [("A yatağında", self.at_a), ("B yatağında", self.at_b)]
        if abs(self.slope_max.value) > max(abs(p.value) for _, p in slopes) * (1 + 1e-6):
            slopes.append((f"x = {mm(self.slope_max.x)} mm'de", self.slope_max))
        for title, p in slopes:
            if exceeds(p.value, self.slope_limit):
                result.append(f"Rijitlik: {title} eğim {sci(abs(p.value))} rad{ratio_text(p.ratio)}, "
                              f"sınır {tr_g(self.slope_limit)} rad; "
                              f"sınırın {tr(abs(p.value) / self.slope_limit, 2)} katı")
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
                f"({w.place}); önerilen sınır {tr_g(self.twist_limit)} rad/m.")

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
        if self.roller_at is not None:
            p = self.at_a if self.roller_at == "A" else self.at_b
            if exceeds(p.value, ROLLER_SLOPE_LIMIT):
                result.append(Notice(KIND_WARNING, (
                    f"Yatak {self.roller_at}: eğim {sci(abs(p.value))} rad{ratio_text(p.ratio)}, NU tipi rulmanın "
                    f"kaldırdığı 4′ ({sci(ROLLER_SLOPE_LIMIT)} rad) eğimi aşıyor.")))
        return tuple(result)


def ratio_text(ratio: float) -> str:
    """Tam tork dışındaki yük durumunun adı: ', r = −1'; r = 1 ise boş."""
    return "" if ratio == 1 else f", r = {tr_g(ratio)}".replace("-", "−")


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


def shaft_twist(inp: ShaftInput, torque: float) -> tuple[TwistSegment, ...]:
    """İki eleman arasındaki burulma; kamalı kademede iç çapla."""
    x1, x2 = (e.x for e in inp.elements)
    segments = twist_segments(strength_steps(inp), x1, x2, torque, inp.stiffness.g_modulus)
    splined = [(s, p.name) for s, p in step_profiles(inp) if p is not None]
    return tuple(replace(t, profile=next((name for s, name in splined if s.start - GEOM_TOL <= t.start
                                          and t.end <= s.end + GEOM_TOL), "")) for t in segments)


def solve_bending(inp: ShaftInput, res: ShaftResult, shear: bool,
                  max_length: float | None = None) -> tuple[Beam, tuple[CaseBending, ...], list[float]]:
    """Kiriş modeli, yük durumlarının sehimleri ve doğal frekanslar. shear False ise basit kiriş teorisi."""
    st = inp.stiffness
    bearings, elements = (inp.bearing_a_x, inp.bearing_b_x), tuple(e.x for e in inp.elements)
    beam = build_beam(strength_steps(inp), bearings, [*elements, *(e.x for e in inp.extra_loads)], st.e_modulus, st.density,
                      list(zip(elements, st.masses)), max_length, st.g_modulus if shear else None)
    directions = [plane_direction(c.forces) for c in res.cases]
    if None in directions:          # durumlardan biri bile iki düzlemliyse hepsi bileşenleriyle çözülür
        directions = [None] * len(directions)
    cases = tuple(solve_case(beam, c.ratio, c.forces, d, bearings, elements) for c, d in zip(res.cases, directions))
    return beam, cases, natural_frequencies(beam)


def analyze_stiffness(inp: ShaftInput, res: ShaftResult, max_length: float | None = None) -> StiffnessResult:
    st, fat = inp.stiffness, inp.fatigue
    if st is None or fat is None:
        raise ValueError("Rijitlik hesabı için 'stiffness' bloğu ve 'fatigue.steps' (kademeler) gerekli.")
    xa, xb = inp.bearing_a_x, inp.bearing_b_x
    (x1, x2), kinds, names = (e.x for e in inp.elements), tuple(e.kind for e in inp.elements), element_names(inp)
    beam, cases, frequencies = solve_bending(inp, res, st.shear_deformation, max_length)

    speed = inp.omega * RPM
    low, high = st.critical_low, st.critical_high
    critical = []
    for mode, omega in enumerate(frequencies, start=1):
        ratio = inp.omega / omega
        in_zone = low * (1 - LIMIT_TOL) <= ratio <= high * (1 + LIMIT_TOL)
        critical.append(CriticalSpeed(mode, omega * RPM, ratio, in_zone))

    # El kontrolü: kütlesi 0 olmayan ilk dişli ya da kasnak
    loaded = [i for i, k in enumerate(kinds) if k != "coupling"]
    hand_index = next((i for i in loaded if st.masses[i] > 0), loaded[0] if loaded else None)
    hand_stiffness = hand_speed = None
    if hand_index is not None:
        x, mass = inp.elements[hand_index].x, st.masses[hand_index]
        hand_stiffness = 1 / float(solve_deflection(beam, [(x, 1.0)])[0][beam.node(x)])
        hand_speed = math.sqrt(hand_stiffness / mass) * RPM if mass > 0 else None

    first = next((f for f in res.forces if f.fy or f.fz), None)
    torque = res.torque
    result = StiffnessResult(
        beam=beam, cases=cases, simple=None, load=math.hypot(first.fy, first.fz) if first else 0.0, span=xb - xa,
        deflection_limit=st.deflection_ratio * (xb - xa), slope_limit=st.slope_limit,
        speed=speed, critical=tuple(critical), zone=(low, high),
        hand_index=hand_index, hand_stiffness=hand_stiffness, hand_speed=hand_speed,
        twist=shaft_twist(inp, torque), twist_limit=st.twist_limit,
        twist_diameter=(32 * torque / (math.pi * st.g_modulus * st.twist_limit)) ** 0.25,
        names=names, kinds=kinds,
        places=(("A yatağı", xa), ("B yatağı", xb), (names[0].lower(), x1), (names[1].lower(), x2),
                ("sol uç", float(beam.x[0])), ("sağ uç", float(beam.x[-1]))),
        roller_at=inp.free_bearing if inp.bearing_design is not None and inp.bearing_design.free_bearing == "roller"
        else None,
    )
    if st.shear_deformation:
        _, other_cases, other_frequencies = solve_bending(inp, res, False, max_length)
        other = replace(result, cases=other_cases)
        simple = SimpleBeam(other.y_elements[result.main_index].value, other.y_max, other_frequencies[0] * RPM)
        result = replace(result, simple=simple)
    return result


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

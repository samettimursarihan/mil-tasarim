"""Mil hesapları. Saf fonksiyonlar; ekrana yazma veya çizim yapılmaz. SI birimleri.

İşaret kuralları (her iki düzlem için aynı):
- Kesme kuvveti V(x): kesitin solundaki kuvvetlerin (tepkiler dahil) toplamı.
- Eğilme momenti M(x): kesitin solundaki kuvvetlerin kesite göre momenti,
  M(x) = Σ [F_i · (x − x_i) + ΔM_i]. ΔM, eksenden kaçık eksenel kuvvetin yaptığı sıçramadır.
- İç eksenel kuvvet N(x): soldaki eksenel kuvvetlerin (sabit yatağın tepkisi dahil) toplamının
  eksi işaretlisi; çekme artı.
- İç tork T(x): kesitin solundaki dış torkların toplamının eksi işaretlisi
  (denge sağlandığında sağdaki dış torkların toplamına eşittir).
- Sol limit (x⁻) x_i < x olan yükleri, sağ limit (x⁺) x_i ≤ x olan yükleri içerir.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import replace

import numpy as np

from .elements import element_names
from .models import (
    CriticalSection,
    Distributions,
    ElementForces,
    ElementInput,
    LoadCase,
    PointForce,
    PointTorque,
    Reactions,
    ShaftInput,
    ShaftResult,
)

POSITION_TOL = 1e-12  # [m] aynı konum kabul edilen fark
ZERO_REL_TOL = 1e-9   # eksenel kuvvetlerin en büyüğünün bu katından küçük toplam 0 sayılır
ZERO_MOMENT_TOL = 1e-12       # kuvvet × mil boyunun bu katından küçük moment yuvarlama hatasıdır
CASE_REL_TOL = 1e-9   # başka bir yük durumu ancak bu kadar daha elverişsizse belirleyici olur


def angular_velocity(speed_rpm: float) -> float:
    """ω = 2π·n/60 [rad/s]."""
    return 2.0 * math.pi * speed_rpm / 60.0


def torque_from_power(power: float, omega: float) -> float:
    """T = P/ω [N·m]."""
    return power / omega


def gear_forces(torque: float, pitch_diameter: float, pressure_angle: float,
                helix_angle: float = 0.0) -> tuple[float, float]:
    """Ft = 2T/d ve Fr = Ft·tan(α_n)/cos(β) [N]; düz dişlide β = 0."""
    ft = 2.0 * torque / pitch_diameter
    fr = ft * math.tan(pressure_angle) / math.cos(helix_angle)
    return ft, fr


def element_forces(element: ElementInput, torque: float) -> ElementForces:
    """Elemanın verilen torktaki kuvvetlerinin büyüklükleri."""
    if element.kind == "gear":
        ft, fr = gear_forces(torque, element.pitch_diameter, element.pressure_angle, element.helix_angle)
        return ElementForces(tangential=ft, radial=fr, axial=ft * math.tan(element.helix_angle))
    if element.kind == "pulley":
        return ElementForces(belt=element.force_factor * 2.0 * torque / element.diameter)
    return ElementForces()


def unit_vectors(angle: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """(e_r, e_t): sol uçtan bakınca `angle` açısındaki noktada dışa ve saat yönüne birim vektörler (y, z)."""
    c, s = (0.0 if abs(v) < 1e-12 else v for v in (math.cos(angle), math.sin(angle)))
    return (c, s), (-s, c)


def element_load(element: ElementInput, f: ElementForces, spin: int, ratio: float = 1.0,
                 label: str = "") -> PointForce | None:
    """Elemanın mile etkittiği kuvvet; kaplinde None.

    spin = w·s: dönüş yönü (+1 saat yönü) ile elemanın görevinin (+1 gücü mile veren) çarpımı.
    ratio: iletilen torkun en büyük torka oranı. Dişlide Ft ve Fx onunla birlikte işaret de değiştirir,
    Fr hep merkeze doğrudur. Kayış kuvveti ön gerilmeden gelir, torkla değişmez.
    """
    if element.kind == "pulley":
        (ry, rz), _ = unit_vectors(element.pull_angle)
        return PointForce(element.x, f.belt * ry, f.belt * rz, label)
    if element.kind != "gear":
        return None
    (ry, rz), (ty, tz) = unit_vectors(element.mesh_angle)
    radial, tangential = -abs(ratio) * f.radial, spin * ratio * f.tangential
    hand = 1 if element.hand == "right" else -1
    fx = -hand * spin * ratio * f.axial
    arm = element.pitch_diameter / 2.0 * fx
    return PointForce(element.x, radial * ry + tangential * ty, radial * rz + tangential * tz, label,
                      fx=fx, my=arm * ry, mz=arm * rz)


def solve_plane_reactions(xa: float, xb: float, loads: Sequence[tuple[float, float]],
                          couple: float = 0.0) -> tuple[float, float]:
    """Tek düzlemde iki mesnetli kirişin tepkileri.

    loads: (konum, kuvvet) çiftleri, couple: Σ ΔM. A'ya göre moment dengesi ve kuvvet dengesi:
        R_B = −[Σ F_i·(x_i − x_A) − Σ ΔM_i] / (x_B − x_A),   R_A = −Σ F_i − R_B
    """
    span = xb - xa
    if abs(span) < POSITION_TOL:
        raise ValueError("Yatak konumları aynı olamaz.")
    rb = -(sum(f * (x - xa) for x, f in loads) - couple) / span
    ra = -sum(f for _, f in loads) - rb
    return ra, rb


def solve_reactions(xa: float, xb: float, forces: Sequence[PointForce]) -> tuple[Reactions, Reactions]:
    """Düşey ve yatay düzlemde ayrı ayrı yatak tepkileri."""
    ray, rby = solve_plane_reactions(xa, xb, [(f.x, f.fy) for f in forces], sum(f.my for f in forces))
    raz, rbz = solve_plane_reactions(xa, xb, [(f.x, f.fz) for f in forces], sum(f.mz for f in forces))
    return Reactions(ray, raz), Reactions(rby, rbz)


def axial_loads(forces: Sequence[PointForce], locating_x: float) -> list[tuple[float, float]]:
    """(konum, Fx) çiftleri; sonuncusu sabit yatağın tepkisi −ΣFx'tir."""
    total = sum(f.fx for f in forces)
    if abs(total) <= ZERO_REL_TOL * max((abs(f.fx) for f in forces), default=0.0):
        total = 0.0
    return [(f.x, f.fx) for f in forces] + [(locating_x, -total)]


def check_torque_balance(torques: Sequence[PointTorque]) -> None:
    total = sum(t.torque for t in torques)
    scale = max((abs(t.torque) for t in torques), default=0.0)
    if abs(total) > 1e-9 * max(scale, 1.0):
        raise ValueError(f"Dış torklar dengede değil (toplam {total:.6g} N·m).")


def _included(xi: float, x: float, side: int) -> bool:
    """Kesit (x, side) hesabında x_i konumundaki yükün dahil olup olmadığı."""
    if xi < x - POSITION_TOL:
        return True
    if abs(xi - x) <= POSITION_TOL:
        return side > 0
    return False


def shear_at(x: float, side: int, loads: Sequence[tuple[float, float]]) -> float:
    return sum(f for xi, f in loads if _included(xi, x, side))


def moment_at(x: float, loads: Sequence[tuple[float, float]], side: int = 0,
              couples: Sequence[tuple[float, float]] = ()) -> float:
    """Eğilme momenti. couples: (konum, ΔM) çiftleri; moment yalnız bunların olduğu yerde süreksizdir."""
    # x_i = x olan kuvvetin katkısı zaten sıfırdır.
    return sum(f * (x - xi) for xi, f in loads if xi < x) + sum(m for xi, m in couples if _included(xi, x, side))


def axial_at(x: float, side: int, loads: Sequence[tuple[float, float]]) -> float:
    """İç eksenel kuvvet N(x), çekme artı. loads: axial_loads çıktısı."""
    value = -shear_at(x, side, loads)
    return 0.0 if abs(value) <= ZERO_REL_TOL * max((abs(f) for _, f in loads), default=0.0) else value


def torque_at(x: float, side: int, torques: Sequence[PointTorque]) -> float:
    return -sum(t.torque for t in torques if _included(t.x, x, side))


def build_stations(discontinuities: Sequence[float], n_points: int = 801) -> tuple[np.ndarray, np.ndarray]:
    """Mil ucundan ucuna örnek noktaları. Süreksizlik noktalarında x⁻ ve x⁺ ayrı örneklenir."""
    points = sorted(set(discontinuities))
    x_min, x_max = points[0], points[-1]
    grid = np.linspace(x_min, x_max, n_points)
    xs: list[float] = []
    sides: list[int] = []
    for g in grid:
        if not any(abs(g - p) <= 1e-9 * (x_max - x_min) for p in points):
            xs.append(float(g))
            sides.append(0)
    for p in points:
        xs.extend([p, p])
        sides.extend([-1, 1])
    order = sorted(range(len(xs)), key=lambda i: (xs[i], sides[i]))
    return np.array([xs[i] for i in order]), np.array([sides[i] for i in order])


def compute_distributions(
    forces: Sequence[PointForce],
    torques: Sequence[PointTorque],
    reaction_a: Reactions,
    reaction_b: Reactions,
    xa: float,
    xb: float,
    n_points: int = 801,
    locating_x: float | None = None,
) -> Distributions:
    """locating_x: eksenel kuvveti alan yatağın konumu; verilmezse A yatağı."""
    loads_y = [(f.x, f.fy) for f in forces] + [(xa, reaction_a.ry), (xb, reaction_b.ry)]
    loads_z = [(f.x, f.fz) for f in forces] + [(xa, reaction_a.rz), (xb, reaction_b.rz)]
    couples_y, couples_z = [(f.x, f.my) for f in forces], [(f.x, f.mz) for f in forces]
    loads_x = axial_loads(forces, xa if locating_x is None else locating_x)
    disc = [xa, xb] + [f.x for f in forces] + [t.x for t in torques]
    xs, sides = build_stations(disc, n_points)
    moment_y = np.array([moment_at(x, loads_y, s, couples_y) for x, s in zip(xs, sides)])
    moment_z = np.array([moment_at(x, loads_z, s, couples_z) for x, s in zip(xs, sides)])
    # Kuvvetler yalnız yatakların üstündeyse kalan moment yuvarlama hatasıdır
    size = max((math.hypot(f.fy, f.fz) for f in forces), default=0.0) * (max(disc) - min(disc))
    size = max([size, *(math.hypot(f.my, f.mz) for f in forces)])
    if np.hypot(moment_y, moment_z).max() <= ZERO_MOMENT_TOL * size:
        moment_y, moment_z = np.zeros_like(moment_y), np.zeros_like(moment_z)
    return Distributions(
        x=xs,
        side=sides,
        shear_y=np.array([shear_at(x, s, loads_y) for x, s in zip(xs, sides)]),
        shear_z=np.array([shear_at(x, s, loads_z) for x, s in zip(xs, sides)]),
        moment_y=moment_y,
        moment_z=moment_z,
        torque=np.array([torque_at(x, s, torques) for x, s in zip(xs, sides)]),
        axial=np.array([axial_at(x, s, loads_x) for x, s in zip(xs, sides)]),
    )


def equivalent_moment(moment: float | np.ndarray, torque: float | np.ndarray):
    """von Mises için eşdeğer büyüklük: sqrt(4M² + 3T²) [N·m]."""
    return np.sqrt(4.0 * np.square(moment) + 3.0 * np.square(torque))


def min_solid_diameter(moment: float, torque: float, yield_strength: float, safety_factor: float,
                       axial: float = 0.0) -> float:
    """Dolu mil, von Mises: √(σ² + 3τ²) = Re/S, σ = 32M/(πd³) + 4|N|/(πd²), τ = 16|T|/(πd³).

    N = 0 iken kapalı çözüm vardır: d = [16·S/(π·Re) · √(4M² + 3T²)]^(1/3) [m].
    N ≠ 0 iken aynı formül M yerine M + |N|·d/8 ile yinelenir.
    """
    return float(_solid_diameters(np.array([moment]), np.array([torque]), np.array([axial]),
                                  yield_strength, safety_factor)[0])


def _solid_diameters(moment: np.ndarray, torque: np.ndarray, axial: np.ndarray, yield_strength: float,
                     safety_factor: float) -> np.ndarray:
    factor = 16.0 * safety_factor / (math.pi * yield_strength)
    d = (factor * equivalent_moment(moment, torque)) ** (1.0 / 3.0)
    loaded = np.nonzero(axial)[0]
    if loaded.size:
        # f(d) = d³ − c·√(4(M + |N|d/8)² + 3T²) tek köklüdür; kökün üstünden başlayan ikiye bölme
        m, t, n = np.abs(moment[loaded]), torque[loaded], np.abs(axial[loaded])
        lo, hi = d[loaded], d[loaded] + np.sqrt(4.0 * n * safety_factor / (math.pi * yield_strength))
        for _ in range(100):
            mid = 0.5 * (lo + hi)
            enough = mid ** 3 >= factor * equivalent_moment(m + n * mid / 8.0, t)
            hi, lo = np.where(enough, mid, hi), np.where(enough, lo, mid)
        d[loaded] = hi
    return d


def find_critical_section(dist: Distributions, yield_strength: float = 1.0,
                          safety_factor: float = 1.0) -> CriticalSection:
    """En büyük çapı gerektiren kesit (x⁻ ve x⁺ ayrı ayrı değerlendirilir).

    Eksenel kuvvet yoksa √(4M² + 3T²)'nin en büyük olduğu kesittir ve malzemeye bağlı değildir.
    """
    m = dist.moment_resultant
    if np.any(dist.axial):
        d = _solid_diameters(m, dist.torque, dist.axial, yield_strength, safety_factor)
        i = int(np.argmax(d))
        equivalent = equivalent_moment(m[i] + abs(dist.axial[i]) * d[i] / 8.0, dist.torque[i])
    else:
        eq = equivalent_moment(m, dist.torque)
        i = int(np.argmax(eq))
        equivalent = eq[i]
    return CriticalSection(
        x=float(dist.x[i]),
        side=int(dist.side[i]),
        moment=float(m[i]),
        torque=float(dist.torque[i]),
        equivalent=float(equivalent),
        axial=float(dist.axial[i]),
    )


def analyze_loads(
    forces: Sequence[PointForce],
    torques: Sequence[PointTorque],
    xa: float,
    xb: float,
    yield_strength: float,
    safety_factor: float,
    n_points: int = 801,
    locating_x: float | None = None,
) -> tuple[Reactions, Reactions, Distributions, CriticalSection, float]:
    """Genel yük listeleri için tepkiler, dağılımlar, kritik kesit ve d_min."""
    check_torque_balance(torques)
    ra, rb = solve_reactions(xa, xb, forces)
    dist = compute_distributions(forces, torques, ra, rb, xa, xb, n_points, locating_x)
    critical = find_critical_section(dist, yield_strength, safety_factor)
    d_min = min_solid_diameter(critical.moment, critical.torque, yield_strength, safety_factor, critical.axial)
    return ra, rb, dist, critical, d_min


def build_loads(inp: ShaftInput, torque: float, ratio: float = 1.0) -> tuple[list[PointForce], list[PointTorque]]:
    """Elemanları ve ek kuvvetleri yük listelerine çevirir. torque: iletilen en büyük tork, ratio: r.

    Gücü mile veren eleman tork girişi (+T), öbürü tork çıkışıdır (−T).
    """
    names = element_names(inp)
    forces, torques = [], []
    for order, (element, name) in enumerate(zip(inp.elements, names), start=1):
        role = 1 if order == inp.power_input else -1
        load = element_load(element, element_forces(element, torque), inp.rotation * role, ratio, name)
        if load is not None:
            forces.append(load)
        torques.append(PointTorque(element.x, role * ratio * torque, name))
    forces += [PointForce(e.x, e.fy, e.fz, e.name, fx=e.fa) for e in inp.extra_loads]
    return forces, torques


def load_ratios(torque_ratio: float) -> tuple[float, ...]:
    """Ayrı hesaplanan yük durumları r = T/T_max: 1; R ≠ 1 ise R; R < 0 ise ayrıca 0."""
    if torque_ratio == 1:
        return (1.0,)
    return (1.0, torque_ratio) if torque_ratio >= 0 else (1.0, torque_ratio, 0.0)


def analyze_shaft(inp: ShaftInput, n_points: int = 801) -> ShaftResult:
    """Girdiden tüm hesap zincirini çalıştırır."""
    torque = torque_from_power(inp.power, inp.omega)
    cases, critical, d_min = [], None, 0.0
    for ratio in load_ratios(inp.torque_ratio):
        forces, torques = build_loads(inp, torque, ratio)
        ra, rb, dist, found, d = analyze_loads(
            forces, torques, inp.bearing_a_x, inp.bearing_b_x,
            inp.yield_strength, inp.safety_factor, n_points, inp.locating_x,
        )
        m = dist.moment_resultant
        i = int(np.argmax(m))
        cases.append(LoadCase(ratio, forces, torques, ra, rb, inp.locating_x,
                              axial_loads(forces, inp.locating_x)[-1][1], dist,
                              float(m[i]), float(dist.x[i]), int(dist.side[i])))
        if critical is None or d > d_min * (1.0 + CASE_REL_TOL):
            critical, d_min = replace(found, ratio=ratio), d

    top = worst(cases, lambda c: c.max_moment)
    return ShaftResult(
        torque=torque,
        element_forces=tuple(element_forces(e, torque) for e in inp.elements),
        cases=tuple(cases),
        max_moment=top.max_moment,
        max_moment_x=top.max_moment_x,
        max_moment_ratio=top.ratio,
        critical=critical,
        min_diameter=d_min,
    )


def worst(items: Sequence, key: Callable):
    """key(öğe) en büyük olan; eşitlikte (bağıl 1e-9) önce gelen, yani r = 1 durumu."""
    best = items[0]
    for item in items[1:]:
        if key(item) > key(best) * (1.0 + CASE_REL_TOL):
            best = item
    return best

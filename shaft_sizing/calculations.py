"""Mil hesapları. Saf fonksiyonlar; ekrana yazma veya çizim yapılmaz. SI birimleri.

İşaret kuralları (her iki düzlem için aynı):
- Kesme kuvveti V(x): kesitin solundaki kuvvetlerin (tepkiler dahil) toplamı.
- Eğilme momenti M(x): kesitin solundaki kuvvetlerin kesite göre momenti,
  M(x) = Σ F_i · (x − x_i).
- İç tork T(x): kesitin solundaki dış torkların toplamının eksi işaretlisi
  (denge sağlandığında sağdaki dış torkların toplamına eşittir).
- Sol limit (x⁻) x_i < x olan yükleri, sağ limit (x⁺) x_i ≤ x olan yükleri içerir.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from .models import (
    CriticalSection,
    Distributions,
    PointForce,
    PointTorque,
    Reactions,
    ShaftInput,
    ShaftResult,
)

POSITION_TOL = 1e-12  # [m] aynı konum kabul edilen fark


def angular_velocity(speed_rpm: float) -> float:
    """ω = 2π·n/60 [rad/s]."""
    return 2.0 * math.pi * speed_rpm / 60.0


def torque_from_power(power: float, omega: float) -> float:
    """T = P/ω [N·m]."""
    return power / omega


def gear_forces(torque: float, pitch_diameter: float, pressure_angle: float) -> tuple[float, float]:
    """Düz dişli için Ft = 2T/d ve Fr = Ft·tan(α) [N]."""
    ft = 2.0 * torque / pitch_diameter
    fr = ft * math.tan(pressure_angle)
    return ft, fr


def solve_plane_reactions(xa: float, xb: float, loads: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """Tek düzlemde iki mesnetli kirişin tepkileri.

    loads: (konum, kuvvet) çiftleri. A'ya göre moment dengesi ve kuvvet dengesi:
        R_B = −Σ F_i·(x_i − x_A) / (x_B − x_A),   R_A = −Σ F_i − R_B
    """
    span = xb - xa
    if abs(span) < POSITION_TOL:
        raise ValueError("Yatak konumları aynı olamaz.")
    rb = -sum(f * (x - xa) for x, f in loads) / span
    ra = -sum(f for _, f in loads) - rb
    return ra, rb


def solve_reactions(xa: float, xb: float, forces: Sequence[PointForce]) -> tuple[Reactions, Reactions]:
    """Düşey ve yatay düzlemde ayrı ayrı yatak tepkileri."""
    ray, rby = solve_plane_reactions(xa, xb, [(f.x, f.fy) for f in forces])
    raz, rbz = solve_plane_reactions(xa, xb, [(f.x, f.fz) for f in forces])
    return Reactions(ray, raz), Reactions(rby, rbz)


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


def moment_at(x: float, loads: Sequence[tuple[float, float]]) -> float:
    # Moment süreklidir; x_i = x olan yükün katkısı zaten sıfırdır.
    return sum(f * (x - xi) for xi, f in loads if xi < x)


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
) -> Distributions:
    loads_y = [(f.x, f.fy) for f in forces] + [(xa, reaction_a.ry), (xb, reaction_b.ry)]
    loads_z = [(f.x, f.fz) for f in forces] + [(xa, reaction_a.rz), (xb, reaction_b.rz)]
    disc = [xa, xb] + [f.x for f in forces] + [t.x for t in torques]
    xs, sides = build_stations(disc, n_points)
    return Distributions(
        x=xs,
        side=sides,
        shear_y=np.array([shear_at(x, s, loads_y) for x, s in zip(xs, sides)]),
        shear_z=np.array([shear_at(x, s, loads_z) for x, s in zip(xs, sides)]),
        moment_y=np.array([moment_at(x, loads_y) for x in xs]),
        moment_z=np.array([moment_at(x, loads_z) for x in xs]),
        torque=np.array([torque_at(x, s, torques) for x, s in zip(xs, sides)]),
    )


def equivalent_moment(moment: float | np.ndarray, torque: float | np.ndarray):
    """von Mises için eşdeğer büyüklük: sqrt(4M² + 3T²) [N·m]."""
    return np.sqrt(4.0 * np.square(moment) + 3.0 * np.square(torque))


def find_critical_section(dist: Distributions) -> CriticalSection:
    """sqrt(4M² + 3T²) en büyük olan kesit (x⁻ ve x⁺ ayrı ayrı değerlendirilir)."""
    m = dist.moment_resultant
    eq = equivalent_moment(m, dist.torque)
    i = int(np.argmax(eq))
    return CriticalSection(
        x=float(dist.x[i]),
        side=int(dist.side[i]),
        moment=float(m[i]),
        torque=float(dist.torque[i]),
        equivalent=float(eq[i]),
    )


def min_solid_diameter(moment: float, torque: float, yield_strength: float, safety_factor: float) -> float:
    """Dolu mil, von Mises: σ_eş = 16/(π d³)·sqrt(4M² + 3T²) ≤ Re/S.

    d = [16·S/(π·Re) · sqrt(4M² + 3T²)]^(1/3) [m]
    """
    eq = float(equivalent_moment(moment, torque))
    return (16.0 * safety_factor / (math.pi * yield_strength) * eq) ** (1.0 / 3.0)


def analyze_loads(
    forces: Sequence[PointForce],
    torques: Sequence[PointTorque],
    xa: float,
    xb: float,
    yield_strength: float,
    safety_factor: float,
    n_points: int = 801,
) -> tuple[Reactions, Reactions, Distributions, CriticalSection, float]:
    """Genel yük listeleri için tepkiler, dağılımlar, kritik kesit ve d_min."""
    check_torque_balance(torques)
    ra, rb = solve_reactions(xa, xb, forces)
    dist = compute_distributions(forces, torques, ra, rb, xa, xb, n_points)
    critical = find_critical_section(dist)
    d_min = min_solid_diameter(critical.moment, critical.torque, yield_strength, safety_factor)
    return ra, rb, dist, critical, d_min


def build_loads(inp: ShaftInput, torque: float, ft: float, fr: float) -> tuple[list[PointForce], list[PointTorque]]:
    """Tek dişli + tek kaplin girdisini yük listelerine çevirir.

    Fr düşey düzlemde, Ft yatay düzlemde; ikisi de −yönde alınır.
    Kaplin tork girişi (+T), dişli tork çıkışı (−T).
    """
    forces = [PointForce(inp.gear.x, fy=-fr, fz=-ft, label="Dişli")]
    torques = [
        PointTorque(inp.coupling.x, torque, label="Kaplin"),
        PointTorque(inp.gear.x, -torque, label="Dişli"),
    ]
    return forces, torques


def analyze_shaft(inp: ShaftInput, n_points: int = 801) -> ShaftResult:
    """Girdiden tüm hesap zincirini çalıştırır."""
    torque = torque_from_power(inp.power, inp.omega)
    ft, fr = gear_forces(torque, inp.gear.pitch_diameter, inp.gear.pressure_angle)
    forces, torques = build_loads(inp, torque, ft, fr)

    ra, rb, dist, critical, d_min = analyze_loads(
        forces, torques, inp.bearing_a_x, inp.bearing_b_x,
        inp.yield_strength, inp.safety_factor, n_points,
    )
    m = dist.moment_resultant
    i_max = int(np.argmax(m))

    return ShaftResult(
        torque=torque,
        tangential_force=ft,
        radial_force=fr,
        forces=forces,
        torques=torques,
        reaction_a=ra,
        reaction_b=rb,
        distributions=dist,
        max_moment=float(m[i_max]),
        max_moment_x=float(dist.x[i_max]),
        critical=critical,
        min_diameter=d_min,
    )

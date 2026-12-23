import copy

import numpy as np
import pytest

from shaft_sizing.calculations import analyze_loads, analyze_shaft
from shaft_sizing.input_loader import parse_input
from shaft_sizing.models import PointForce, PointTorque

REL = 1e-3  # %0,1 bağıl tolerans

REFERENCE = {
    "power_kw": 5,
    "speed_rpm": 1000,
    "bearings": {"a_mm": 0, "b_mm": 200},
    "gear": {"x_mm": 100, "pitch_diameter_mm": 100, "pressure_angle_deg": 20},
    "coupling": {"x_mm": 260},
    "material": {"yield_strength_mpa": 370},
    "safety_factor": 2,
}


def make(gear_x=None, coupling_x=None):
    data = copy.deepcopy(REFERENCE)
    if gear_x is not None:
        data["gear"]["x_mm"] = gear_x
    if coupling_x is not None:
        data["coupling"]["x_mm"] = coupling_x
    inp = parse_input(data)
    return inp, analyze_shaft(inp)


def at(dist, values, x_m, side):
    """Dağılım dizisinden (x, side) örneğini bulur."""
    idx = np.nonzero(np.isclose(dist.x, x_m, rtol=0, atol=1e-12) & (dist.side == side))[0]
    assert idx.size == 1, f"x={x_m} side={side} örneği bulunamadı"
    return values[idx[0]]


def assert_equilibrium(inp, res):
    """Her iki düzlemde ΣF = 0 ve ΣM_A = 0."""
    xa, xb = inp.bearing_a_x, inp.bearing_b_x
    for comp, ra, rb in (("fy", res.reaction_a.ry, res.reaction_b.ry),
                         ("fz", res.reaction_a.rz, res.reaction_b.rz)):
        forces = [(f.x, getattr(f, comp)) for f in res.forces]
        scale = max(abs(f) for _, f in forces)
        sum_f = sum(f for _, f in forces) + ra + rb
        sum_m = sum(f * (x - xa) for x, f in forces) + rb * (xb - xa)
        assert abs(sum_f) <= 1e-9 * scale
        assert abs(sum_m) <= 1e-9 * scale


def assert_zero_moment_at_ends(res):
    d = res.distributions
    m = d.moment_resultant
    scale = res.max_moment
    assert abs(m[0]) <= 1e-9 * scale
    assert abs(m[-1]) <= 1e-9 * scale
    # Kesme kuvveti de uçlarda (dış taraf) sıfırdır.
    assert abs(d.shear_y[0]) <= 1e-9 * scale and abs(d.shear_y[-1]) <= 1e-9 * scale
    assert abs(d.shear_z[0]) <= 1e-9 * scale and abs(d.shear_z[-1]) <= 1e-9 * scale


def assert_zero_moment_at_bearings(inp, res):
    d = res.distributions
    for xb in (inp.bearing_a_x, inp.bearing_b_x):
        for side in (-1, 1):
            assert abs(at(d, d.moment_resultant, xb, side)) <= 1e-9 * res.max_moment


# ---------------------------------------------------------------- referans durum

def test_reference_case():
    inp, res = make()
    assert res.torque == pytest.approx(47.75, rel=REL)
    assert res.tangential_force == pytest.approx(954.9, rel=REL)
    assert res.radial_force == pytest.approx(347.6, rel=REL)
    assert res.reaction_a.resultant == pytest.approx(508.1, rel=REL)
    assert res.reaction_b.resultant == pytest.approx(508.1, rel=REL)
    assert res.max_moment == pytest.approx(50.81, rel=REL)
    assert res.min_diameter * 1e3 == pytest.approx(15.34, rel=REL)


def test_reference_equilibrium_and_zero_moments():
    inp, res = make()
    assert_equilibrium(inp, res)
    assert_zero_moment_at_ends(res)
    assert_zero_moment_at_bearings(inp, res)


def test_left_and_right_limits_at_discontinuities():
    inp, res = make()
    d = res.distributions
    xg, xc = inp.gear.x, inp.coupling.x
    # Tork: dişlide 0 → T, kaplinde T → 0 sıçraması
    assert at(d, d.torque, xg, -1) == pytest.approx(0.0, abs=1e-9)
    assert at(d, d.torque, xg, 1) == pytest.approx(res.torque, rel=REL)
    assert at(d, d.torque, xc, -1) == pytest.approx(res.torque, rel=REL)
    assert at(d, d.torque, xc, 1) == pytest.approx(0.0, abs=1e-9)
    # Kesme: dişlide sıçrama miktarı = dişli kuvveti
    jump_y = at(d, d.shear_y, xg, 1) - at(d, d.shear_y, xg, -1)
    jump_z = at(d, d.shear_z, xg, 1) - at(d, d.shear_z, xg, -1)
    assert jump_y == pytest.approx(-res.radial_force, rel=REL)
    assert jump_z == pytest.approx(-res.tangential_force, rel=REL)


def test_critical_section_uses_right_limit():
    # Dişlinin solunda (x⁻) T = 0, sağında (x⁺) T = tam tork; kritik kesit x⁺ olmalı.
    inp, res = make()
    c = res.critical
    assert c.x == pytest.approx(inp.gear.x, rel=REL)
    assert c.side == 1
    assert c.torque == pytest.approx(res.torque, rel=REL)
    assert c.moment == pytest.approx(50.81, rel=REL)


# ---------------------------------------------------------------- dişli ortada değil

def test_gear_off_center_x60():
    inp, res = make(gear_x=60)
    assert res.reaction_a.resultant == pytest.approx(711.3, rel=REL)
    assert res.reaction_b.resultant == pytest.approx(304.9, rel=REL)
    assert res.max_moment == pytest.approx(42.68, rel=REL)
    assert res.min_diameter * 1e3 == pytest.approx(14.85, rel=REL)
    assert_equilibrium(inp, res)
    assert_zero_moment_at_ends(res)
    assert_zero_moment_at_bearings(inp, res)


# ---------------------------------------------------------------- konsol dişli

def test_overhung_gear():
    inp, res = make(gear_x=250, coupling_x=300)
    assert res.reaction_a.resultant == pytest.approx(254.1, rel=REL)
    assert res.reaction_b.resultant == pytest.approx(1270.3, rel=REL)
    assert res.max_moment == pytest.approx(50.81, rel=REL)
    assert res.max_moment_x * 1e3 == pytest.approx(200.0, rel=REL)
    assert res.critical.x * 1e3 == pytest.approx(200.0, rel=REL)
    assert res.critical.torque == pytest.approx(0.0, abs=1e-9)
    assert res.min_diameter * 1e3 == pytest.approx(14.09, rel=REL)
    assert_equilibrium(inp, res)
    assert_zero_moment_at_ends(res)


# ---------------------------------------------------------------- liste girdisi

def test_analyze_loads_accepts_lists():
    # İki radyal kuvvet ve üç tork: denge ve uç koşulları genel durumda da sağlanmalı.
    forces = [PointForce(0.05, fy=-300.0, fz=100.0, label="F1"),
              PointForce(0.25, fy=200.0, fz=-500.0, label="F2")]
    torques = [PointTorque(0.0, 30.0, "giriş"),
               PointTorque(0.05, -10.0, "çıkış 1"),
               PointTorque(0.25, -20.0, "çıkış 2")]
    xa, xb = 0.0, 0.2
    ra, rb, dist, critical, d_min = analyze_loads(forces, torques, xa, xb, 370e6, 2.0)
    for comp, r_a, r_b in (("fy", ra.ry, rb.ry), ("fz", ra.rz, rb.rz)):
        fl = [(f.x, getattr(f, comp)) for f in forces]
        assert abs(sum(f for _, f in fl) + r_a + r_b) < 1e-9
        assert abs(sum(f * (x - xa) for x, f in fl) + r_b * (xb - xa)) < 1e-9
    m = dist.moment_resultant
    assert abs(m[0]) < 1e-9 and abs(m[-1]) < 1e-9
    assert abs(dist.torque[0]) < 1e-12 and abs(dist.torque[-1]) < 1e-12
    assert d_min > 0

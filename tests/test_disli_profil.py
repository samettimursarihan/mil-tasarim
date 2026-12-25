"""Diş profili: beklenen değerler, takımla açmanın sayısal benzetimi, kavrama konumunda dişlerin birbirine girmemesi."""
import math
import random

import numpy as np
import pytest

from gear_sizing.geometry import FilletCurve, fillet_start, involute_start, tool_tip_half_width
from gear_sizing.input_loader import parse_gear_input
from gear_sizing.profile import gear_area, gear_outline, mesh_rotation, tooth_profile
from shaft_sizing.input_loader import DesignError
from tests.disli_ornekleri import case, design
from tests.test_disli_tutarlilik import random_gear

REL = 1e-5

# baş (R, ψ), evolventin başı (R0, ψ), dip (R, ψ), alan; ψ derece
VALUES = {
    ("duz", 0): (33, 1.80971, 28.2286, 5.35131, 26.25, 8.6112, 2783.48),
    ("duz", 1): (94.5, 0.715302, 88.8758, 2.00076, 87.75, 2.82335, 26197),
    ("helis", 0): (44.3584, 1.63633, 37.2073, 6.18261, 35.3655, 9.06443, 5042.25),
    ("helis", 1): (123.635, 0.77338, 116.234, 2.07541, 114.642, 2.96938, 44783.3),
    ("delikli", 0): (27.6437, 1.50847, 23.0777, 6.34106, 22.0494, 9.06443, 1957.37),
    ("delikli", 1): (102.326, 0.575685, 97.5494, 1.60923, 96.7313, 2.208, 31229.9),
    ("D3", 0): (28, 2.54106, 22.6064, 8.34767, 19, 14.352, 1753.7),
    ("D11", 1): (36.6731, 2.30449, 32.9263, 4.30922, 28.875, 8.6112, 3364.6),
    ("D12", 0): (55.9244, 1.30297, 44.8768, 7.94763, 42.4405, 11.1684, 7720.23),
    ("D15", 0): (37.6, 2.54693, 33.9428, 4.45316, 28.6, 9.56801, 3393.82),
    ("D18", 0): (15.6624, 2.45137, 11.3089, 13.725, 9.18764, 21.528, 496.894),
}


def profile_of(name, i, points=40):
    pair = design(case(name))
    return pair.inp, pair.result, tooth_profile(pair.inp, pair.result, i, points)


@pytest.mark.parametrize("name, i", VALUES)
def test_profile_points(name, i):
    _, r, p = profile_of(name, i)
    (r0, psi0), (root, psi_root) = p.fillet[0], p.fillet[-1]
    values = (p.flank[0, 0], math.degrees(p.flank[0, 1]), r0, math.degrees(psi0), root, math.degrees(psi_root), p.area)
    assert values == pytest.approx(VALUES[name, i], rel=REL)
    assert p.flank[-1] == pytest.approx(p.fillet[0], abs=1e-9)          # evolvent ile dip eğrisi uç uca
    assert (p.tip_radius, p.root_radius) == pytest.approx((r.da[i] / 2, r.df[i] / 2))
    assert r.area[i] == p.area == gear_area(design(case(name)).inp, r, i)


def generated_half_angle(radius, z, x, beta, alpha, hf, rf):
    """Verilen yarıçapta (mn'in katı) dişin yarım açısı: takımın bütün konumlarında kesilmeyen en küçük açı."""
    pitch, r, y0 = math.pi / math.cos(beta), z / (2 * math.cos(beta)), hf - x
    e = tool_tip_half_width(alpha, hf, rf)
    end = math.acos(max(-1.0, min(1.0, (r - y0) / radius)))
    low, high = -end, end
    for _ in range(6):               # en küçük değerin çevresi her adımda daraltılır
        theta = np.linspace(low, high, 20001)
        y = r - radius * np.cos(theta)
        straight = math.pi / 4 - (y + x) * math.tan(alpha)
        rounded = e + np.sqrt(np.maximum(rf ** 2 - (y - y0 + rf) ** 2, 0))
        half = np.where(y <= y0 - rf * (1 - math.sin(alpha)), straight, rounded) / math.cos(beta)
        values = np.where(y <= y0, theta - (radius * np.sin(theta) - pitch / 2 + half) / r, np.inf)
        k, step = int(np.argmin(values)), theta[1] - theta[0]
        low, high = max(-end, theta[k] - 3 * step), min(end, theta[k] + 3 * step)
    return float(values[k])


@pytest.mark.parametrize("name, i", VALUES)
def test_profile_agrees_with_the_generated_tooth(name, i):
    inp, r, p = profile_of(name, i, points=401)
    points = [p.flank[k] for k in (40, 280)] + [p.fillet[k] for k in (60, 200, 340)]
    for radius, psi in points:
        assert generated_half_angle(radius / r.module, inp.teeth[i], r.x[i], inp.helix_angle, inp.pressure_angle,
                                    inp.tool.dedendum, inp.tool.tip_radius) == pytest.approx(psi, abs=1e-6)


def test_fillet_curve_is_shared_with_the_involute_start():
    """L0, dip eğrisinin başladığı t'deki yarıçaptan gelir."""
    alpha, beta = math.radians(20), math.radians(18)
    start, limit, t0 = fillet_start(11, 0.1, beta, alpha, 1.25, 0.375)
    assert (start, limit) == involute_start(11, 0.1, beta, alpha, 1.25, 0.375) and limit < 0 and t0 > alpha
    radius = FilletCurve(11, 0.1, beta, alpha, 1.25, 0.375).point(t0)[0]
    base = 11 / (2 * math.cos(beta)) * math.cos(math.atan(math.tan(alpha) / math.cos(beta)))
    assert math.sqrt(radius ** 2 - base ** 2) == pytest.approx(start, rel=1e-9)
    assert fillet_start(20, 0, 0, alpha, 1.25, 0.375)[2] == alpha


# ------------------------------------------------------------------ çevre

def polygon_area(x, y):
    return 0.5 * abs(float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1])))


@pytest.mark.parametrize("name", ["duz", "D3", "D18"])
def test_outline(name):
    pair = design(case(name))
    inp, r = pair.inp, pair.result
    for i, center in enumerate((0.0, r.center_distance)):
        x, y = gear_outline(inp, r, i, points=400)
        assert (x[0], y[0]) == (x[-1], y[-1])
        radius = np.hypot(x - center, y)
        assert (radius.max(), radius.min()) == pytest.approx((r.da[i] / 2, r.df[i] / 2), rel=1e-9)
        assert polygon_area(x, y) == pytest.approx(r.area[i], rel=3e-3)


def test_mesh_position():
    """Pinyonun bir dişi +x'te, çarkın bir diş boşluğu −x'te (pinyona doğru); dönme dişlinin kendi merkezinde."""
    pair = design(case("duz"))
    inp, r = pair.inp, pair.result
    assert mesh_rotation(inp, 0) == 0 and mesh_rotation(inp, 1) == pytest.approx(math.pi - math.pi / 61)
    assert mesh_rotation(inp, 0, 0.1) == 0.1 and mesh_rotation(inp, 1, 0.1) - mesh_rotation(inp, 1) == pytest.approx(-2 / 61)
    x, y = gear_outline(inp, r, 0)
    assert np.hypot(x - r.da[0] / 2, y).min() < 1e-9
    x, y = gear_outline(inp, r, 1)
    assert np.hypot(x - (r.center_distance - r.df[1] / 2), y).min() < 1e-9
    turned = gear_outline(inp, r, 1, rotation=math.pi / 61)      # yarım adım: dişi pinyona bakar
    assert np.hypot(turned[0] - (r.center_distance - r.da[1] / 2), turned[1]).min() < 1e-9


# ------------------------------------------------------------------ dişler birbirine girmiyor

def deepest_overlap(inp, r, steps=15):
    """Bir adım boyunca, çarkın çevresinin pinyonun dişlerine en çok girdiği uzunluk [mm]; boşlukta eksi."""
    pinion, wheel = (tooth_profile(inp, r, i, 2000) for i in (0, 1))
    radii = np.concatenate([pinion.flank[:, 0], pinion.fillet[1:, 0]])[::-1]
    angles = np.concatenate([pinion.flank[:, 1], pinion.fillet[1:, 1]])[::-1]
    z1, z2 = inp.teeth
    # Çarkın bir dişinin (R, ψ) noktaları; yalnız pinyona yakın dişler alınır
    half = np.vstack([wheel.flank[::4], wheel.fillet[::4]])
    tip = np.linspace(0, wheel.flank[0, 1], 60)
    half = np.vstack([half, np.column_stack([np.full(60, wheel.tip_radius), tip])])
    tooth_r = np.tile(half[:, 0], 2)
    tooth_a = np.concatenate([half[:, 1], -half[:, 1]])
    worst = -math.inf
    for step in range(steps):
        turn = 2 * math.pi / z1 * step / steps
        axes = mesh_rotation(inp, 1, turn) + 2 * math.pi * np.arange(z2) / z2
        near = np.abs((axes - math.pi + math.pi) % (2 * math.pi) - math.pi)
        axes = axes[near < 1.0 + 2 * math.pi / z2]
        full = (axes[:, None] + tooth_a[None, :]).ravel()
        radius = np.tile(tooth_r, len(axes))
        x, y = r.center_distance + radius * np.cos(full), radius * np.sin(full)
        distance = np.hypot(x, y)
        inside = distance < pinion.tip_radius
        pitch = 2 * math.pi / z1
        offset = np.abs((np.arctan2(y[inside], x[inside]) - turn + pitch / 2) % pitch - pitch / 2)
        if inside.any():             # dip dairesinin altında malzeme bütün adımı doldurur
            allowed = np.interp(distance[inside], radii, angles, left=pitch / 2)
            worst = max(worst, float(np.max((allowed - offset) * distance[inside])))
    return worst


def test_teeth_do_not_enter_each_other():
    rng, checked = random.Random(5), 0
    while checked < 60:
        data = {"gear_pair": random_gear(rng)}
        try:
            inp, r = parse_gear_input(data), design(data).result
        except DesignError:
            continue
        if any(n.code.startswith("interference") for n in r.notices):
            continue
        assert deepest_overlap(inp, r) <= 1e-6 * r.module, data
        checked += 1


def test_interference_is_real():
    pair = design(case("D9"))
    assert any(n.code == "interference_1" for n in pair.result.notices)
    assert deepest_overlap(pair.inp, pair.result) > 5e-4 * pair.result.module

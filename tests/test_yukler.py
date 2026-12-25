"""İki elemanlı mil: kuvvetler, yük durumları, yorulma, rulmanlar ve iki düzlemde rijitlik.

Beklenen değerler programdan bağımsız hesaplanmıştır; bağıl tolerans %0,1.
Kuvvet N, moment N·m, uzunluk mm, sehim µm, eğim 10⁻⁴ rad.
"""
import copy
import math
from functools import lru_cache

import pytest
import yaml

from shaft_sizing.bearings import (
    BearingLoad,
    actual_life_hours,
    axial_factors,
    equivalent_load,
    required_dynamic_load,
    select_bearing,
)
from shaft_sizing.calculations import (
    analyze_shaft,
    axial_at,
    axial_loads,
    load_ratios,
    min_solid_diameter,
    moment_at,
    torque_at,
)
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import BearingSpec, ShaftStep
from shaft_sizing.pipeline import Analysis
from tests.test_selection import EXAMPLES

REL = 1e-3
INF = math.inf
OLD_EXAMPLES = ("kademeli", "ornek", "tasarim", "tasarim_cad", "tasarim_rijitlik")
NEW_EXAMPLES = ("ara_mil", "kasnak_disli")
SPLINE_DESIGNS = ("kamali_mil", "rijitlik-kamalı", "ara_mil-kamalı", "iki-kamalı", "bölünmüş")


def close(value, rel=REL, zero=1e-9):
    return pytest.approx(value, rel=rel, abs=zero)


# ------------------------------------------------------------------ tasarımlar

def to_elements(data):
    """Eski biçimdeki tasarımı 'elements' biçimine çevirir."""
    data = copy.deepcopy(data)
    data["elements"] = [{"type": "gear", **data.pop("gear")}, {"type": "coupling", **data.pop("coupling")}]
    if "stiffness" in data:
        stiffness = data["stiffness"]
        stiffness["masses_kg"] = [stiffness.pop("gear_mass_kg"), stiffness.pop("coupling_mass_kg")]
    for key in (*data.get("keys", ()), *data.get("press_fits", ()), *data.get("splines", ())):
        key["location"] = {"gear": 1, "coupling": 2}[key["location"]]
    return data


def _press_design(name):
    """'rijitlik-oto': tasarim_rijitlik, bütün βk'ler otomatik; 'rijitlik-sıkı': ayrıca dişlisi sıkı geçmeli (eski biçim);
    'ara_mil-sıkı': 1. dişlisi sıkı geçmeli ara_mil, bütün βk'ler otomatik."""
    data = design("ara_mil" if name.startswith("ara_mil") else "tasarim_rijitlik")
    sections = data["fatigue"]["sections"]
    for section in sections:
        section["beta_k"] = "auto"
    if name == "rijitlik-sıkı":
        sections[1]["notch"] = "sıkı geçme"
        data["keys"] = data["keys"][1:]
        data["press_fits"] = [{"name": "Dişli sıkı geçmesi", "location": "gear", "hub_width_mm": 40, "hub_outer_mm": 60,
                               "friction": 0.12, "slip_safety": 2, "hub_yield_mpa": 335}]
    if name == "ara_mil-sıkı":
        sections[1] |= {"name": "1. dişli sıkı geçmesi", "notch": "sıkı geçme"}
        sections.insert(2, {"name": "1. dişli göbek kenarı", "x_mm": 82.5, "notch": "sıkı geçme", "beta_k": "auto"})
        data["keys"] = data["keys"][1:]
        data["press_fits"] = [{"name": "1. dişli sıkı geçmesi", "location": 1, "hub_width_mm": 45, "hub_outer_mm": 80,
                               "friction": 0.12, "slip_safety": 1.5, "hub_yield_mpa": 335}]
        data["cad"] = {"fillets": [{"x_mm": x, "r_mm": r} for x, r in ((15, 1.5), (85, 2), (110, 2), (170, 1.5))]}
    return data


def _spline_design(name):
    """'rijitlik-kamalı': dişlisi kamalı rijitlik-oto (eski biçim); 'ara_mil-kamalı': 2. dişlisi kamalı ara_mil;
    'iki-kamalı': kaplini de kamalı kamali_mil; 'bölünmüş': kamalı kademesi x = 60'ta ikiye bölünmüş kamali_mil."""
    if name == "rijitlik-kamalı":
        data = design("rijitlik-oto")
        data["fatigue"]["sections"][1] |= {"name": "Dişli kamaları", "notch": "kamalı mil"}
        data["keys"] = data["keys"][1:]
        data["splines"] = [{"name": "Dişli kamaları", "location": "gear", "hub_width_mm": 40, "centering": "side",
                            "p_allow_mpa": 30}]
        return data
    if name == "ara_mil-kamalı":
        data = design("ara_mil")
        data["fatigue"]["steps"][3]["diameter_mm"] = 36
        data["fatigue"]["sections"][4] |= {"name": "2. dişli kamaları", "notch": "kamalı mil", "beta_k": "auto"}
        data["keys"] = data["keys"][:1]
        data["splines"] = [{"name": "2. dişli kamaları", "location": 2, "hub_width_mm": 50, "p_allow_mpa": 40}]
        return data
    data = design("kamali_mil")
    fat = data["fatigue"]
    if name == "iki-kamalı":
        del data["keys"]
        data["splines"].append({"name": "Kaplin kamaları", "location": 2, "hub_width_mm": 70, "centering": "side",
                                "p_allow_mpa": 40})
        fat["sections"][4] |= {"name": "Kaplin kamaları", "notch": "kamalı mil"}
    else:
        fat["steps"][1:2] = [{"start_mm": 15, "end_mm": 60, "diameter_mm": 42},
                             {"start_mm": 60, "end_mm": 140, "diameter_mm": 42}]
        fat["sections"].insert(1, {"name": "Kama çıkışı", "x_mm": 60, "notch": "kamalı mil", "beta_k": "auto"})
    return data


def design(name):
    """Örnek dosyalar; 'helis': tasarim_rijitlik'in dişlisi 20° sağ helis; 'zor': eğik açılar ve ek kuvvetler."""
    if name in SPLINE_DESIGNS[1:]:
        return _spline_design(name)
    if name in ("rijitlik-oto", "rijitlik-sıkı", "ara_mil-sıkı"):
        return _press_design(name)
    file = {"helis": "tasarim_rijitlik", "zor": "ara_mil"}.get(name, name)
    data = yaml.safe_load((EXAMPLES / f"{file}.yaml").read_text(encoding="utf-8"))
    if name == "helis":
        data = to_elements(data)
        data["elements"][0] |= {"helix_angle_deg": 20, "hand": "right"}
    if name == "zor":
        data["elements"][0] |= {"mesh_angle_deg": 35, "hand": "left"}
        data["elements"][1] = {"type": "pulley", "x_mm": 140, "diameter_mm": 150, "force_factor": 1.8,
                               "pull_angle_deg": 250}
        data["bearings"]["locating"] = "B"
        data["extra_loads"] = [{"name": "Zincir", "x_mm": 100, "fy_n": -300, "fz_n": 200, "fa_n": 150},
                               {"name": "Uç", "x_mm": 205, "fz_n": -120}]
    return data


def with_ratio(data, ratio):
    data = copy.deepcopy(data)
    if ratio != 1 or "torque_ratio" in data["fatigue"]:
        data["fatigue"]["torque_ratio"] = ratio
    return data


def analyze(data):
    return Analysis(parse_input(data, base_dir=EXAMPLES)).run()


@lru_cache(maxsize=None)
def run(name, ratio=1.0):
    return analyze(with_ratio(design(name), ratio))


def inner(a, x, side=0, case=0):
    """x [mm] kesitinde (M_y, M_z, N, T)."""
    c, inp, x = a.res.cases[case], a.inp, x / 1e3
    xa, xb = inp.bearing_a_x, inp.bearing_b_x
    planes = (("fy", "my", c.reaction_a.ry, c.reaction_b.ry), ("fz", "mz", c.reaction_a.rz, c.reaction_b.rz))
    m = [moment_at(x, [(f.x, getattr(f, force)) for f in c.forces] + [(xa, ra), (xb, rb)], side,
                   [(f.x, getattr(f, couple)) for f in c.forces]) for force, couple, ra, rb in planes]
    return (*m, axial_at(x, side, axial_loads(c.forces, inp.locating_x)), torque_at(x, side, c.torques))


# ------------------------------------------------------------------ kuvvetler ve tepkiler

@pytest.mark.parametrize("name, torque, sizes, components", [
    ("ara_mil", 131.303, [(1313.03, 488.58, 279.09), (3501.41, 1302.88, 744.25)],
     [(-488.58, 1313.03, -279.09), (1302.88, 3501.41, 744.25)]),
    ("kasnak_disli", 39.7887, [994.72, (994.72, 362.05, 0)], [(0, 994.72, 0), (362.05, 994.72, 0), (-40, 0, 0)]),
    ("helis", 47.7465, [(954.93, 369.87, 347.57)], [(-369.87, -954.93, 347.57)]),
])
def test_forces(name, torque, sizes, components):
    res = run(name).res
    assert res.torque == close(torque)
    for f, size in zip(res.element_forces, sizes):
        actual = f.belt if isinstance(size, float) else (f.tangential, f.radial, f.axial)
        assert actual == close(size)
    assert len(res.forces) == len(components)
    for f, expected in zip(res.forces, components):
        assert (f.fy, f.fz, f.fx) == close(expected)


@pytest.mark.parametrize("name, a, b, axial", [
    ("ara_mil", (230.23, -1969.54, 1982.95), (-1044.53, -2844.89, 3030.59), -465.15),
    ("kasnak_disli", (-116.52, -1823.65, 1827.37), (-205.53, -165.79, 264.06), 0),
    ("helis", (98.04, 477.46, 487.43), (271.83, 477.46, 549.42), -347.57),
])
def test_reactions(name, a, b, axial):
    res = run(name).res
    for reaction, expected in ((res.reaction_a, a), (res.reaction_b, b)):
        assert (reaction.ry, reaction.rz, reaction.resultant) == close(expected)
    assert res.cases[0].axial_reaction == close(axial)


@pytest.mark.parametrize("name, locating, zones", [
    ("ara_mil", None, [(-5, 0), (30, 465.15), (100, 744.25), (170, 0), (205, 0)]),
    ("kasnak_disli", None, [(-30, 0), (50, 0), (150, 0)]),
    ("helis", None, [(50, 347.57), (150, 0), (250, 0)]),
    ("helis", "B", [(50, 0), (150, -347.57), (250, 0)]),
])
def test_axial_force_zones(name, locating, zones):
    data = design(name)
    if locating:
        data["bearings"]["locating"] = locating
    a = analyze(data)
    for x, expected in zones:
        assert inner(a, x)[2] == close(expected), x


@pytest.mark.parametrize("name, x, left, right", [
    ("ara_mil", 60, 118.977, 119.010), ("ara_mil", 140, 174.198, 181.835), ("kasnak_disli", 0, 64.709, 64.709),
    ("kasnak_disli", 95, 22.445, 22.445), ("helis", 100, 48.743, 54.942),
])
def test_moments_on_both_sides(name, x, left, right):
    a, dist = run(name), run(name).res.distributions
    for side, expected in ((-1, left), (1, right)):
        assert math.hypot(*inner(a, x, side)[:2]) == close(expected)
        plotted = [m for xi, s, m in zip(dist.x, dist.side, dist.moment_resultant) if s == side and abs(xi - x / 1e3) < 1e-9]
        assert plotted == close([expected])


def test_equilibrium_of_the_whole_shaft():
    """Bütün kuvvetler ve kuvvet çiftleriyle, herhangi bir noktaya göre denge (tepki formülünden bağımsız)."""
    for name in ("ara_mil", "helis", "zor"):
        a = run(name)
        for c in a.res.cases:
            for force, couple, ra, rb in (("fy", "my", c.reaction_a.ry, c.reaction_b.ry),
                                          ("fz", "mz", c.reaction_a.rz, c.reaction_b.rz)):
                loads = [(f.x, getattr(f, force)) for f in c.forces] + [(a.inp.bearing_a_x, ra), (a.inp.bearing_b_x, rb)]
                assert sum(v for _, v in loads) == pytest.approx(0, abs=1e-8)
                moment = sum(v * (0.777 - x) for x, v in loads) + sum(getattr(f, couple) for f in c.forces)
                assert moment == pytest.approx(0, abs=1e-8)     # sağ uçtan sonra eğilme momenti kalmaz
            assert sum(f.fx for f in c.forces) + c.axial_reaction == pytest.approx(0, abs=1e-9)


# ------------------------------------------------------------------ yük durumları

def test_load_cases():
    assert load_ratios(1) == (1,)
    assert set(load_ratios(0)) == {1, 0}
    assert set(load_ratios(0.4)) == {1, 0.4}
    assert set(load_ratios(-0.4)) == {1, -0.4, 0}
    assert [c.ratio for c in run("ara_mil", -1).res.cases][0] == 1      # ilk durum hep tam tork


def test_forces_follow_the_torque():
    """r·T'de Ft ve Fa işaretiyle, Fr büyüklüğüyle değişir; kayış kuvveti ve ek kuvvet değişmez."""
    full, reverse, idle = run("ara_mil", -0.4).res.cases
    assert (reverse.ratio, idle.ratio) == (-0.4, 0)
    assert (reverse.forces[0].fy, reverse.forces[0].fz, reverse.forces[0].fx) == close(
        (-0.4 * 488.58, -0.4 * 1313.03, 0.4 * 279.09))
    assert (reverse.forces[1].fy, reverse.forces[1].fz, reverse.forces[1].fx) == close(
        (0.4 * 1302.88, -0.4 * 3501.41, -0.4 * 744.25))
    assert [f.torque for f in reverse.torques] == close([-0.4 * f.torque for f in full.torques])
    assert all(v == 0 for f in idle.forces for v in (f.fy, f.fz, f.fx, f.my, f.mz))
    for case in run("kasnak_disli", -1).res.cases:
        belt, _, extra = case.forces
        assert (belt.fy, belt.fz) == close((0, 994.72)) and (extra.fy, extra.fz, extra.fx) == (-40, 0, 0)


def test_zero_torque_can_be_the_worst_case():
    """Fr ek kuvvete karşı koyuyorsa en büyük moment torksuz durumdadır."""
    data = with_ratio(design("ara_mil"), -1)
    data["elements"] = [{"type": "gear", "x_mm": 60, "pitch_diameter_mm": 200, "pressure_angle_deg": 40,
                         "mesh_angle_deg": 180}, {"type": "coupling", "x_mm": 160}]
    data["extra_loads"] = [{"name": "Ağırlık", "x_mm": 60, "fy_n": -4000}]
    data.pop("keys")
    a = analyze(data)
    assert a.res.max_moment_ratio == 0 and a.res.max_moment == close(4000 * 0.06 * 0.14 / 0.2)
    assert a.stiff.y_max.ratio == 0 and a.sres.bearings[0].governing_load.ratio == 0
    seat = next(s for s in a.fres.sections if s.section.x == pytest.approx(0.06))
    assert seat.governing.bending_case.ratio == 0


@pytest.mark.parametrize("name, ratio, d_min, x, side, governing", [
    ("ara_mil", 1, 23.3686, 140, -1, 1), ("ara_mil", 0, 23.3686, 140, -1, 1), ("ara_mil", -1, 23.5492, 140, -1, -1),
    ("kasnak_disli", 1, 17.1709, 0, None, 1), ("kasnak_disli", 0, 17.1709, 0, None, 1),
    ("kasnak_disli", -1, 18.0038, 95, -1, -1), ("helis", 1, 16.8082, 100, 1, 1),
])
def test_static_diameter(name, ratio, d_min, x, side, governing):
    a = run(name, ratio)
    c, d = a.res.critical, a.res.min_diameter
    assert d * 1e3 == close(d_min)
    assert c.x * 1e3 == pytest.approx(x) and (side is None or c.side == side) and c.ratio == governing
    # Bulunan çapta von Mises gerilmesi tam sınırdadır
    sigma = 32 * c.moment / (math.pi * d ** 3) + 4 * abs(c.axial) / (math.pi * d ** 2)
    tau = 16 * c.torque / (math.pi * d ** 3)
    assert math.hypot(sigma, math.sqrt(3) * tau) == close(a.inp.yield_strength / a.inp.safety_factor, 1e-9)


@pytest.mark.parametrize("moment, torque, axial, d", [(0, 0, 100_000, 29.1346), (100, 50, 500_000, 65.9344),
                                                      (0, 0, -100_000, 29.1346), (100, -50, -500_000, 65.9344)])
def test_static_diameter_with_dominant_axial_force(moment, torque, axial, d):
    """Re = 300 MPa, S = 2; M = T = 0 iken d = √(4·|N|·S/(π·Re))."""
    assert min_solid_diameter(moment, torque, 300e6, 2, axial) * 1e3 == close(d, 1e-5)


@pytest.mark.parametrize("name, ratio", [("ara_mil", 1), ("ara_mil", -1), ("ara_mil", 0), ("zor", 0), ("zor", -0.4)])
def test_equivalent_moment_gives_the_diameter(name, ratio):
    """Raporda yazılan eşdeğer moment, eksenel kuvvetin payı ile birlikte d_min'i verir."""
    a = run(name, ratio)
    c = a.res.critical
    assert c.axial != 0
    d3 = c.equivalent * 16 * a.inp.safety_factor / (math.pi * a.inp.yield_strength)
    assert d3 == close(a.res.min_diameter ** 3, 1e-9)
    assert c.equivalent == close(math.hypot(2 * (c.moment + abs(c.axial) * a.res.min_diameter / 8),
                                            math.sqrt(3) * c.torque), 1e-9)


# ------------------------------------------------------------------ yorulma

FATIGUE = {      # her kesitte S_yorulma, S_akma, gerekli çap
    ("ara_mil", 1): [(13.466, 28.200, 15.467), (4.7456, 8.4452, 26.147), (4.4249, 7.8383, 26.754),
                     (3.9273, 7.2846, 27.829), (3.1902, 7.7548, 29.671), (4.4083, 9.7670, 22.751)],
    ("ara_mil", 0): [(13.086, 28.200, 15.541), (4.2922, 8.4452, 26.849), (4.0967, 7.8383, 27.281),
                     (3.6979, 7.2846, 28.256), (3.0977, 6.6905, 30.036), (4.4083, 9.7670, 22.751)],
    ("ara_mil", -1): [(12.645, 28.017, 15.651), (3.4742, 8.4452, 28.753), (3.4395, 7.8383, 28.855),
                      (3.1821, 7.2518, 29.661), (2.6898, 6.5386, 31.485), (4.4083, 9.7670, 22.751)],
    ("kasnak_disli", 1): [(INF, 8.9495, 13.351), (4.6106, 6.7628, 16.763), (2.7450, 6.1726, 22.469),
                          (3.6673, 6.9822, 20.410), (17.877, 19.838, 14.626), (14.294, 19.015, 15.648),
                          (15.648, 34.275, 12.308)],
    ("kasnak_disli", 0): [(7.6390, 8.9495, 14.119), (4.0716, 6.7628, 17.317), (2.6874, 6.1726, 22.593),
                          (3.2474, 6.9822, 21.185), (7.4222, 18.126, 19.133), (9.2142, 19.015, 17.795),
                          (11.494, 25.176, 13.666)],
    ("kasnak_disli", -1): [(3.8926, 8.9495, 17.466), (3.1376, 6.7628, 18.820), (2.4865, 6.1726, 23.174),
                           (2.7704, 6.0682, 22.320), (4.3374, 9.7645, 22.879), (3.8535, 9.2535, 23.840),
                           (4.5518, 9.9701, 18.790)],
    ("helis", 1): [(28.234, 53.888, 10.094), (5.8216, 11.372, 20.918), (7.7622, 12.958, 19.051),
                   (24.298, 10.733, 14.280), (INF, 7.4579, 14.187), (INF, 7.4579, 14.187)],
}


@pytest.mark.parametrize("name, ratio", FATIGUE)
def test_fatigue_sections(name, ratio):
    fres = run(name, ratio).fres
    assert len(fres.sections) == len(FATIGUE[name, ratio])
    for s, (fatigue, yielding, required) in zip(fres.sections, FATIGUE[name, ratio]):
        stress = s.governing.stress
        assert (stress.safety_fatigue, stress.safety_yield) == close((fatigue, yielding)), s.section.name
        assert s.required_diameter * 1e3 == close(required), s.section.name
    assert fres.overall_status == "UYGUN" and not fres.coverage_warnings


def test_axial_stress_parts():
    """Ortalama ve genlik ayrı toplanır: σ_çd ve σ_çg, N₁ ile N_R'den."""
    a = run("ara_mil", -0.4)
    s = a.fres.sections[1]                    # x = 60 mm, Ø35
    area = math.pi * 0.035 ** 2 / 4
    for side in s.sides:
        n1 = 465.15 if side.side < 0 else 744.25
        stress = side.stress
        assert stress.axial_mean == close(n1 * 0.6 / 2 / area)
        assert stress.axial_amplitude == close(n1 * 1.4 / 2 / area)
        tau = 16 * (abs(side.torque) or 0) / (math.pi * 0.035 ** 3)
        assert stress.sigma_mean == close(math.hypot(stress.axial_mean, math.sqrt(3) * tau * 0.3))
        assert stress.sigma_amplitude == close(
            math.hypot(stress.sigma_bending + stress.axial_amplitude, math.sqrt(3) * tau * 0.7))


def test_axially_loaded_section_is_not_unloaded():
    """Yalnız eksenel kuvvet taşıyan kesit de hesaplanır: M = T = 0, N ≠ 0."""
    data = design("ara_mil")
    data["elements"] = [{"type": "coupling", "x_mm": 100}, {"type": "coupling", "x_mm": 150}]
    data["extra_loads"] = [{"name": "İtme", "x_mm": 60, "fa_n": 5000}]
    data.pop("keys")
    a = analyze(data)
    seat = a.fres.sections[0]                 # x = 15 mm, Ø30
    assert seat.status == "UYGUN" and seat.governing.moment == seat.governing.torque == 0
    assert seat.governing.stress.safety_yield == close(335 / (5000 / (math.pi * 15 ** 2)))
    assert seat.governing.stress.no_fatigue and seat.required_diameter is not None
    assert a.fres.sections[2].unloaded        # x = 85 mm: itme sabit yatakta kalır


# ------------------------------------------------------------------ rulmanlar ve federler

@pytest.mark.parametrize("name, ratio, index, bearing, p, life, s0", [
    ("ara_mil", 1, 0, "6206", 1983.0, 44703, 5.648), ("ara_mil", 1, 1, "6306", 3030.6, 38822, 5.279),
    ("ara_mil", -1, 0, "6206", 1996.7, 43789, None),
    ("kasnak_disli", 1, 0, "6305", 1827.4, 36454, 6.348), ("kasnak_disli", 1, 1, "6005", 264.06, None, None),
    ("kasnak_disli", 0, 1, "6005", 359.49, None, None), ("kasnak_disli", -1, 1, "6005", 907.77, None, None),
    ("helis", 1, 0, "6005", 856.4, 44721, 13.44), ("helis", 1, 1, "6005", 549.42, 169346, None),
])
def test_bearings(name, ratio, index, bearing, p, life, s0):
    b = run(name, ratio).sres.bearings[index]
    assert b.selected.name == bearing and b.status == "UYGUN"
    assert b.chosen.dynamic.p == close(p) and b.c_required == close(p * b.life_mrev ** (1 / 3))
    if life:
        assert b.life_hours == close(life)
    if s0:
        assert b.s0 == close(s0)


def test_axial_factors_in_the_examples():
    a = run("ara_mil").sres.bearings[0].chosen.dynamic
    assert (a.q, a.e, a.load.axial / a.load.radial) == close((0.5814, 0.2481, 0.2346)) and not a.combined
    h = run("helis").sres.bearings[0].chosen.dynamic
    assert (h.e, h.y) == close((0.2643, 1.6786)) and h.combined
    assert all(load.axial == 0 for load in run("ara_mil", -1).sres.bearings[1].loads)      # serbest yatak


@pytest.mark.parametrize("q, e, y", [(0.3, 0.22, 2), (0.5, 0.24, 1.8), (0.9, 0.28, 1.6), (1.6, 0.32, 1.4), (3, 0.36, 1.2),
                                     (6, 0.43, 1)])
def test_axial_factor_columns(q, e, y):
    """Bileşik yük tablosunun altı sütunu; e, Fa/Fr sınırının iki yanında da sınanır."""
    assert axial_factors(q) == close((e, y), 1e-12)
    c0, f0, fa = 10_000.0, 14.0, q * 10_000 / 14
    below, above = (equivalent_load(BearingLoad(1, fa / ratio, fa), f0, c0) for ratio in (0.99 * e, 1.01 * e))
    assert below.p == below.load.radial and not below.combined
    assert above.combined and above.p == close(max(above.load.radial, 0.56 * above.load.radial + y * fa), 1e-9)


def test_locating_bearing_takes_the_axial_load():
    data = design("helis")
    data["bearings"]["locating"] = "B"
    a, b = analyze(data).sres.bearings
    assert a.chosen.dynamic.p == close(487.43)
    assert b.chosen.dynamic.p == close(891.08) and b.life_hours == close(39695)


@pytest.mark.parametrize("fr, fa, f0, c0, p, p0", [
    (1000, 100, 14, 6550, 1000, 1000), (1000, 500, 14, 7800, 1360.64, 1000), (1000, 2000, 14, 7800, 2881.37, 1600),
    (0, 500, 13, 6550, 786.80, 250), (2000, 480, 14, 11200, 2000, 2000), (1000, 250, 14, 17500, 1060, 1000),
    (1000, 3400, 14, 7800, None, None),
])
def test_equivalent_load(fr, fa, f0, c0, p, p0):
    found = equivalent_load(BearingLoad(1, fr, fa), f0, c0)
    if p is None:
        assert found is None                  # tablo dışı, q > 6
    else:
        assert (found.p, found.p0) == close((p, p0))


SEAT = (ShaftStep(0.0, 0.1, 0.025),)


def spec(name, outer, c, c0, f0=14.0):
    return BearingSpec(name, 0.025, outer, 0.01, c, c0, f0)


def test_too_much_axial_load_eliminates_the_bearing():
    small, big = spec("küçük", 0.047, 1e6, 7800), spec("büyük", 0.062, 1e6, 60000)
    loads = (BearingLoad(1, 1000, 3400),)
    b = select_bearing("A", 0.05, 1000, SEAT, (small, big), 1000, 1000, loads)
    assert b.selected is big and b.candidates[0].dynamic is None and not b.candidates[0].strong_enough
    alone = select_bearing("A", 0.05, 1000, SEAT, (small,), 1000, 1000, loads)
    assert alone.status == "YETERSİZ" and "eksenel yük" in alone.reasons[0]


def test_largest_equivalent_loads_of_all_cases_are_used():
    """P ve P0 ayrı durumlardan gelebilir."""
    loads = (BearingLoad(1, 1000, 500), BearingLoad(-1, 1200, 0))
    b = select_bearing("A", 0.05, 1000, SEAT, (spec("6205", 0.052, 14800, 7800),), 1000, 1000, loads)
    assert (b.chosen.dynamic.p, b.chosen.dynamic.load.ratio) == (close(1360.64), 1)
    assert (b.chosen.static.p0, b.chosen.static.load.ratio) == (1200, -1)
    assert b.c_required == close(required_dynamic_load(1360.64, 60)) and b.s0 == close(7800 / 1200)
    assert b.life_hours == close(actual_life_hours(14800, 1360.64, 1000))


def test_catalog_without_f0(tmp_path):
    """f0'ı olmayan özel katalog yalnız eksenel yük varsa hata verir."""
    catalog = yaml.safe_load((EXAMPLES.parent / "shaft_sizing/data/bearing_catalog.yaml").read_text(encoding="utf-8"))
    for item in catalog["bearings"]:
        assert item.pop("f0") > 0
    path = tmp_path / "katalog.yaml"
    path.write_text(yaml.safe_dump(catalog), encoding="utf-8")
    radial, axial = design("tasarim_rijitlik"), design("helis")
    for data in (radial, axial):
        data["bearings_design"]["catalog"] = str(path)
    assert analyze(radial).sres.bearings[0].life_hours == run("tasarim_rijitlik").sres.bearings[0].life_hours
    with pytest.raises(InputError, match="Yatak A eksenel yük taşıyor .* 'f0'"):
        analyze(axial)


@pytest.mark.parametrize("name, sizes", [
    ("ara_mil", [(10, 8, 40), (10, 8, 40)]), ("kasnak_disli", [(6, 6, 25), (8, 7, 20)]),
])
def test_keys(name, sizes):
    sres = run(name).sres
    assert [tuple(round(v * 1e3, 6) for v in (k.size.b, k.size.h, k.length)) for k in sres.keys] == sizes
    assert sres.overall_status == "UYGUN" and not sres.coverage_warnings


# ------------------------------------------------------------------ rijitlik

STIFFNESS = {    # 1. ve 2. elemanda sehim (düşey, yatay), en büyük sehim, x, θ_A, θ_B, θ_max, yeri
    ("ara_mil", 1): ((31.318, 3.909, 31.074), (36.115, 7.624, 35.301), 39.813, 113.4, 5.7636, 7.1683, 7.1683, 200),
    ("ara_mil", -1): ((31.397,), (35.955,), 39.770, None, 5.7951, 7.0955, 7.0955, 200),
    ("kasnak_disli", 1): ((45.226, -8.097, 44.496), (6.6695, 6.615, 0.847), 67.413, -90, 3.0190, 1.3079, 8.8776, -65),
    ("kasnak_disli", 0): ((60.149,), (15.618,), 88.120, -90, 5.2228, 2.6178, 11.188, -65),
    ("kasnak_disli", -1): ((76.137,), (32.732,), 110.247, -90, 7.6961, 5.8212, 13.644, -65),
    ("helis", 1): ((18.963, -6.482, -17.821), (15.236, 5.818, 14.081), 22.854, 290, 2.8236, 2.5393, 2.8236, 0),
}


@pytest.mark.parametrize("name, ratio", STIFFNESS)
def test_deflection_and_slope(name, ratio):
    first, second, y_max, y_x, slope_a, slope_b, slope_max, slope_x = STIFFNESS[name, ratio]
    a = run(name, ratio)
    c = a.stiff.case(ratio)
    for i, expected in enumerate((first, second)):
        assert c.y_elements[i].value * 1e6 == close(expected[0])
        if len(expected) > 1:
            assert [v * 1e6 for v in c.components(0, a.inp.elements[i].x)] == close(expected[1:], 2e-3)
    assert c.y_max.value * 1e6 == close(y_max)
    assert y_x is None or c.y_max.x * 1e3 == pytest.approx(y_x, abs=0.1)
    assert [p.value * 1e4 for p in (c.slope_a, c.slope_b, c.slope_max)] == close([slope_a, slope_b, slope_max])
    assert c.slope_max.x * 1e3 == pytest.approx(slope_x)


@pytest.mark.parametrize("name, left, span, right", [
    ("ara_mil", 6.916, 39.813, 8.602), ("kasnak_disli", 67.413, 6.670, 1.569), ("helis", 2.824, 18.965, 22.854),
])
def test_largest_deflection_of_each_zone(name, left, span, right):
    """A'nın solu, yataklar arası, B'nin sağı."""
    a = run(name)
    for r in (a.stiff, a.stiff.case(1)):
        assert [p.value * 1e6 for p in (r.y_left, r.y_span, r.y_right)] == close([left, span, right])
        assert r.y_left.x <= a.inp.bearing_a_x <= r.y_span.x <= a.inp.bearing_b_x <= r.y_right.x


@pytest.mark.parametrize("name, speeds, hand, twist", [
    ("ara_mil", (36286, 134155, 674031), 41585, (0.0092229, 0.0110031)),
    ("kasnak_disli", (18728, 67227, 393792), 19425, (0.0105503, 0.0213592)),
    ("helis", (29181, 53748, 352583), 49428, None),
])
def test_critical_speeds_and_twist(name, speeds, hand, twist):
    r = run(name).stiff
    assert [c.speed for c in r.critical] == close(speeds) and r.hand_speed == close(hand)
    assert twist is None or (r.twist_mean, r.twist_worst.rate) == close(twist)


@pytest.mark.parametrize("name, ratio, status, deflection, slope", [
    ("ara_mil", 1, "UYGUN", True, True), ("ara_mil", 0, "UYGUN", True, True), ("ara_mil", -1, "UYGUN", True, True),
    ("kasnak_disli", 1, "UYGUN", True, True), ("kasnak_disli", 0, "YETERSİZ", True, False),
    ("kasnak_disli", -1, "YETERSİZ", False, False), ("helis", 1, "UYGUN", True, True),
])
def test_decision(name, ratio, status, deflection, slope):
    a = run(name, ratio)
    assert (a.overall, a.stiff.status, a.stiff.deflection_ok, a.stiff.slope_ok) == (status, status, deflection, slope)
    if not deflection:
        assert a.stiff.y_max.ratio == ratio and any("r = −1" in reason for reason in a.stiff.reasons)


def test_hand_check_uses_the_first_loaded_element_with_mass():
    data = design("ara_mil")
    data["stiffness"]["masses_kg"] = [0, 1.6]
    r = analyze(data).stiff
    assert r.hand_index == 1
    assert r.hand_speed == close(30 / math.pi * math.sqrt(r.hand_stiffness / 1.6), 1e-9)
    data["stiffness"]["masses_kg"] = [0, 0]
    assert analyze(data).stiff.hand_speed is None


def test_resultant_peak_is_found_inside_elements():
    """En büyük bileşke, sık taramayla bulunanla aynı (bağıl 10⁻⁴)."""
    for name, ratio in (("ara_mil", 1), ("kasnak_disli", -1), ("zor", -0.4)):
        for c in run(name, ratio).stiff.cases:
            start, end = c.beam.x[0], c.beam.x[-1]
            scanned = max(math.hypot(*c.deflection_at(start + (end - start) * i / 20000)) for i in range(20001))
            assert c.y_max.value == pytest.approx(scanned, rel=1e-4) and c.y_max.value >= scanned * (1 - 1e-12)


# ------------------------------------------------------------------ simetri

def negate(item, *fields):
    for field in fields:
        if field in item:
            item[field] = -item[field]


def reverse_rotation(data):
    data["rotation"] = {"cw": "ccw", "ccw": "cw"}[data.get("rotation", "cw")]


def mirrored(data):
    """Düşey düzleme göre ayna: açılar, dönüş, helis yönü ve yatay kuvvetler ters."""
    data = copy.deepcopy(data)
    reverse_rotation(data)
    for e in data["elements"]:
        negate(e, "mesh_angle_deg", "pull_angle_deg")
        if "hand" in e:
            e["hand"] = {"right": "left", "left": "right"}[e["hand"]]
    for load in data.get("extra_loads", ()):
        negate(load, "fz_n")
    return data


def turned(data):
    """Uçtan uca çevirme: x → −x; helis yönü aynı kalır, sabit yatak öbür uçta olur."""
    data = copy.deepcopy(data)
    reverse_rotation(data)
    b = data["bearings"]
    data["bearings"] = {"a_mm": -b["b_mm"], "b_mm": -b["a_mm"], "locating": {"A": "B", "B": "A"}[b.get("locating", "A")]}
    for e in data["elements"]:
        negate(e, "x_mm", "mesh_angle_deg", "pull_angle_deg")
    for load in data.get("extra_loads", ()):
        negate(load, "x_mm", "fz_n", "fa_n")
    for s in data["fatigue"]["steps"]:
        s["start_mm"], s["end_mm"] = -s["end_mm"], -s["start_mm"]
    for s in (*data["fatigue"]["sections"], *data.get("cad", {}).get("fillets", ())):
        negate(s, "x_mm")
    return data


def finite(values):
    return [0.0 if v is None or math.isinf(v) else abs(v) for v in values]


def bearing_values(a):
    """A ve B yatağının sonuçları."""
    return [finite([*(getattr(c, f"reaction_{label}").resultant for c in a.res.cases), b.chosen.dynamic.p,
                    b.chosen.static.p0, b.c_required, b.life_hours, b.s0, slope])
            for label, b, slope in zip("ab", a.sres.bearings, (a.stiff.slope_a, a.stiff.slope_b))]


def press_values(p):
    """Sıkı geçmenin bütün sayıları: gerekenler ve her geçmenin değerleri."""
    return [p.force, p.compliance, p.rotation_loss, p.p_required, p.u_required,
            *(v for c in p.candidates for v in (c.p_min, c.slip_safety, c.p_max, c.hub_safety, c.shaft_safety,
                                                c.temperature, c.press_force))]


def spline_values(s):
    """Kamalı milin denenen bütün profilleri."""
    return [v for c in s.tried for v in (c.force, c.pressure, c.required_length)]


def other_values(a):
    r = a.stiff
    values = {"statik": [a.res.torque, a.res.max_moment, a.res.min_diameter, *(c.max_moment for c in a.res.cases),
                         *(c.axial_reaction for c in a.res.cases)],
              "rijitlik": [*(p.value for c in r.cases for p in (*c.y_elements, c.y_span, c.y_max, c.slope_max)),
                           *(c.speed for c in r.critical), r.hand_speed, r.twist_mean, r.twist_worst.rate],
              "feder": [v for k in a.sres.keys for v in (k.length, k.p_shaft, k.p_hub, k.tau)]}
    for p in a.sres.press_fits:
        values[f"sıkı geçme, {p.spec.name}"] = press_values(p)
    for s in a.sres.splines:
        values[f"kamalı mil, {s.spec.name}"] = spline_values(s)
    for s in a.fres.sections:
        g = s.governing.stress
        values[s.section.name] = [s.governing.moment, g.sigma_mean, g.sigma_amplitude, g.safety_fatigue,
                                  g.safety_yield, s.required_diameter]
    return {name: finite(v) for name, v in values.items()}


def shoulder_values(a, turn=1):
    """Eksenel kuvvetin dayandığı yüzeyler; turn = −1: uçtan uca çevrilmiş mildeki karşılıkları."""
    names = {"A yatağı": "B yatağı", "B yatağı": "A yatağı"} if turn < 0 else {}
    return {(names.get(s.label, s.label), turn * s.direction): (
        turn * s.side, s.ratio, s.has_shoulder, s.neighbour, close(s.force, 1e-7),
        close(turn * s.boundary), None if s.gap is None else close(s.gap)) for s in a.sres.supports}


def mounting_values(a, turn=1):
    """Parçaların takılabildiği uçlar; turn = −1: uçtan uca çevrilmiş mildeki karşılıkları."""
    names = {"Yatak A": "Yatak B", "Yatak B": "Yatak A"} if turn < 0 else {}
    return {names.get(m.label, m.label): (m.from_left, m.from_right)[::turn] for m in a.sres.mounting}


@pytest.mark.parametrize("free", ["ball", "roller"])
@pytest.mark.parametrize("ratio", [1, 0, -1, -0.4])
@pytest.mark.parametrize("name", [*NEW_EXAMPLES, "zor", "siki_gecme", "kamali_mil", "ara_mil-kamalı"])
def test_mirror_and_end_to_end_turn(name, ratio, free):
    data = with_ratio(design(name), ratio)
    data["bearings_design"]["free_bearing"] = free
    base = run(name, ratio) if free == "ball" else analyze(data)
    assert {b.kind for b in base.sres.bearings} == {"ball", free}
    assert bool(base.sres.supports) == (name not in ("kasnak_disli", "kamali_mil"))      # ikisinde eksenel kuvvet yok
    for transform, swap in ((mirrored, False), (turned, True)):
        a = analyze(transform(data))
        expected = bearing_values(base)[::-1] if swap else bearing_values(base)
        for got, want in zip(bearing_values(a), expected):
            assert got == close(want, 1e-7)
        got, want = other_values(a), other_values(base)
        assert got.keys() == want.keys()
        for key in want:
            assert got[key] == close(want[key], 1e-7), (transform.__name__, key)
        assert a.overall == base.overall
        assert shoulder_values(a, -1 if swap else 1) == shoulder_values(base)
        assert mounting_values(a, -1 if swap else 1) == mounting_values(base)
        assert [b.selected.name for b in a.sres.bearings][:: -1 if swap else 1] \
            == [b.selected.name for b in base.sres.bearings]


# ------------------------------------------------------------------ toplama

@pytest.mark.parametrize("name", ["ara_mil", "kasnak_disli", "zor"])
def test_superposition(name):
    """Elemanlar ve ek kuvvetler tek tek çözülüp toplanınca aynı sonuç (tam tork)."""
    data = design(name)
    data.pop("keys")                          # federler elemana bağlı; bu denetimde gerekmez
    extras = data.pop("extra_loads", [])
    parts = []
    for i in (0, 1):                          # yalnız i. eleman kuvvetli: öbürünün yerine kaplin
        part = copy.deepcopy(data)
        part["elements"][1 - i] = {"type": "coupling", "x_mm": data["elements"][1 - i]["x_mm"]}
        parts.append(part)
    for load in extras:
        part = copy.deepcopy(data)
        part["elements"] = [{"type": "coupling", "x_mm": e["x_mm"]} for e in data["elements"]]
        parts.append(part | {"extra_loads": [load]})
    whole = analyze(data | ({"extra_loads": extras} if extras else {}))
    pieces = [analyze(p) for p in parts]

    def summed(value):
        columns = zip(*(value(p) for p in pieces))
        return [sum(c) for c in columns]

    def check(value, scale):
        assert summed(value) == pytest.approx(list(value(whole)), rel=1e-7, abs=1e-9 * scale)

    check(lambda a: (a.res.reaction_a.ry, a.res.reaction_a.rz, a.res.reaction_b.ry, a.res.reaction_b.rz,
                     a.res.cases[0].axial_reaction), 1e3)
    xs = [s["x_mm"] for s in data["fatigue"]["sections"]] + [100, 175]
    for x in xs:
        for side in (-1, 1):
            check(lambda a: inner(a, x, side)[:3], 1e3)

    def vector(a, quantity, x):               # tek düzlemli çözümde işaretli değer × yön
        c = a.stiff.cases[0]
        values = c.deflection_at(x) if quantity == 0 else c.components(1, x)
        return values if c.direction is None else tuple(values[0] * u for u in c.direction)
    for x in xs:
        check(lambda a: vector(a, 0, x / 1e3), 1e-5)
    for x in (*(e["x_mm"] for e in data["elements"]), data["bearings"]["a_mm"], data["bearings"]["b_mm"]):
        check(lambda a: vector(a, 1, x / 1e3), 1e-3)


# ------------------------------------------------------------------ iki dosya biçimi, yatakların yer değişimi

def numbers(a):
    """Bütün aşamaların sayıları."""
    res = a.res
    values = [res.torque, res.reaction_a.ry, res.reaction_a.rz, res.reaction_b.ry, res.reaction_b.rz, res.max_moment,
              res.max_moment_x, res.critical.x, res.min_diameter, *res.distributions.moment_resultant]
    if a.fres is not None:
        for s in a.fres.sections:
            values += [s.required_diameter or 0, *finite([s.governing.safety])]
    if a.sres is not None:
        values += [v for b in a.sres.bearings for v in (b.c_required, b.life_hours, b.s0)]
        values += [v for k in a.sres.keys for v in (k.length, k.p_shaft, k.p_hub, k.tau)]
        values += [v for p in a.sres.press_fits for v in press_values(p)]
        values += [v for s in a.sres.splines for v in spline_values(s)]
    if a.stiff is not None:
        r = a.stiff
        values += [r.y_gear, r.y_coupling, r.y_max.value, r.y_max.x, r.slope_a, r.slope_b, r.slope_max.value,
                   *(c.speed for c in r.critical), r.hand_speed, r.twist_mean]
    return values


@pytest.mark.parametrize("name", [*OLD_EXAMPLES, "rijitlik-sıkı", "rijitlik-kamalı"])
def test_old_and_new_format_give_the_same_numbers(name):
    data = design(name)
    old, new = analyze(data), analyze(to_elements(data))
    assert numbers(old) == numbers(new) and old.overall == new.overall
    assert old.inp.elements == new.inp.elements and old.inp.basic and new.inp.basic


@pytest.mark.parametrize("name", ["ara_mil", "helis", "siki_gecme", "kamali_mil"])
def test_swapped_bearings_keep_the_locating_position(name):
    data = design(name)
    right = data["bearings"]["b_mm"]
    data["bearings"] = {"a_mm": right, "b_mm": 0, "locating": "A"}
    swapped = analyze(data)
    data["bearings"] = {"a_mm": 0, "b_mm": right, "locating": "B"}
    direct = analyze(data)
    assert numbers(swapped) == numbers(direct) and swapped.inp.bearings_swapped
    assert swapped.inp.locating == direct.inp.locating == "B" and swapped.inp.locating_x == right / 1e3
    assert numbers(swapped) != numbers(run(name))


def test_swapping_alone_keeps_the_basic_layout():
    data = yaml.safe_load((EXAMPLES / "tasarim_rijitlik.yaml").read_text(encoding="utf-8"))
    data["bearings"] = {"a_mm": 200, "b_mm": 0}
    assert parse_input(data).basic
    data["bearings"]["locating"] = "B"        # sabit yatak elle seçildi
    assert not parse_input(data).basic


def test_without_fatigue_only_the_full_torque_is_analyzed():
    data = design("ara_mil")
    for block in ("fatigue", "bearings_design", "keys", "stiffness"):
        data.pop(block)
    inp = parse_input(data)
    assert [c.ratio for c in analyze_shaft(inp).cases] == [1] and analyze(data).overall is None

"""Kayış hesabının programdan bağımsız denetimleri: kuvvet dengesi, ortak teğet, katalog formülü, mil programı, seçim."""
import cmath
import math
import random

import pytest

from belt_sizing import belt_geometry, center_distance
from belt_sizing import design as design_module
from belt_sizing.design import large_teeth
from belt_sizing.geometry import nearest, round_down, round_up
from belt_sizing.tables import DIAMETERS, PITCHES, PROFILES
from shaft_sizing.calculations import angular_velocity, element_forces, torque_from_power
from shaft_sizing.input_loader import DesignError
from shaft_sizing.models import PulleyInput
from tests.kayis_ornekleri import CASES, EXAMPLE_NAMES, belt, case, changed, design, example

SOLVED = [n for n in (*EXAMPLE_NAMES, *CASES) if n != "V7"]


# ------------------------------------------------------------------ kuvvet dengesi

def along_the_belt(slack, friction, wrap, steps=4000):
    """dF/dθ = μ·F, gevşek koldan gergin kola; (F1, kasnağa gelen bileşke kuvvet)."""
    step, force, total = wrap / steps, slack, 0j
    for i in range(steps):
        middle = force * (1 + friction * step / 2)           # orta nokta yöntemi
        angle = (i + 0.5) * step
        # kayışın kasnağa bastırdığı normal kuvvet içeri, sürtünme gergin kola karşı yönde (kayışın kasnağı sürüklediği yön)
        total += middle * step * (-cmath.exp(1j * angle) + friction * 1j * cmath.exp(1j * angle))
        force += friction * middle * step
    return force, total


@pytest.mark.parametrize("name", [n for n in SOLVED if not n.startswith(("T", "disli"))])
def test_forces_from_the_contact(name):
    pair = design(case(name))
    r = pair.result
    wrap = r.wrap[0]
    friction = pair.inp.friction if hasattr(r, "friction") else math.log(5) / math.pi
    tight, force = along_the_belt(r.slack, friction, wrap)
    assert tight == pytest.approx(r.tight, rel=1e-5) and abs(force) == pytest.approx(r.shaft_force, rel=1e-5)
    # sarılmanın ortası öteki kasnağın karşısındadır; öteki kasnağa doğru olan yön onun tersi. θ saat yönünün tersine
    # ölçüldüğünden gergin kol burada alttadır: raporda gergin kola doğru verilen δ eksi işaretli çıkar
    toward = -cmath.exp(1j * wrap / 2)
    assert cmath.phase(force / toward) == pytest.approx(-r.shaft_angle, abs=1e-5)


@pytest.mark.parametrize("name", SOLVED)
def test_force_directions_from_the_strands(name):
    """Kolların yönleri ortak teğetten; bileşke Fr, sapması δ, dururken Fr0."""
    pair = design(case(name))
    r = pair.result
    crossed = getattr(pair.inp, "crossed", False)
    upper, lower = tangents(*r.diameter, r.center_distance, crossed)
    running = r.tight * direction(upper) + r.slack * direction(lower)
    assert abs(running) == pytest.approx(r.shaft_force, rel=1e-9)
    assert cmath.phase(running) == pytest.approx(r.shaft_angle, abs=1e-9)          # gergin kol üstte
    still = r.pretension * (direction(upper) + direction(lower))
    assert (abs(still), still.imag) == (pytest.approx(r.shaft_force_static, rel=1e-9), pytest.approx(0, abs=1e-6))
    assert abs(upper[1] - upper[0]) == pytest.approx(r.span, rel=1e-9)


# ------------------------------------------------------------------ iki dairenin ortak teğeti

def tangents(d1, d2, a, crossed):
    """Üst ve alt kolun (küçük, büyük kasnaktaki) değme noktaları; merkezler 0 ve a."""
    r1, r2 = d1 / 2, d2 / 2
    cosine = ((r1 + r2) if crossed else (r1 - r2)) / a       # birim normal n: n·a = r1 ∓ r2
    normal = complex(cosine, math.sqrt(1 - cosine ** 2))
    result = []
    for n in (normal, normal.conjugate()):
        first, second = r1 * n, a + (-r2 if crossed else r2) * n
        line = second - first
        assert abs((line * n.conjugate()).real) < 1e-9 * a   # kol iki yarıçapa da dik
        result.append((first, second))
    return tuple(result)


def direction(strand):
    return (strand[1] - strand[0]) / abs(strand[1] - strand[0])


def test_geometry_from_the_common_tangent():
    rng = random.Random(4)
    for _ in range(300):
        d1 = rng.uniform(20, 500)
        d2, crossed = d1 * rng.uniform(1, 8), rng.random() < 0.4
        a = (d1 + d2) / 2 * rng.uniform(1.001, 5)
        (u1, u2), (l1, l2) = tangents(d1, d2, a, crossed)
        # küçük kasnakta kayış sol yandan, büyükte sağ yandan geçer
        wrap1 = 2 * (math.pi - cmath.phase(u1))
        wrap2 = 2 * (cmath.phase(u2 - a) if not crossed else math.pi - abs(cmath.phase(-(u2 - a))))
        found = belt_geometry(d1, d2, a, crossed)
        assert found[:2] == (pytest.approx(wrap1, rel=1e-9), pytest.approx(wrap2, rel=1e-9))
        length = abs(u2 - u1) + abs(l2 - l1) + d1 / 2 * wrap1 + d2 / 2 * wrap2
        assert found[2] == pytest.approx(length, rel=1e-9)


def test_center_distance_solves_the_length():
    rng = random.Random(8)
    for _ in range(300):
        d1 = rng.uniform(20, 500)
        d2 = d1 * rng.choice([1, rng.uniform(1, 10)])
        a = (d1 + d2) / 2 * rng.uniform(1.0001, 6)
        assert center_distance(belt_geometry(d1, d2, a)[2], d1, d2) == pytest.approx(a, rel=1e-11)


# ------------------------------------------------------------------ öteki bağıntılar

@pytest.mark.parametrize("name", [n for n in SOLVED if n.lower().startswith("v")])
def test_catalogue_pretension_of_v_belts(name):
    r = design(case(name)).result
    q = PROFILES[r.size].mass
    expected = 500 * (2.5 - r.wrap_factor) * r.design_power / (r.wrap_factor * r.belts * r.speed) + q * r.speed ** 2
    assert r.pretension / r.belts == pytest.approx(expected, rel=1e-12)


@pytest.mark.parametrize("name", SOLVED)
def test_shaft_program_finds_the_same_force(name):
    pair = design(case(name))
    r = pair.result
    power = pair.inp.power_kw or pair.inp.torque * 2 * math.pi * pair.inp.speed_rpm / 60e6
    for rpm, d, k, torque in zip(r.rpm, r.diameter, r.force_factor, r.torque):
        shaft_torque = torque_from_power(power * 1e3, angular_velocity(rpm))              # N·m
        assert shaft_torque * 1e3 == pytest.approx(torque, rel=1e-12)
        pulley = PulleyInput(0.0, d * 1e-3, k, 0.0)
        assert element_forces(pulley, shaft_torque).belt == pytest.approx(r.shaft_force, rel=1e-12)


def test_flat_optimum_speed():
    """Kapasite, Vopt'ta en büyük, Vlim'de sıfırdır (sarılma ve kasnaklar aynı kalırken)."""
    r = design(example("duz")).result

    def capacity(speed):
        return design(changed(example("duz"), speed_rpm=speed / (math.pi * 250) * 60000, width_mm=180)).result.capacity
    best = capacity(r.speed_optimum)
    assert all(capacity(r.speed_optimum * f) < best for f in (0.98, 1.02)) and best > r.capacity
    assert capacity(r.speed_limit) == pytest.approx(0, abs=1e-9) and capacity(r.speed_limit * 1.01) == 0


# ------------------------------------------------------------------ yuvarlama ve en yakın değer

def test_rounding():
    assert [round_up(v) for v in (4.0000000001, 4.1, 4, 5 * 0.2 * 3)] == [4, 5, 4, 3]
    assert [round_down(v) for v in (6.9999999999, 6.9, 7)] == [7, 6, 7]
    assert [large_teeth(1.25, 18), large_teeth(1.2, 11), large_teeth(1, 10)] == [23, 13, 10]      # 22,5 → 23
    assert nearest(DIAMETERS, 190) == 200 and nearest(DIAMETERS, 189.9) == 180 and nearest(DIAMETERS, 1.9 * 100) == 200


# ------------------------------------------------------------------ uyarı sınırları

FLAT = belt("type: flat, power_kw: 1, speed_rpm: 700, small_diameter_mm: 200, large_diameter_mm: 200, "
            "center_distance_mm: 400, material: Kösele HG, thickness_mm: 3, service_factor: 1")
SPA = belt("type: v, power_kw: 2, speed_rpm: 1000, profile: SPA, small_diameter_mm: 100, ratio: 1, service_factor: 1")
L_PITCH = belt("type: timing, power_kw: 0.1, speed_rpm: 1000, pitch: L, teeth: [20, 40], service_factor: 1")


def codes(data, **fields):
    return {n.code for n in design(changed(data, **fields)).result.notices}


@pytest.mark.parametrize("code, data, on, off", [
    ("small_wrap", FLAT, {"large_diameter_mm": 710, "center_distance_mm": 509}, {"large_diameter_mm": 710,
                                                                                 "center_distance_mm": 511}),
    ("center_distance", FLAT, {"center_distance_mm": 279.9}, {"center_distance_mm": 280}),
    ("center_distance", FLAT, {"center_distance_mm": 800.1}, {"center_distance_mm": 800}),
    ("center_distance_shift", SPA, {"center_distance_mm": 218}, {"center_distance_mm": 230}),
    ("ratio_deviation", SPA, {"ratio": 1.18}, {"ratio": 1.178}),                  # d2 = 112: i = 1,12
    ("few_teeth", L_PITCH, {"teeth": [11, 40]}, {"teeth": [12, 40]}),
    ("speed_table", L_PITCH, {"speed_rpm": 4800}, {"speed_rpm": 4799}),
    ("wide_belt", L_PITCH, {"pitch": "H", "teeth": [18, 40], "width_mm": 72.8},
     {"pitch": "H", "teeth": [18, 40], "width_mm": 72.7}),
    ("nonstandard_diameter", FLAT, {"small_diameter_mm": 199}, {"small_diameter_mm": 50}),
    ("nonstandard_diameter", FLAT, {"large_diameter_mm": 201}, {}),
    ("nonstandard_diameter", SPA, {"small_diameter_mm": 400, "ratio": ..., "large_diameter_mm": 900},      # SPA: 90…800
     {"small_diameter_mm": 400, "ratio": 2}),
    ("nonstandard_length", SPA, {"belt_length_mm": 1001}, {"belt_length_mm": 1000}),
    ("nonstandard_length", L_PITCH, {"belt_teeth": 81}, {"belt_teeth": 80}),
    ("nonstandard_width", L_PITCH, {"width_mm": 19}, {"width_mm": 19.1}),
])
def test_notice_limits(code, data, on, off):
    assert code in codes(data, **on) and code not in codes(data, **off)


def test_shift_is_measured_against_the_given_distance():
    r = design(changed(SPA, center_distance_mm=230)).result
    assert (r.start_distance, r.length) == (230, 800) and r.center_distance == pytest.approx(242.920367)
    r = design(changed(SPA, center_distance_mm=218)).result
    assert r.center_distance / 218 > 1.1 and next(n for n in r.notices if n.code == "center_distance_shift").kind == "UYARI"


# ------------------------------------------------------------------ seçim kuralları

def attempts(data, **fields):
    return [(c.size, c.small) for c in design(changed(data, **fields)).candidates]


def test_v_search_order_and_skipped_profiles():
    v = belt("type: v, power_kw: 400, speed_rpm: 1450, small_diameter_mm: 100, ratio: 2, service_factor: 1")
    assert attempts(v) == [("SPA", 100), ("SPZ", 100)]                # SPB ve SPC'nin en küçük çapı 100'den büyük
    assert attempts(v, small_diameter_mm=250) == [("SPC", 250), ("SPB", 250), ("SPA", 250), ("SPZ", 250)]
    assert attempts(v, small_diameter_mm=250, power_kw=30, max_belts=1)[0] == ("SPA", 250)


def test_v_profile_is_left_when_the_speed_or_the_ratio_is_too_large():
    fast = belt("type: v, power_kw: 5000, speed_rpm: 6000, profile: SPZ, ratio: 1, service_factor: 1")
    found = design(fast)
    assert [c.small for c in found.candidates] == [63, 71, 80, 90, 100, 112, 125, 140]       # 140 mm: V = 43,98 m/s
    assert "hız" in found.candidates[-1].reason and "hız" not in found.candidates[-2].reason and found.result is None
    assert attempts(fast, speed_rpm=100, ratio=5)[-1] == ("SPZ", 125) and attempts(fast, speed_rpm=100, ratio=20) == []


def test_timing_search_rules():
    t = belt("type: timing, power_kw: 900, speed_rpm: 1900, ratio: 1, service_factor: 1")
    found = design(t)
    assert {c.size for c in found.candidates} == {"XL", "L", "H", "XH"}               # XXH'nin bu devirde zmin'i yok
    assert [c.size for c in found.candidates][0] == "XH" and found.candidates[-1].size == "XL"
    xh = [c for c in found.candidates if c.size == "XH"]
    assert [c.small for c in xh] == [32, 36, 40, 48]                                  # 48 dişte V = 33,8 m/s
    assert "hız" in xh[-1].reason and "hız" not in xh[-2].reason and "hız" not in xh[0].reason


def test_belt_wider_than_the_pulley_is_not_chosen():
    t = belt("type: timing, power_kw: 9.6, speed_rpm: 1450, pitch: H, ratio: 2, service_factor: 1")
    first, second = design(t).candidates[:2]
    assert first.result.status == "UYGUN" and not first.ok and first.reason == "b > d1" and second.small == 20
    given = design(changed(t, ratio=..., teeth=[18, 36]))
    assert given.status == "UYGUN" and {n.code for n in given.result.notices} == {"wide_belt"}


def test_pitch_needs_enough_teeth():
    t = belt("type: timing, power_kw: 0.4, speed_rpm: 1500, teeth: [12, 24], service_factor: 1")
    found = design(t)
    assert [(c.size, c.ok) for c in found.candidates] == [("L", False), ("H", False), ("XH", False), ("XXH", False),
                                                          ("XL", False)]
    assert found.candidates[0].reason == "z1 < zmin = 14" and found.candidates[0].result.status == "UYGUN"
    assert design(changed(t, power_kw=0.05)).result.size == "XL"
    fast = design(changed(t, teeth=[40, 40], speed_rpm=5000, power_kw=0.01))
    assert fast.result is None and all("zmin yok" in c.reason for c in fast.candidates)


def test_problems_are_shown_and_the_search_goes_on():
    v = belt("type: v, power_kw: 5, speed_rpm: 1450, small_diameter_mm: 250, ratio: 3, service_factor: 1")
    found = design(v)
    assert [(c.size, c.problem, c.large, c.result) for c in found.candidates[:1]] == [("SPZ", "no_large_pulley", None, None)]
    assert found.candidates[1].size == "SPA" and found.result.size == "SPA" and found.result.diameter == (250, 710)
    close = design(changed(v, small_diameter_mm=200, ratio=2, center_distance_mm=250))
    assert [c.problem for c in close.candidates] == ["touching"] * 3 and (close.result, close.status) == (None, "YETERSİZ")
    assert all(c.large == 400 for c in close.candidates)


def test_every_problem_has_a_short_text():
    assert set(design_module.PROBLEMS) == {"touching", "no_length", "no_large_pulley", "no_power", "few_mesh"}


# ------------------------------------------------------------------ rastgele tasarımlar

def test_chosen_design_equals_the_same_design_given_by_hand():
    """Seçilen kesit, çap ve diş sayısı elle yazılınca aynı sonuç çıkar."""
    rng = random.Random(3)
    chosen = 0
    for _ in range(150):
        common = f"power_kw: {rng.uniform(0.1, 60):.3f}, speed_rpm: {rng.randint(150, 4000)}, service_factor: 1.2"
        ratio = round(rng.uniform(1, 5), 2)
        v = design(belt(f"type: v, ratio: {ratio}, {common}"))
        t = design(belt(f"type: timing, ratio: {ratio}, {common}"))
        if v.result is not None:
            d1, d2 = v.result.diameter
            again = design(belt(f"type: v, profile: {v.result.size}, small_diameter_mm: {d1}, large_diameter_mm: {d2}, {common}"))
            assert (again.result.pretension, again.result.belts) == (v.result.pretension, v.result.belts)
            chosen += 1
        if t.result is not None:
            again = design(belt(f"type: timing, pitch: {t.result.size}, teeth: {list(t.result.teeth)}, {common}"))
            assert (again.result.shaft_force, again.result.width) == (t.result.shaft_force, t.result.width)
            assert t.result.width <= t.result.diameter[0] and t.result.teeth[0] >= t.result.min_teeth
            assert t.result.belt_teeth in PITCHES[t.result.size].belts
            chosen += 1
    assert chosen >= 150


@pytest.mark.parametrize("text", [
    "type: timing, ratio: 2, speed_rpm: 100, torque_nm: 1.0e+200", "type: timing, ratio: 2, speed_rpm: 1.0e-300, power_kw: 3",
    "type: v, ratio: 20, speed_rpm: 1.0e+297, torque_nm: 1.0e+212", "type: v, ratio: 2, speed_rpm: 1450, power_kw: 1.0e+305",
    "type: v, ratio: 1, speed_rpm: 1.0e-185, power_kw: 1.0e+207",
    "type: flat, ratio: 1, small_diameter_mm: 100, material: Pamuk, thickness_mm: 1.0e+307, speed_rpm: 100, power_kw: 3",
    "type: flat, ratio: 2, small_diameter_mm: 1.0e-200, material: Pamuk, thickness_mm: 1, speed_rpm: 1.0e-150, power_kw: 3"])
def test_absurd_values_are_an_error(text):
    with pytest.raises(DesignError, match="büyük ya da küçük"):
        design(belt(text + ", service_factor: 1"))


def test_there_is_at_least_one_belt():
    assert design(belt("type: v, ratio: 2, speed_rpm: 1450, service_factor: 1, power_kw: 3.0e-10")).result.belts == 1


def test_belt_that_slips_completely():
    """ψ ≥ 1: kayma formülünün anlamı yoktur; sonuç eksi devir değil, YETERSİZ olmalı."""
    found = design(belt("type: flat, power_kw: 900, speed_rpm: 100, small_diameter_mm: 100, ratio: 2, material: Kösele HG, "
                        "thickness_mm: 1, service_factor: 1"))
    r = found.result
    assert r.creep > 1 and r.ratio == 2 and r.rpm == (100, 50) and found.status == "YETERSİZ"
    assert [f.partition(":")[0] for f in r.failures] == ["gerilme", "elastik kayma"]


@pytest.mark.parametrize("power, slips", [(20, False), (40, True)])
def test_creep_reaches_one(power, slips):
    """ψ, 1'i geçer geçmez kayma formülü bırakılır."""
    r = design(belt(f"type: flat, power_kw: {power}, speed_rpm: 100, small_diameter_mm: 100, ratio: 2, width_mm: 100, "
                    "material: Kösele HG, thickness_mm: 1, service_factor: 1")).result
    assert (r.creep > 1) == slips and r.creep < 2
    assert r.ratio == pytest.approx(2 if slips else 2 / (1 - r.creep))


def test_large_pulley_is_never_smaller_than_the_small_one():
    r = design(changed(FLAT, small_diameter_mm=143, large_diameter_mm=..., ratio=1)).result
    assert r.diameter == (143, 160)                      # en yakını 140, ama d2 ≥ d1


def test_automatic_distance_is_rounded_up():
    r = design(changed(FLAT, small_diameter_mm=143.2, center_distance_mm="auto")).result
    assert r.center_distance == 344                      # 143,2 + 200 = 343,2


def test_smallest_diameter_of_the_profile_is_tried():
    v = belt("type: v, power_kw: 400, speed_rpm: 1450, small_diameter_mm: 224, ratio: 2, service_factor: 1")
    assert attempts(v)[0] == ("SPC", 224)

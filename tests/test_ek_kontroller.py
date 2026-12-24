"""Ek kontroller: tablolar, sınır durumları, simetri ve ölçekleme.

Tablo değerleri buraya elle yazılmıştır; koddaki tablolarla karşılaştırılır.
"""
import copy
import math

import numpy as np
import pytest
import yaml

from shaft_sizing.assembly import AxialSpan, DesignError, fits_in_step, mounting_sides, overlaps
from shaft_sizing.bearings import select_bearing
from shaft_sizing.calculations import moment_at
from shaft_sizing.fatigue import section_loads, step_transitions
from shaft_sizing.fatigue_tables import size_factor, surface_factor
from shaft_sizing.input_loader import parse_input
from shaft_sizing.keys import STANDARD_LENGTHS, key_size_for, select_key
from shaft_sizing.models import BearingSpec, KeyInput, ShaftStep
from shaft_sizing.pipeline import Analysis
from shaft_sizing.stiffness import build_beam, peaks, solve_deflection
from tests.test_selection import EXAMPLES

REL = 1e-3
E, G, RHO = 210e9, 81e9, 7850.0


def example(name="tasarim_rijitlik"):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def analyze(data):
    return Analysis(parse_input(data)).run()


def smooth_shaft(diameter, start, end):
    return [{"start_mm": start, "end_mm": end, "diameter_mm": diameter}]


def section(data, name):
    return next(s for s in data["fatigue"]["sections"] if s["name"] == name)


# ------------------------------------------------------------------ 1. feder tablosu

@pytest.mark.parametrize("low, high, b, h, t1, t2, l_min, l_max", [
    (12, 17, 5, 5, 3.0, 2.3, 10, 56),
    (17, 22, 6, 6, 3.5, 2.8, 14, 70),
    (22, 30, 8, 7, 4.0, 3.3, 18, 90),
    (30, 38, 10, 8, 5.0, 3.3, 22, 110),
    (38, 44, 12, 8, 5.0, 3.3, 28, 140),
    (44, 50, 14, 9, 5.5, 3.8, 36, 160),
])
def test_key_table(low, high, b, h, t1, t2, l_min, l_max):
    for d in (low + 0.01, (low + high) / 2, high):       # alt sınır hariç, üst sınır dahil
        size = key_size_for(d / 1e3, "Feder")
        values = [v * 1e3 for v in (size.b, size.h, size.t1, size.t2, size.l_min, size.l_max)]
        assert values == pytest.approx([b, h, t1, t2, l_min, l_max]), d


def test_key_table_limits_and_lengths():
    for d in (12, 50.01):
        with pytest.raises(DesignError, match="feder tablosunun dışında"):
            key_size_for(d / 1e3, "Feder")
    assert [v * 1e3 for v in STANDARD_LENGTHS] == pytest.approx(
        [10, 12, 14, 16, 18, 20, 22, 25, 28, 32, 36, 40, 45, 50, 56, 63, 70, 80, 90, 100, 110, 125, 140, 160])


# ------------------------------------------------------------------ 2. b0 ve b1

def test_size_factor_table():
    values = [size_factor(d / 1e3) for d in (10, 15, 20, 30, 40, 60, 120)]
    assert [v.value for v in values] == pytest.approx([1, 0.98, 0.95, 0.90, 0.85, 0.80, 0.75])
    assert not any(v.out_of_range for v in values)


@pytest.mark.parametrize("surface, expected", [
    ("cok_ince_parlatilmis", (1, 1, 1, 1, 1, 1, 1)),
    ("parlatilmis", (1, 0.99, 0.985, 0.98, 0.975, 0.972, 0.97)),
    ("taslanmis", (0.97, 0.96, 0.95, 0.94, 0.935, 0.932, 0.93)),
    ("ince_talas", (0.93, 0.92, 0.91, 0.90, 0.89, 0.885, 0.88)),
    ("kaba_talas", (0.91, 0.90, 0.88, 0.86, 0.84, 0.82, 0.78)),
    ("tufalli", (0.80, 0.74, 0.67, 0.61, 0.56, 0.51, 0.43)),
])
def test_surface_factor_table(surface, expected):
    values = [surface_factor(surface, rm * 1e6) for rm in (300, 400, 500, 600, 700, 800, 1000)]
    assert [v.value for v in values] == pytest.approx(expected)
    assert not any(v.out_of_range for v in values)


def test_surface_factor_interpolation_and_range():
    assert surface_factor("ince_talas", 310e6).value == pytest.approx(0.929)
    assert [surface_factor("ince_talas", rm * 1e6).out_of_range for rm in (299, 301, 999, 1001)] \
        == [True, False, False, True]


# ------------------------------------------------------------------ 3. ve 4. feder ölçütleri

def key(diameter, torque, form, allow, hub=100, step=(0, 200), x=100):
    p_shaft, p_hub, tau = (v * 1e6 for v in allow)
    spec = KeyInput("Feder", "gear", hub / 1e3, form, p_shaft, p_hub, tau)
    return select_key(spec, x / 1e3, torque, (ShaftStep(step[0] / 1e3, step[1] / 1e3, diameter / 1e3),))


@pytest.mark.parametrize("diameter, torque, form, allow, lengths, chosen, actual", [
    (48, 600, "A", (100, 150, 80), (45.455, 43.860, 22.321), 63, (92.764, 134.264, 36.443)),    # mil belirler
    (36, 200, "B", (150, 60, 80), (14.815, 56.117, 13.889), 63, (35.273, 53.445, 17.637)),      # göbek belirler
    (36, 200, "B", (150, 150, 25), (14.815, 22.447, 44.444), 45, (49.383, 74.822, 24.691)),     # kesme belirler
    (48, 50, "A", (100, 80, 60), (3.788, 6.853, 2.480), 36, (17.218, 24.920, 6.764)),           # Lmin belirler
])
def test_key_criteria(diameter, torque, form, allow, lengths, chosen, actual):
    k = key(diameter, torque, form, allow)
    assert [v * 1e3 for v in (k.l_shaft, k.l_hub, k.l_shear)] == pytest.approx(lengths, rel=REL)
    assert k.length * 1e3 == pytest.approx(chosen) and k.status == "UYGUN"
    assert [v / 1e6 for v in (k.p_shaft, k.p_hub, k.tau)] == pytest.approx(actual, rel=REL)


def test_key_length_limits():
    longest = key(48, 1950, "B", (100, 150, 80), hub=200)
    assert longest.length * 1e3 == pytest.approx(160) and longest.status == "UYGUN"     # L = Lmax
    equal = key(36, 200, "B", (150, 150, 25), hub=45)
    assert equal.length * 1e3 == pytest.approx(45) and equal.status == "YETERSİZ"       # L = göbek genişliği
    assert equal.reasons == ("feder boyu L = 45 mm göbek genişliğinden (45 mm) kısa değil",)


@pytest.mark.parametrize("x, over_left, over_right", [(17, True, False), (23, False, True)])
def test_key_sticks_out_on_one_side(x, over_left, over_right):
    k = key(36, 200, "B", (150, 150, 25), hub=30, step=(0, 40), x=x)      # göbek sığar, 45 mm feder taşar
    start, end = (x - k.length * 1e3 / 2, x + k.length * 1e3 / 2)
    assert (start < 0, end > 40) == (over_left, over_right)
    assert k.status == "YETERSİZ" and "feder oturduğu kademeye sığmıyor" in k.reasons


@pytest.mark.parametrize("x", [15, 85])
def test_hub_sticks_out_on_one_side(x):
    with pytest.raises(DesignError, match="göbek .* sığmıyor"):
        key(36, 200, "B", (150, 150, 25), hub=40, step=(0, 100), x=x)


# ------------------------------------------------------------------ 5.–7. öteleme, ayna, güç

def move(data, transform):
    """Bütün konumlara x → transform(x) uygular; yön dönüyorsa kademe uçları yer değiştirir."""
    data = copy.deepcopy(data)
    for name in ("a_mm", "b_mm"):
        data["bearings"][name] = transform(data["bearings"][name])
    for item in (data["gear"], data["coupling"], *data["fatigue"]["sections"], *data["cad"]["fillets"]):
        item["x_mm"] = transform(item["x_mm"])
    for step in data["fatigue"]["steps"]:
        step["start_mm"], step["end_mm"] = sorted((transform(step["start_mm"]), transform(step["end_mm"])))
    return data


def side_values(a):
    """A ve B yatağına ait sonuçlar."""
    result = {}
    for label, reaction, slope, bearing in (("A", a.res.reaction_a, a.stiff.slope_a, a.sres.bearings[0]),
                                            ("B", a.res.reaction_b, a.stiff.slope_b, a.sres.bearings[1])):
        result[label] = [reaction.resultant, bearing.c_required, bearing.life_hours, bearing.s0], slope
    return result


def common_values(a):
    """Konumdan ve yönden bağımsız sonuçlar."""
    r = a.stiff
    values = {
        "statik": [a.res.torque, a.res.tangential_force, a.res.radial_force, a.res.max_moment, a.res.min_diameter],
        "sehim": [r.y_gear, r.y_coupling, r.y_span.value, r.y_max.value],
        "eğim": [abs(r.slope_max.value)],
        "devir": [*(c.speed for c in r.critical), r.hand_speed],
        "burulma": [r.angle, r.twist_mean, r.twist_worst.rate],
    }
    for s in a.fres.sections:
        g = s.governing
        values[s.section.name] = [g.moment, abs(g.torque), g.stress.safety_yield, s.required_diameter,
                                  0 if math.isinf(g.stress.safety_fatigue) else g.stress.safety_fatigue]
    for k in a.sres.keys:
        values[k.spec.name] = [k.l_shaft, k.l_hub, k.l_shear, k.length, k.p_shaft, k.p_hub, k.tau]
    return values


def assert_same(actual, expected, rel=1e-7):
    assert actual.keys() == expected.keys()
    for name, values in expected.items():
        assert actual[name] == pytest.approx(values, rel=rel), name


@pytest.fixture(scope="module")
def base():
    return analyze(example())


@pytest.mark.parametrize("shift", [137, -412.5])
def test_shifted_shaft_gives_same_results(base, shift):
    a, dx = analyze(move(example(), lambda x: x + shift)), shift / 1e3
    assert_same(common_values(a), common_values(base))
    for label in ("A", "B"):
        (values, slope), (expected, expected_slope) = side_values(a)[label], side_values(base)[label]
        assert values == pytest.approx(expected, rel=1e-7) and slope == pytest.approx(expected_slope, rel=1e-7)
    for position in (lambda r: r.res.max_moment_x, lambda r: r.res.critical.x, lambda r: r.stiff.y_span.x,
                     lambda r: r.stiff.y_max.x, lambda r: r.stiff.slope_max.x):
        assert position(a) == pytest.approx(position(base) + dx, abs=1e-8)
    assert a.overall == base.overall == "UYGUN" and a.res.critical.side == base.res.critical.side
    assert [m.side for m in a.sres.mounting] == [m.side for m in base.sres.mounting]


def test_mirrored_shaft_swaps_sides(base):
    data = move(example(), lambda x: 300 - x)
    data["bearings"] = {"a_mm": data["bearings"]["b_mm"], "b_mm": data["bearings"]["a_mm"]}
    a = analyze(data)
    assert_same(common_values(a), common_values(base))
    mirrored, original = side_values(a), side_values(base)
    for label, other in (("A", "B"), ("B", "A")):
        assert mirrored[label][0] == pytest.approx(original[other][0], rel=1e-7)
        assert mirrored[label][1] == pytest.approx(-original[other][1], rel=1e-7)
    for new, old in ((a.stiff.y_span, base.stiff.y_span), (a.stiff.y_left, base.stiff.y_right),
                     (a.stiff.y_right, base.stiff.y_left), (a.stiff.slope_max, base.stiff.slope_max)):
        assert new.x == pytest.approx(0.3 - old.x, abs=1e-8)
        assert abs(new.value) == pytest.approx(abs(old.value), rel=1e-7)
    assert a.stiff.slope_max.value == pytest.approx(-base.stiff.slope_max.value, rel=1e-7)
    swap = {"sol": "sağ", "sağ": "sol"}
    assert [a.sres.mount_side(n) for n in ("Yatak B", "Dişli", "Yatak A", "Kaplin")] \
        == [swap[base.sres.mount_side(n)] for n in ("Yatak A", "Dişli", "Yatak B", "Kaplin")]


def test_power_scaling(base):
    a = analyze({**example(), "power_kw": 15})
    for name in ("reaction_a", "reaction_b"):
        assert getattr(a.res, name).resultant == pytest.approx(3 * getattr(base.res, name).resultant, rel=1e-9)
    assert a.res.max_moment == pytest.approx(3 * base.res.max_moment, rel=1e-9)
    assert a.res.min_diameter == pytest.approx(3 ** (1 / 3) * base.res.min_diameter, rel=1e-9)
    assert a.stiff.y_gear == pytest.approx(3 * base.stiff.y_gear, rel=1e-9)
    assert a.stiff.y_max.value == pytest.approx(3 * base.stiff.y_max.value, rel=1e-9)
    assert [c.speed for c in a.stiff.critical] == pytest.approx([c.speed for c in base.stiff.critical], rel=1e-9)
    for new, old in zip(a.fres.sections, base.fres.sections, strict=True):
        assert new.governing.stress.safety_yield == pytest.approx(old.governing.stress.safety_yield / 3, rel=1e-9)


# ------------------------------------------------------------------ 8.–11. yorulma

@pytest.mark.parametrize("factor, status", [(1.001, "UYGUN"), (0.999, "YETERSİZ")])
@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_required_diameter_is_the_limit(ratio, factor, status):
    data = example("kademeli")
    data["fatigue"]["torque_ratio"] = ratio
    data["fatigue"]["sections"] = [section(data, "Feder yuvası")]
    required = analyze(data).fres.sections[0].required_diameter * 1e3
    data["fatigue"]["steps"] = smooth_shaft(factor * required, -10, 290)
    assert analyze(data).fres.sections[0].status == status


def test_example_has_no_needless_warnings(base):
    assert base.fres.table_warnings == () and base.fres.coverage_warnings == ()
    assert base.sres.coverage_warnings == ()
    assert [s.on_step_boundary for s in base.fres.sections] == [True, False, True, True, True, False]


def test_equal_diameters_are_not_a_transition():
    data = example("kademeli")
    second = data["fatigue"]["steps"][1]
    data["fatigue"]["steps"][1:2] = [{**second, "end_mm": 60}, {**second, "start_mm": 60}]
    a = analyze(data)
    assert [t[0] * 1e3 for t in step_transitions(a.inp.fatigue.steps)] == pytest.approx([15, 120, 185, 215])
    assert a.fres.coverage_warnings == () and a.fres.overall_status == "UYGUN"


@pytest.mark.parametrize("power, count", [(70, 0), (80, 1)])
def test_smith_warning(power, count):
    warnings = [w for w in analyze({**example("kademeli"), "power_kw": power}).fres.table_warnings if "Smith" in w]
    assert len(warnings) == count and all(w.startswith("Kademe 3:") for w in warnings)


def test_torque_jump_sides(base):
    torque = base.res.torque
    for x, left, right in ((0.100, 0.0, torque), (0.260, torque, 0.0)):
        loads = section_loads(base.inp, base.res, x)
        assert [(side, t) for side, _, t in loads] == [(-1, pytest.approx(left)), (1, pytest.approx(right))]


def test_missing_critical_section_names_the_side():
    data = example()
    data["fatigue"]["sections"].remove(section(data, "Feder yuvası"))
    mirrored = move(data, lambda x: 300 - x)
    for d, text in ((data, "(x = 100,0⁺ mm)"), (mirrored, "(x = 200,0⁻ mm)")):
        found = [w for w in analyze(d).fres.coverage_warnings if "1. aşamada bulunan kritik kesit" in w]
        assert len(found) == 1 and text in found[0]


@pytest.mark.parametrize("ratio, missing", [(1, False), (0, True), (-1, True)])
def test_torque_only_seat_must_be_checked_with_variable_torsion(ratio, missing):
    """Kaplinde moment yoktur; sabit burulmada yorulmaz ama değişken burulmada belirleyici olabilir."""
    data = {**example(), "power_kw": 8.3}
    del data["keys"]                    # feder tanımlı değilse feder yeri uyarısı da çıkmaz
    data["fatigue"]["torque_ratio"] = ratio
    listed = analyze(data)
    assert listed.fres.coverage_warnings == ()
    if ratio == -1:
        assert [s.section.name for s in listed.fres.sections if s.status == "YETERSİZ"] == ["Kaplin feder yuvası"]
    data["fatigue"]["sections"].remove(section(data, "Kaplin feder yuvası"))
    a = analyze(data)
    expected = ["Kaplin yeri (x = 260,0 mm, burulma değişken) kritik kesitler listesinde yok."] if missing else []
    assert list(a.fres.coverage_warnings) == expected
    assert a.fres.overall_status == ("UYGUN (eksik kesit var)" if missing else "UYGUN")
    assert a.overall == a.fres.overall_status


# ------------------------------------------------------------------ 12. moment işareti

def test_moment_sign():
    loads = [(0.0, 500.0), (0.1, -1000.0), (0.2, 500.0)]
    assert [moment_at(x, loads) for x in (0.05, 0.1, 0.15)] == pytest.approx([25, 50, 25])


# ------------------------------------------------------------------ 13. rulman

BASIC = BearingSpec("6005", 0.025, 0.047, 0.012, 11900.0, 6550.0)


def bearing(width, x, force=1000.0, catalog=(BASIC,)):
    return select_bearing("A", x / 1e3, force, (ShaftStep(0.0, width / 1e3, 0.025),), catalog, 1000, 1000)


def test_bearing_width_against_step():
    assert bearing(12, 6).selected is BASIC
    narrow = bearing(11.9, 5.95)
    assert narrow.selected is None and narrow.status == "YETERSİZ"
    assert "en dar rulman B = 12,0 mm" in narrow.reasons[0]
    assert [bearing(20, x).selected is not None for x in (5.9, 6, 14, 14.1)] == [False, True, True, False]


def test_stronger_bearing_wins_at_same_outer_diameter():
    strong = BearingSpec("güçlü", 0.025, 0.047, 0.012, 12500.0, 6550.0)
    for catalog in ((BASIC, strong), (strong, BASIC)):
        assert bearing(20, 10, catalog=catalog).selected is strong


@pytest.mark.parametrize("static_load, status", [(1050.0, "UYGUN"), (990.0, "YETERSİZ")])
def test_static_safety_limit(static_load, status):
    b = bearing(20, 10, catalog=(BearingSpec("dar", 0.025, 0.047, 0.012, 11900.0, static_load),))
    assert b.selected is not None and b.status == status


def test_reason_names_largest_fitting_capacity():
    small = BearingSpec("küçük", 0.025, 0.042, 0.009, 7000.0, 4000.0)
    wide = BearingSpec("geniş", 0.025, 0.080, 0.021, 36000.0, 19000.0)      # C'si yeter ama 20 mm'ye sığmaz
    b = bearing(20, 10, force=9000.0, catalog=(small, BASIC, wide))
    assert b.selected is None and "sığan rulmanlarda en büyük C = 11900 N" in b.reasons[0]


# ------------------------------------------------------------------ 14. montaj ve çakışma

def test_touching_spans_do_not_collide():
    a, touching, crossing = (AxialSpan("", *v) for v in ((0.0, 0.010), (0.010, 0.020), (0.0099, 0.020)))
    assert not overlaps(a, touching) and not overlaps(touching, a)
    assert overlaps(a, crossing) and overlaps(crossing, a)


def test_hub_exactly_filling_the_step_fits():
    step = ShaftStep(0.020, 0.060, 0.030)
    assert fits_in_step(step, 0.020, 0.060)
    assert not fits_in_step(step, 0.0199, 0.060) and not fits_in_step(step, 0.020, 0.0601)
    assert key(36, 50, "B", (100, 80, 60), hub=40, step=(20, 60), x=40).status == "UYGUN"


@pytest.mark.parametrize("diameters, expected", [
    ((30, 30, 35), (True, False)),      # sol komşu eşit
    ((35, 30, 30), (False, True)),      # sağ komşu eşit
    ((30, 30, 30), (True, True)),
    ((30.1, 30, 30.1), (False, False)),
])
def test_equal_neighbour_does_not_block_mounting(diameters, expected):
    steps = tuple(ShaftStep(i * 0.05, (i + 1) * 0.05, d / 1e3) for i, d in enumerate(diameters))
    assert mounting_sides(steps, 1) == expected


def test_bearing_spans_in_example(base):
    spans = {s.label: (s.start * 1e3, s.end * 1e3) for s in base.sres.spans}
    assert spans["Yatak A rulmanı (6005)"] == pytest.approx((-6, 6))
    assert spans["Yatak B rulmanı (6005)"] == pytest.approx((194, 206))


# ------------------------------------------------------------------ 15. kütle matrisi

@pytest.mark.parametrize("g_modulus", [G, None], ids=["kayma açık", "kayma kapalı"])
def test_mass_matrix_reproduces_kinetic_energy(g_modulus):
    """qᵀMq: öteleme, dönme ve eğilme biçimlerinde tam değer. Dönme eylemsizliği yalnız kayma açıkken vardır."""
    length, d = 0.2, 0.030
    beam = build_beam((ShaftStep(0, length, d),), (0, length), [], E, RHO, [], g_modulus=g_modulus)
    line = RHO * math.pi * d ** 2 / 4                       # ρA
    rotary = RHO * math.pi * d ** 4 / 64 if g_modulus else 0.0      # ρI
    x = beam.x
    for y, slope, expected in (
        (np.ones_like(x), np.zeros_like(x), line * length),
        (x, np.ones_like(x), line * length ** 3 / 3 + rotary * length),
        (x ** 2, 2 * x, line * length ** 5 / 5 + rotary * 4 * length ** 3 / 3),
    ):
        q = np.column_stack((y, slope)).ravel()
        assert q @ beam.mass @ q == pytest.approx(expected, rel=1e-9)


# ------------------------------------------------------------------ 16. uzun elemanlar

def solve(loads, supports=(0.0, 0.2), end=0.2, points=(), g_modulus=None, max_length=None):
    beam = build_beam((ShaftStep(0, end, 0.030),), supports, [*points, *(x for x, _ in loads)], E, 0.0, [],
                      max_length, g_modulus)
    return beam, *solve_deflection(beam, loads)


@pytest.mark.parametrize("g_modulus", [G, None], ids=["kayma açık", "kayma kapalı"])
@pytest.mark.parametrize("loads", [
    [(0.06, 1000.0)], [(0.14, 1000.0)], [(0.06, 1000.0), (0.14, -700.0)],
], ids=["60", "140", "60 ve 140"])
def test_peaks_inside_long_elements(loads, g_modulus):
    coarse = solve(loads, points=(0.06, 0.14), g_modulus=g_modulus, max_length=1.0)
    fine = solve(loads, points=(0.06, 0.14), g_modulus=g_modulus)
    assert coarse[0].x == pytest.approx([0, 0.06, 0.14, 0.2]) and len(fine[0].x) >= 121
    for a, b in zip(peaks(*coarse, 0, 0.2), peaks(*fine, 0, 0.2), strict=True):
        assert a.value == pytest.approx(b.value, rel=1e-6)
        assert a.x == pytest.approx(b.x, rel=1e-6, abs=1e-9)


@pytest.mark.parametrize("force", [1000.0, -1000.0])
def test_peak_between_bearings_with_overhung_load(force):
    beam, y, slope = solve([(0.3, force)], end=0.3)
    assert peaks(beam, y, slope, 0, 0.2)[0].x == pytest.approx(0.2 / math.sqrt(3), rel=1e-6)
    beam, y, slope = solve([(0.0, force)], supports=(0.1, 0.3), end=0.3)
    assert peaks(beam, y, slope, 0.1, 0.3)[0].x == pytest.approx(0.3 - 0.2 / math.sqrt(3), rel=1e-6)


# ------------------------------------------------------------------ 17. ve 18. eğim gerekçeleri

def overhung(gear_x, coupling_x, bearings, start, end):
    data = example("kademeli")
    data["bearings"] = {"a_mm": bearings[0], "b_mm": bearings[1]}
    data["gear"]["x_mm"], data["coupling"]["x_mm"] = gear_x, coupling_x
    data["fatigue"]["steps"] = smooth_shaft(30, start, end)
    data["fatigue"]["sections"] = [{"name": "Kesit", "x_mm": bearings[0], "notch": "yok", "beta_k": 1}]
    data["stiffness"] = {"gear_mass_kg": 2, "coupling_mass_kg": 0}
    return analyze(data).stiff


def test_overhung_gear_slope_is_reported_at_the_gear():
    r = overhung(300, 100, (0, 200), 0, 300)
    assert r.slope_max.x == pytest.approx(0.3)
    text = "\n".join(r.reasons)
    assert "x = 300,0 mm'de eğim" in text and "A yatağında eğim" not in text


def test_slope_is_constant_beyond_an_overhung_gear():
    """Dişliden sonraki yüksüz uçta eğim değişmez; en büyük eğimin yeri dişlidir."""
    assert overhung(260, 100, (0, 200), 0, 300).slope_max.x == pytest.approx(0.26)
    assert overhung(40, 200, (100, 300), 0, 300).slope_max.x == pytest.approx(0.04)


def test_50_kw_example_has_two_slope_reasons():
    reasons = [r for r in analyze({**example(), "power_kw": 50}).stiff.reasons if "eğim" in r]
    assert len(reasons) == 2 and "A yatağında eğim" in reasons[0] and "B yatağında eğim" in reasons[1]

"""Kayış hesabının beklenen değerleri (bağıl 1e-5): güç bağıntıları, örnekler, hesap dalları, hesaplanamayan tasarımlar."""
import math
import re

import pytest

from belt_sizing import center_distance, length_factor, timing_power, v_belt_power, wrap_factor
from belt_sizing.design import NotComputable
from belt_sizing.power import belt_speed
from shaft_sizing.input_loader import DesignError
from tests.kayis_ornekleri import CASES, ERRORS, EXAMPLE_VALUES, belt, case, design

FAILURES = {"gerilme": "gerilme", "hız": "hız", "frekans": "eğilme frekansı", "adet": "kayış sayısı", "güç": "güç"}


def close(value, expected):
    return value == pytest.approx(expected, rel=1e-5, abs=1e-9)


# ------------------------------------------------------------------ yazılan adlar → sonuç

def values(r):
    """Beklenen satırlardaki adlar → sonuçtaki değerler."""
    d, t, w, k = r.diameter, [x / 1e3 for x in r.torque], [math.degrees(b) for b in r.wrap], r.force_factor
    teeth = getattr(r, "teeth", None)
    return {
        "C": r.service_factor, "Ph": r.design_power, "T": t, "d1 / d2": d, "d": d, "d2": d[1], "a": r.center_distance,
        "β1 / β2": w, "β1": w[0], "L": r.length, "V": r.speed, "n1/n2": r.ratio, "n2": r.rpm[1], "Ft": r.ft, "F1": r.tight,
        "F1 / F2": (r.tight, r.slack), "Fs": r.centrifugal, "F0": r.pretension, "Fr": r.shaft_force,
        "Fr / Fr0": (r.shaft_force, r.shaft_force_static), "δ": math.degrees(r.shaft_angle), "k": k, "Lt": r.span,
        "fkol": r.span_frequency, "fb": r.bend_frequency, "kapasite": r.capacity, "kesit": r.size, "hatve": r.size,
        **{name: getattr(r, field) for name, field in (
            ("σe", "sigma_bend"), ("σs", "sigma_centrifugal"), ("σ1", "sigma_tight"), ("σtop", "sigma_total"),
            ("gerekli b", "required_width"), ("b", "width"), ("ψ", "creep"), ("C1", "wrap_factor"), ("C3", "length_factor"),
            ("P1", "belt_power"), ("gerekli z", "belts_required"), ("z", "belts"), ("B", "face_width"), ("zb", "belt_teeth"),
            ("ze", "teeth_in_mesh"), ("kz", "mesh_factor"), ("zmin", "min_teeth")) if hasattr(r, field)},
        **({"z": teeth, "z1 / z2": teeth, "kz / kw": (r.mesh_factor, r.width_factor)} if teeth else {}),
        **({"Vopt / Vlim": (r.speed_optimum, r.speed_limit)} if hasattr(r, "speed_limit") else {}),
    }


def check(found, name, text):
    actual = found[name]
    if text == "yok":
        assert actual is None, name
        return
    if re.search("[A-Z]", text):
        assert actual == text, name
        return
    expected = [float(v) for v in text.split("/")]
    numbers = list(actual) if isinstance(actual, (tuple, list)) else [actual]
    if len(expected) < len(numbers):         # iki kasnakta aynı
        expected *= len(numbers)
    assert len(expected) == len(numbers), name
    for value, wanted in zip(numbers, expected):
        assert close(value, wanted), (name, value, wanted)


@pytest.mark.parametrize("name", EXAMPLE_VALUES)
def test_examples(name):
    result = design(case(name))
    found, items = values(result.result), EXAMPLE_VALUES[name].split(" | ")
    for item in items:
        label = next(n for n in sorted(found, key=len, reverse=True) if item.startswith(f"{n} "))
        check(found, label, item[len(label):].replace(" ", ""))
    assert len(items) >= 26
    assert (result.status, result.result.status, result.result.failures, result.result.notices) == ("UYGUN", "UYGUN", (), ())


@pytest.mark.parametrize("name", CASES)
def test_branches(name):
    result = design(case(name))
    parts = re.split(r", (?![^(]*\))", CASES[name][1])
    at = next(i for i, p in enumerate(parts) if p.startswith(("UYGUN", "YETERSİZ")))
    status, codes = parts[at], parts[at + 1:]
    count = 1
    for part in parts[:at]:
        if part.endswith(" deneme"):
            count = int(part.split()[0])
        elif part == "seçim yok":
            assert result.result is None
        else:
            label, _, text = part.rpartition(" ")
            check(values(result.result), label, text)
    assert len(result.candidates) == count
    assert result.status == status.split()[0]
    if result.result is not None:
        r = result.result
        expected = [FAILURES[f] for f in re.findall(r"[\wğışüöçİ]+", status)[1:]]
        assert [f.partition(":")[0] for f in r.failures] == expected
        assert sorted(n.code for n in r.notices) == sorted(codes) and r.status == result.status
        assert result.candidates[-1].result is r and result.candidates[-1].ok == (r.status == "UYGUN")


# ------------------------------------------------------------------ seçimin denemeleri

def test_attempts_of_the_v_example():
    found = design(case("v")).candidates
    assert [(c.size, c.small, c.large) for c in found] == [
        ("SPZ", d1, d2) for d1, d2 in ((63, 160), (71, 180), (80, 200), (90, 224), (100, 250), (112, 280))]
    assert all(close(c.result.belts_required, z) for c, z in zip(
        found, (16.1038, 11.8918, 9.13867, 7.16282, 5.96813, 4.92298), strict=True))
    assert [c.ok for c in found] == [False] * 5 + [True] and all(c.problem is None for c in found)


def test_attempts_of_the_timing_example():
    (only,) = design(case("disli_kayis")).candidates
    assert (only.size, only.small, only.large, only.ok) == ("H", 18, 36, True)


def test_attempts_of_v8_and_v7():
    first, second = design(case("V8")).candidates
    assert [(c.size, c.small, c.large) for c in (first, second)] == [("SPA", 160, 315), ("SPB", 160, 315)]
    assert close(first.result.belts_required, 3.24778) and first.problem is None and not first.ok
    sizes = [c.size for c in design(case("V7")).candidates]
    assert sizes == ["SPC"] * 8 + ["SPB"] * 7 + ["SPA"] * 8 + ["SPZ"] * 8


# ------------------------------------------------------------------ hesaplanamayan tasarımlar

@pytest.mark.parametrize("code, fields, limit", ERRORS)
def test_not_computable(code, fields, limit):
    with pytest.raises(DesignError) as error:
        design(belt(f"{fields}, service_factor: 1"))
    assert isinstance(error.value, NotComputable) and error.value.code == code
    assert limit in str(error.value) and "YAML" not in str(error.value)


# ------------------------------------------------------------------ güç bağıntıları

CATALOGUE = """
SPZ 63 700: 0.497526 (0.50) | SPZ 100 1450: 2.48815 (2.49) | SPZ 180 2850: 9.50214 (9.50) | SPZ 125 6000: 8.25867 (8.26)
SPA 90 1450: 2.03819 (2.04) | SPA 250 700: 6.85373 (6.85) | SPA 160 2850: 11.2535 (11.25) | SPA 224 4000: 16.5406 (16.54)
SPB 140 700: 3.45631 (3.46) | SPB 400 950: 22.4956 (22.50) | SPB 200 1450: 12.5301 (12.53) | SPB 315 2850: 27.6786 (27.68)
SPC 630 300: 23.4982 (23.50) | SPC 315 700: 19.5812 (19.58) | SPC 224 950: 13.2719 (13.27) | SPC 500 1450: 55.5099 (55.51)
"""


def test_belt_power_and_catalogue():
    rows = [r.strip() for line in CATALOGUE.strip().splitlines() for r in line.split("|")]
    assert len(rows) == 16
    for row in rows:
        profile, d1, speed, value, printed = re.fullmatch(r"(\w+) (\d+) (\d+): ([\d.]+) \(([\d.]+)\)", row).groups()
        power = v_belt_power(profile, float(d1), float(speed), 1)
        assert close(power, float(value)), row
        assert abs(power - float(printed)) <= 0.006, row


@pytest.mark.parametrize("profile, speed, diameters, added", [
    ("SPZ", 6000, (63, 100, 125), (0.0858734, 0.555013, 0.788227, 0.96811)),
    ("SPC", 950, (224, 400, 630), (0.188849, 1.22056, 1.73344, 2.12902))])
def test_power_added_by_the_ratio(profile, speed, diameters, added):
    for ratio, value in zip((1.05, 1.26, 1.57, 1.58), added):
        for d1 in diameters:                 # çaptan bağımsız
            assert close(v_belt_power(profile, d1, speed, ratio) - v_belt_power(profile, d1, speed, 1), value)


@pytest.mark.parametrize("angle, value", [(180, 1), (150, 0.923085), (120, 0.822506), (90, 0.690983)])
def test_wrap_factor(angle, value):
    assert close(wrap_factor(math.radians(angle)), value)


@pytest.mark.parametrize("pitch, step, width, speed, value", [
    ("L", 9.525, 25.4, 1000, 0.77312), ("L", 9.525, 25.4, 1400, 1.07828), ("H", 12.7, 76.2, 1000, 8.85961),
    ("H", 12.7, 76.2, 1400, 12.3578)])
def test_timing_power(pitch, step, width, speed, value):
    v = belt_speed(20 * step / math.pi, speed)
    assert close(timing_power(pitch, width, v, 6), value) and close(timing_power(pitch, width, v, 20), value)
    assert timing_power(pitch, width, v, 5) < 0.81 * value


def test_length_factor_and_center_distance():
    assert [length_factor("SPZ", v) for v in (630, 1600, 3550)] == [0.82, 1, 1.13]
    assert close(length_factor("SPB", 1325), 0.83)
    with pytest.raises(ValueError):
        length_factor("SPC", 2000)
    with pytest.raises(ValueError):
        center_distance(math.pi * 300, 100, 300)

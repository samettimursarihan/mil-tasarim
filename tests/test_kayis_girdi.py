"""Kayış tasarım dosyasının okunması: varsayılanlar, aralıklar, birlikte verilemeyen alanlar, tablolar."""
import math

import pytest

from belt_sizing.input_loader import load_belt_input, parse_belt_input
from belt_sizing.models import FlatInput, TimingInput, VInput
from belt_sizing.tables import (
    DIAMETERS,
    DRIVERS,
    FLAT_DIAMETERS,
    FLAT_WIDTHS,
    MACHINES,
    PITCHES,
    PROFILES,
    PULLEY_TEETH,
    TIMING_BOUNDARIES,
    V_BOUNDARIES,
    boundary_power,
    flat_materials,
    min_teeth,
    ratio_factor,
    service_factor,
    start_index,
)
from shaft_sizing.input_loader import InputError
from tests.kayis_ornekleri import EXAMPLES, belt, changed, example

V, CHOSEN, FLAT, TIMING = (example(name) for name in ("v", "v_secili", "duz", "disli_kayis"))
FIXED = changed(TIMING, pitch="L", teeth=[20, 40], ratio=...)
MANUAL = {"allowable_stress_mpa": 6, "bending_modulus_mpa": 40, "density_kg_m3": 1150}


def parse(data, **fields):
    return parse_belt_input(changed(data, **fields))


# ------------------------------------------------------------------ geçerli girdiler

def test_defaults():
    inp = parse(V)
    assert isinstance(inp, VInput) and inp.type == "v"
    assert (inp.power_kw, inp.torque, inp.speed_rpm, inp.ratio) == (11, None, 1450, 2.5)
    assert (inp.profile, inp.small_diameter, inp.large_diameter, inp.belts, inp.max_belts) == (None, None, None, None, 5)
    assert (inp.center_distance, inp.belt_length) == (None, None)
    assert (inp.service, inp.service_factor) == (("normal kalkış", "ağır", 12), 1.3)
    flat = parse(FLAT)
    assert isinstance(flat, FlatInput) and flat.material == flat_materials()["Kösele HG"]
    assert (flat.friction, flat.width, flat.crossed, flat.thickness, flat.center_distance) == (0.3, None, False, 7, 1300)
    timing = parse(TIMING)
    assert isinstance(timing, TimingInput)
    assert (timing.pitch, timing.teeth, timing.width, timing.belt_teeth, timing.ratio) == (None, None, None, None, 2)
    assert timing.service_factor == pytest.approx(1.68)


def test_auto_can_be_written():
    explicit = parse(V, profile="auto", small_diameter_mm="AUTO", belts=" auto ", center_distance_mm="auto")
    assert explicit.given > parse(V).given
    for name in ("profile", "small_diameter", "belts", "center_distance"):
        assert getattr(explicit, name) is None
    assert parse(TIMING, pitch="auto", teeth="auto", width_mm="auto").pitch is None
    assert parse(FLAT, width_mm="auto", center_distance_mm="auto").width is None
    assert parse(FIXED, belt_teeth=60, center_distance_mm="auto").belt_teeth == 60


def test_units_material_and_report():
    inp = parse(FLAT, power_kw=..., torque_nm=90, friction=0.4, material=MANUAL | {"modulus_mpa": 600, "max_speed_ms": 30},
                crossed=True, width_mm=33.5)
    assert (inp.torque, inp.power_kw, inp.friction, inp.crossed, inp.width) == (90e3, None, 0.4, True, 33.5)
    m = inp.material
    assert (m.allowable_stress, m.bending_modulus, m.density, m.modulus, m.max_speed, m.max_frequency) == (
        6, 40, 1150, 600, 30, None)
    assert parse(FLAT, friction=0.5).friction == 0.5
    data = changed(V) | {"report": {"project": " Kompresör ", "author": None}}
    assert (parse_belt_input(data).project, parse_belt_input(data).author) == ("Kompresör", "")


@pytest.mark.parametrize("fields, attribute, expected", [
    ({"type": "V"}, "type", "v"), ({"profile": "spb"}, "profile", "SPB"),
    ({"service": {"driver": "NORMAL KALKIS", "machine": "Cok Agir", "hours_per_day": 24}}, "service",
     ("normal kalkış", "çok ağır", 24))])
def test_names_ignore_case_and_accents(fields, attribute, expected):
    assert getattr(parse(V, **fields), attribute) == expected
    assert parse(FLAT, type="FLAT", material="KOSELE hg").material.name == "Kösele HG"
    assert parse(TIMING, pitch="xxh").pitch == "XXH"


@pytest.mark.parametrize("data, fields", [
    (V, {"service": ..., "service_factor": 1}), (V, {"service": ..., "service_factor": 3}), (V, {"ratio": 1}),
    (V, {"ratio": 20}), (V, {"max_belts": 1}), (V, {"max_belts": 20, "belts": "auto"}), (V, {"belts": 1}), (V, {"belts": 20}),
    (V, {"small_diameter_mm": 63}), (V, {"small_diameter_mm": 90, "profile": "SPA"}),
    (CHOSEN, {"large_diameter_mm": 200}), (CHOSEN, {"belt_length_mm": 1250, "center_distance_mm": ...}),
    (CHOSEN, {"belt_length_mm": 8000, "center_distance_mm": ...}), (FLAT, {"friction": 0.05}), (FLAT, {"friction": 1}),
    (FIXED, {"teeth": [10, 300]}), (FIXED, {"teeth": [10, 10]}), (FIXED, {"width_mm": 25.4}), (FIXED, {"belt_teeth": 10}),
    (FIXED, {"belt_teeth": 1000}), (TIMING, {"pitch": "XL", "width_mm": 9.5}),
    (V, {"service": {"driver": "ağır kalkış", "machine": "hafif", "hours_per_day": 0.5}})])
def test_range_ends_are_valid(data, fields):
    parse(data, **fields)


# ------------------------------------------------------------------ hatalar

@pytest.mark.parametrize("data, fields, path, message", [
    (V, {"type": ...}, "type", "flat (düz kayış), v (dar V kayışı), timing (dişli kayış)"),
    (V, {"type": "trapez"}, "type", "Geçerli türler: flat"), (V, {"type": 5}, "type", "Geçerli türler"),
    (V, {"power_kw": 0}, "power_kw", "sıfırdan büyük"), (V, {"power_kw": ...}, "power_kw", "Birini girin"),
    (V, {"torque_nm": 5}, "torque_nm", "yalnız biri"), (V, {"power_kw": ..., "torque_nm": 0}, "torque_nm", "sıfırdan büyük"),
    (V, {"speed_rpm": ...}, "speed_rpm", "eksik"), (V, {"speed_rpm": -5}, "speed_rpm", "sıfırdan büyük"),
    (V, {"service": ...}, "service_factor", "Birini girin"), (V, {"service_factor": 1.2}, "service", "yalnız biri"),
    (V, {"service": ..., "service_factor": 0.99}, "service_factor", "1…3"),
    (V, {"service": ..., "service_factor": 3.01}, "service_factor", "1…3"),
    (V, {"service": {"driver": "normal kalkış", "machine": "ağır"}}, "service.hours_per_day", "eksik"),
    (V, {"service": {"driver": "yavaş", "machine": "ağır", "hours_per_day": 8}}, "service.driver",
     "normal kalkış, ağır kalkış"),
    (V, {"service": {"driver": "ağır kalkış", "machine": "sert", "hours_per_day": 8}}, "service.machine",
     "hafif, normal, ağır, çok ağır"),
    (V, {"service": {"driver": "ağır kalkış", "machine": "ağır", "hours_per_day": 0}}, "service.hours_per_day", "en çok 24"),
    (V, {"service": {"driver": "ağır kalkış", "machine": "ağır", "hours_per_day": 24.5}}, "service.hours_per_day", "en çok 24"),
    (V, {"service": 5}, "service", "anahtar-değer"),
    (V, {"center_distance_mm": 0}, "center_distance_mm", "sıfırdan büyük"),
    (V, {"center_distance_mm": "yok"}, "center_distance_mm", "ya da auto"),
    (V, {"capsraz": True}, "capsraz", "Bilinmeyen alan"),
    (V, {"material": "Pamuk"}, "material", "düz kayış (flat) içindir"),
    (V, {"width_mm": 5}, "width_mm", "düz kayış (flat) ve dişli kayış (timing) içindir"),
    (FLAT, {"belts": 2}, "belts", "dar V kayışı (v) içindir"), (TIMING, {"belts": 2}, "belts", "dar V kayışı (v) içindir"),
    (TIMING, {"small_diameter_mm": 80}, "small_diameter_mm", "düz kayış (flat) ve dar V kayışı (v) içindir"),
    # düz
    (FLAT, {"small_diameter_mm": ...}, "small_diameter_mm", "eksik"),
    (FLAT, {"small_diameter_mm": 0}, "small_diameter_mm", "sıfırdan büyük"),
    (FLAT, {"small_diameter_mm": "auto"}, "small_diameter_mm", "bir sayı"),
    (FLAT, {"ratio": ...}, "ratio", "Birini girin"), (FLAT, {"large_diameter_mm": 500}, "large_diameter_mm", "yalnız biri"),
    (FLAT, {"ratio": 0.9}, "ratio", "1…20"), (FLAT, {"ratio": 20.1}, "ratio", "1…20"),
    (FLAT, {"ratio": ..., "large_diameter_mm": 249}, "large_diameter_mm", "en az 250"),
    (FLAT, {"material": ...}, "material", "eksik"), (FLAT, {"material": "Naylon"}, "material", "Kösele HG, Kösele G"),
    (FLAT, {"material": MANUAL}, "friction", "0,05…1"),
    (FLAT, {"material": {"allowable_stress_mpa": 5}, "friction": 0.3}, "material.bending_modulus_mpa", "eksik"),
    *((FLAT, {"material": MANUAL | {name: 0}, "friction": 0.3}, f"material.{name}", "sıfırdan büyük") for name in (
        *MANUAL, "modulus_mpa", "max_speed_ms", "max_bend_frequency_hz")),
    (FLAT, {"material": MANUAL | {"mu": 0.3}, "friction": 0.3}, "material.mu", "Bilinmeyen alan"),
    (FLAT, {"thickness_mm": ...}, "thickness_mm", "eksik"), (FLAT, {"thickness_mm": 0}, "thickness_mm", "sıfırdan büyük"),
    (FLAT, {"width_mm": 0}, "width_mm", "sıfırdan büyük"), (FLAT, {"crossed": "evet"}, "crossed", "true ya da false"),
    (FLAT, {"friction": 0.04}, "friction", "0,05…1"), (FLAT, {"friction": 1.1}, "friction", "0,05…1"),
    # V
    (V, {"profile": "A"}, "profile", "SPZ, SPA, SPB, SPC, auto"),
    (V, {"small_diameter_mm": 62.9}, "small_diameter_mm", "en az 63"),
    (V, {"small_diameter_mm": 120, "profile": "SPB"}, "small_diameter_mm", "en az 140"),
    (V, {"small_diameter_mm": "büyük"}, "small_diameter_mm", "en az 63"),
    (V, {"ratio": ...}, "ratio", "Birini girin"),
    (V, {"ratio": ..., "large_diameter_mm": 300}, "large_diameter_mm", "'belt_drive.small_diameter_mm' sayı"),
    (CHOSEN, {"large_diameter_mm": 199}, "large_diameter_mm", "en az 200"),
    (V, {"belts": 0}, "belts", "1…20"), (V, {"belts": 21}, "belts", "1…20"), (V, {"belts": 2.5}, "belts", "tam sayı"),
    (V, {"belts": "çok"}, "belts", "1…20"), (V, {"max_belts": 0}, "max_belts", "1…20"),
    (V, {"max_belts": 21}, "max_belts", "1…20"), (V, {"belts": 3, "max_belts": 5}, "max_belts", "auto iken"),
    (CHOSEN, {"belt_length_mm": 2500}, "belt_length_mm", "birlikte verilemez"),
    (CHOSEN, {"belt_length_mm": 1249, "center_distance_mm": ...}, "belt_length_mm", "1250…8000 mm"),
    (CHOSEN, {"belt_length_mm": 8001, "center_distance_mm": ...}, "belt_length_mm", "1250…8000 mm"),
    (CHOSEN, {"belt_length_mm": 2500, "center_distance_mm": ..., "profile": "auto"}, "belt_length_mm", "auto olamaz"),
    (V, {"belt_length_mm": 1000, "profile": "SPZ"}, "belt_length_mm", "auto olamaz"),
    # dişli
    (TIMING, {"pitch": "T5"}, "pitch", "XL, L, H, XH, XXH, auto"), (TIMING, {"ratio": ...}, "ratio", "1…20"),
    (TIMING, {"ratio": 21}, "ratio", "1…20"), (FIXED, {"ratio": 2}, "ratio", "birlikte verilemez"),
    (FIXED, {"teeth": [9, 20]}, "teeth[1]", "10…300"), (FIXED, {"teeth": [10, 301]}, "teeth[2]", "10…300"),
    (FIXED, {"teeth": [40, 20]}, "teeth", "z1 ≤ z2"), (FIXED, {"teeth": [20.5, 40]}, "teeth[1]", "tam sayı"),
    (FIXED, {"teeth": 20}, "teeth", "iki öğeli"), (FIXED, {"teeth": [20]}, "teeth", "iki öğeli"),
    (FIXED, {"teeth": "çok"}, "teeth", "ya da auto"),
    (TIMING, {"width_mm": 25.4}, "width_mm", "'belt_drive.pitch' ad"), (FIXED, {"width_mm": 0}, "width_mm", "en çok 25,4"),
    (FIXED, {"width_mm": 25.5}, "width_mm", "en çok 25,4"), (FIXED, {"width_mm": "geniş"}, "width_mm", "en çok 25,4"),
    (FIXED, {"belt_teeth": 9}, "belt_teeth", "10…1000"), (FIXED, {"belt_teeth": 1001}, "belt_teeth", "10…1000"),
    (TIMING, {"belt_teeth": 60, "pitch": "L"}, "belt_teeth", "auto olamaz"),
    (FIXED, {"belt_teeth": 60, "pitch": "auto"}, "belt_teeth", "auto olamaz"),
    (FIXED, {"belt_teeth": 60, "center_distance_mm": 200}, "belt_teeth", "birlikte verilemez"),
])
def test_invalid_fields(data, fields, path, message):
    with pytest.raises(InputError) as error:
        parse(data, **fields)
    text = str(error.value)
    assert f"belt_drive.{path}" in text and message in text and "YAML" not in text


@pytest.mark.parametrize("data, message", [
    ({"power_kw": 5}, "Zorunlu alan eksik: 'belt_drive'"), ([1], "anahtar-değer"), ({"belt_drive": 5}, "'belt_drive'"),
    ({"belt_drive": None}, "'belt_drive'"), (V | {"bearings": {}}, "Bilinmeyen alan(lar): 'bearings'"),
    (V | {"report": {"project": 5}}, "'report.project' bir metin")])
def test_top_level(data, message):
    with pytest.raises(InputError) as error:
        parse_belt_input(data)
    assert message in str(error.value)


def test_files(tmp_path):
    assert sorted(p.stem for p in EXAMPLES.iterdir()) == ["disli_kayis", "duz", "v", "v_secili"]
    assert load_belt_input(EXAMPLES / "duz.yaml") == parse(FLAT)
    path = tmp_path / "kayis.yaml"
    for content, message in ((None, "bulunamadı"), (b"", "boş"), (b"belt_drive: [1", "biçim hatası")):
        if content is not None:
            path.write_bytes(content)
        with pytest.raises(InputError, match=message) as error:
            load_belt_input(path)
        assert "YAML" not in str(error.value)


# ------------------------------------------------------------------ tablolar

def test_service_factors():
    expected = [[(1.1, 1.1, 1.2), (1.1, 1.2, 1.3), (1.2, 1.3, 1.4), (1.3, 1.4, 1.5)],
                [(1.1, 1.2, 1.3), (1.2, 1.3, 1.4), (1.4, 1.5, 1.6), (1.5, 1.6, 1.8)]]
    assert [[tuple(service_factor(d, m, h) for h in (10, 16, 16.1)) for m in MACHINES] for d in DRIVERS] == expected
    assert service_factor("ağır kalkış", "çok ağır", 10.1) == 1.6 and DRIVERS == ("normal kalkış", "ağır kalkış")


def test_flat_materials():
    rows = [(m.name, m.allowable_stress, m.bending_modulus, m.modulus, m.density, m.friction, m.max_speed, m.max_frequency)
            for m in flat_materials().values()]
    assert rows == [
        ("Kösele HG", 4.5, 70, 450, 900, 0.30, 50, 25), ("Kösele G", 4.5, 80, 350, 950, 0.30, 40, 10),
        ("Kösele S", 4, 90, 250, 1000, 0.30, 30, 5), ("Kauçuk-pamuk", 4, 50, 350, 1200, 0.35, 40, 30),
        ("Balata-pamuk", 4.5, 50, 350, 1250, 0.35, 40, 30), ("Balata-kordon", 5.5, 30, None, 1250, 0.35, 40, 20),
        ("Pamuk", 4, 40, 350, 1300, 0.30, 40, 30)]


def test_standard_sizes():
    assert DIAMETERS == (63, 71, 80, 90, 100, 112, 125, 140, 160, 180, 200, 224, 250, 280, 315, 355, 400, 450, 500, 560, 630,
                         710, 800, 900, 1000, 1120, 1250, 1400, 1600, 1800, 2000)
    assert FLAT_DIAMETERS == (40, 50, *DIAMETERS)
    assert FLAT_WIDTHS == (16, 20, 25, 32, 40, 50, 63, 71, 80, 90, 100, 112, 125, 140, 160, 180, 200, 224, 250, 280, 315, 355,
                           400, 450, 500)
    assert PULLEY_TEETH == (10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 25, 28, 32, 36, 40, 48, 60)


def test_v_profiles():
    rows = {p.name: (p.k, p.diameters, p.mass, p.spacing, p.edge, p.groove) for p in PROFILES.values()}
    assert rows == {
        "SPZ": ((0.70991, 28.773, 6.8435e-5, 0.10281), (63, 630), 0.074, 12, 8, 2),
        "SPA": ((1.1869, 66.858, 1.1578e-4, 0.16815), (90, 800), 0.123, 15, 10, 2.8),
        "SPB": ((1.9181, 147.15, 1.8936e-4, 0.26536), (140, 1120), 0.195, 19, 12.5, 3.5),
        "SPC": ((3.5153, 399.64, 3.502e-4, 0.4743), (224, 2000), 0.377, 25.5, 17, 4.8)}
    lengths = "630 710 800 900 1000 1120 1250 1400 1600 1800 2000 2240 2500 2800 3150 3550 4000 4500 5000 5600 6300 7100 " \
              "8000 9000 10000 11200 12500"
    lengths = [int(v) for v in lengths.split()]
    for name, first, factors in (
            ("SPZ", 630, "0.82 0.84 0.86 0.88 0.90 0.93 0.94 0.96 1 1.01 1.02 1.05 1.07 1.09 1.11 1.13"),
            ("SPA", 800, "0.81 0.83 0.85 0.87 0.89 0.91 0.93 0.95 0.96 0.98 1 1.02 1.04 1.06 1.08 1.09"),
            ("SPB", 1250, "0.82 0.84 0.86 0.88 0.90 0.92 0.94 0.96 0.98 1 1.02 1.04 1.06 1.08 1.10 1.12 1.14"),
            ("SPC", 2240, "0.83 0.86 0.88 0.90 0.92 0.94 0.96 0.98 1 1.02 1.04 1.06 1.08 1.10 1.12 1.14")):
        values = [float(v) for v in factors.split()]
        start = lengths.index(first)
        assert PROFILES[name].lengths == dict(zip(lengths[start:start + len(values)], values)), name
    assert [ratio_factor(r) for r in (1, 1.0099, 1.01, 1.0599, 1.06, 1.2699, 1.27, 1.5799, 1.58, 20)] == [
        0, 0, 0.0095, 0.0095, 0.0614, 0.0614, 0.0872, 0.0872, 0.1071, 0.1071]


def test_timing_pitches():
    rows = [(p.name, p.pitch, p.base_width, p.tension, p.mass, p.max_speed, p.widths, p.min_teeth) for p in PITCHES.values()]
    assert rows == [
        ("XL", 5.08, 9.5, 50.17, 0.022, 50, (6.4, 7.9, 9.5), (10, 10, 12, 12, 15)),
        ("L", 9.525, 25.4, 244.46, 0.095, 40, (12.7, 19.1, 25.4), (12, 12, 14, 16, 18)),
        ("H", 12.7, 76.2, 2100.85, 0.448, 40, (19.1, 25.4, 38.1, 50.8, 76.2), (14, 16, 18, 20, 22)),
        ("XH", 22.225, 101.6, 4048.9, 1.484, 30, (50.8, 76.2, 101.6), (22, 24, 26, 30, None)),
        ("XXH", 31.75, 127, 6398.03, 2.473, 30, (50.8, 76.2, 101.6, 127), (22, 24, 26, None, None))]
    assert {p.name: p.belts for p in PITCHES.values()} == {
        "XL": (30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100, 105, 110, 115, 120, 125, 130),
        "L": (33, 40, 50, 56, 60, 64, 68, 72, 76, 80, 86, 92, 98, 104, 112, 120, 128, 136, 144, 160),
        "H": (48, 54, 60, 66, 72, 78, 84, 90, 96, 102, 108, 114, 120, 126, 132, 140, 150, 160, 170, 180, 200, 220, 250, 280, 340),
        "XH": (58, 64, 72, 80, 88, 96, 112, 128, 144, 160, 176, 200), "XXH": (56, 64, 72, 80, 96, 112, 128, 144)}
    speeds = (899, 900, 1199, 1200, 1799, 1800, 3599, 3600, 4799, 4800)
    assert [min_teeth("L", n) for n in speeds] == [12, 12, 12, 14, 14, 16, 16, 18, 18, None]
    assert min_teeth("H", 900) == 16 and min_teeth("XXH", 1800) is None


@pytest.mark.parametrize("boundaries, points", [
    (V_BOUNDARIES, [[(200, 4), (2000, 25), (4500, 35.5)], [(200, 11.3), (2000, 69), (2850, 79)], [(200, 44.6), (1700, 258)]]),
    (TIMING_BOUNDARIES, [[(511, 0.1), (10000, 1.1)], [(100, 0.171), (6000, 4.73)], [(100, 2.2), (5000, 50)],
                         [(100, 5.35), (2700, 80)]])])
def test_selection_diagrams(boundaries, points):
    assert [list(b) for b in boundaries] == points
    for index, line in enumerate(points):
        for (n_a, p_a), (n_b, p_b) in zip(line, line[1:]):
            assert boundary_power(boundaries[index], n_a) == pytest.approx(p_a)
            assert boundary_power(boundaries[index], n_b) == pytest.approx(p_b)
            middle = math.sqrt(n_a * n_b)                # logaritmik düzlemde orta nokta
            assert boundary_power(boundaries[index], middle) == pytest.approx(math.sqrt(p_a * p_b))
        for outside, a, b in ((line[0][0] / 3, line[0], line[1]), (line[-1][0] * 3, line[-2], line[-1])):
            slope = math.log(b[1] / a[1]) / math.log(b[0] / a[0])
            assert boundary_power(boundaries[index], outside) == pytest.approx(a[1] * (outside / a[0]) ** slope)


def test_region_starts_above_the_boundary():
    limits = [boundary_power(b, 1000) for b in V_BOUNDARIES]
    for index, limit in enumerate(limits):
        assert start_index(V_BOUNDARIES, 1000, limit) == index and start_index(V_BOUNDARIES, 1000, limit * 1.001) == index + 1
    assert parse_belt_input(belt("type: v, power_kw: 1, speed_rpm: 5, ratio: 1, service_factor: 1")).ratio == 1

"""Dişli tasarım dosyasının okunması: varsayılanlar, aralıklar, birlikte verilemeyen alanlar, tablolar."""
import math

import pytest

from gear_sizing.input_loader import load_gear_input, parse_gear_input
from gear_sizing.models import GearFactors, Lubrication, Tool
from gear_sizing.tables import (
    APPLICATION_FACTORS,
    DRIVERS,
    MACHINES,
    MODULE_SERIES,
    QUALITY_FACTORS,
    application_factor,
    materials,
    width_ratio_limit,
)
from shaft_sizing.input_loader import InputError
from tests.disli_ornekleri import EXAMPLES, changed, example

DUZ, HELIS, MODUL = (example(name) for name in ("duz", "helis", "modul"))
MANUAL = {"root_strength_mpa": 500, "contact_strength_mpa": 900}


def parse(data=DUZ, **fields):
    return parse_gear_input(changed(data, **fields))


# ------------------------------------------------------------------ geçerli girdiler

def test_defaults():
    inp = parse()
    assert (inp.power_kw, inp.torque, inp.speed_rpm, inp.teeth, inp.module) == (15, None, 1460, (20, 61), 3)
    assert (inp.width, inp.width_ratio, inp.quality) == (30, None, 8)
    assert (inp.helix_angle, inp.pressure_angle) == (0, math.radians(20))
    assert (inp.profile_shift, inp.center_distance, inp.pinion_shift) == ((0, 0), None, None)
    assert inp.tool == Tool(1.25, 0.375)
    assert (inp.reversing, inp.root_safety, inp.flank_safety) == (False, 1.4, 1.2)
    assert inp.lubrication == Lubrication(None, None) and inp.factors == GearFactors()
    assert (inp.application, inp.application_factor) == (("elektrik motoru", "hafif darbeli"), 1.25)


def test_units_and_blocks():
    inp = parse_gear_input(HELIS)
    assert inp.helix_angle == math.radians(15) and inp.center_distance == 160
    first, second = inp.materials
    assert (first.root_strength, first.contact_strength, first.e_modulus, first.poisson) == (800, 1400, 206e3, 0.3)
    assert first.hardened and first.size_class == "hard" and first.root_range is None
    assert (second.name, second.root_strength, second.root_range) == ("16MnCr5", 620, (620, 1000))
    assert inp.lubrication == Lubrication(220, (4, 4))
    assert (inp.application, inp.application_factor) == (None, 1.5)
    auto = parse_gear_input(MODUL)
    assert auto.module is None and auto.torque == 200e3 and auto.power_kw is None
    assert (auto.width, auto.width_ratio, auto.reversing) == (None, 6, True)
    assert parse(materials=[MANUAL, "St50"]).materials[0].size_class == "normal"


@pytest.mark.parametrize("reversing, safety, expected", [
    (False, None, (1.4, 1.2)), (True, None, (2, 1.2)), (True, {"flank": 1}, (2, 1)), (True, {"root": 1.5}, (1.5, 1.2)),
    (False, {"root": 1, "flank": 1.3}, (1, 1.3)),
])
def test_safety_defaults(reversing, safety, expected):
    inp = parse(reversing=reversing, safety=safety)
    assert (inp.root_safety, inp.flank_safety) == expected


def test_pairs_and_numbers_in_factors():
    inp = parse(factors={"kv": 1.2, "z_l": 0.9, "y_x": 0.95, "z_bd": [1.1, 1]}, lubrication={"roughness_rz_um": [3, 6]})
    assert (inp.factors.kv, inp.factors.z_l, inp.factors.y_x, inp.factors.z_bd) == (1.2, 0.9, (0.95, 0.95), (1.1, 1))
    assert inp.lubrication == Lubrication(None, (3, 6))


@pytest.mark.parametrize("name", ["tool", "safety", "lubrication", "factors"])
def test_empty_block_means_defaults(name):
    data = changed(DUZ)
    data["gear_pair"][name] = None
    assert parse_gear_input(data) == parse()


@pytest.mark.parametrize("written, expected", [
    ("16mncr5", "16MnCr5"), ("gg-25", "GG-25"), ("42CrMo4V nitrurlu", "42CrMo4V nitrürlü"),
    ("ALEVLE SERTLESTIRILMIS (dip yumusak)", "Alevle sertleştirilmiş (dip yumuşak)"),
    ("alevle sertleştirilmiş (DİP SERT)", "Alevle sertleştirilmiş (dip sert)"),
])
def test_material_names_ignore_case_and_accents(written, expected):
    assert parse(materials=[written, "St37"]).materials[0].name == expected


def test_application_names_ignore_case_and_accents():
    inp = parse(application={"driver": "Cok Silindirli MOTOR", "machine": "DUZGUN"})
    assert (inp.application, inp.application_factor) == (("çok silindirli motor", "düzgün"), 1.25)


@pytest.mark.parametrize("fields", [
    {"teeth": [8, 1000]}, {"teeth": [20, 20]}, {"module_mm": 0.3}, {"module_mm": 50}, {"module_mm": " AUTO "},
    {"width_mm": None, "width_ratio": 30}, {"quality": 4}, {"quality": 12}, {"helix_angle_deg": 0}, {"helix_angle_deg": 30},
    {"pressure_angle_deg": 15}, {"pressure_angle_deg": 25, "tool": {"tip_radius": 0.2}}, {"profile_shift": [-1, 1.5]},
    {"tool": {"dedendum": 1.1, "tip_radius": 0.5}}, {"tool": {"dedendum": 1.5, "tip_radius": 0}},
    {"application": None, "application_factor": 1}, {"application": None, "application_factor": 3},
    {"safety": {"root": 1, "flank": 1}}, {"lubrication": {"viscosity_40_mm2s": 10, "roughness_rz_um": 0.5}},
    {"lubrication": {"viscosity_40_mm2s": 1000, "roughness_rz_um": [50, 0.5]}},
    {"materials": [MANUAL | {"poisson": 0}, MANUAL | {"poisson": 0.5}]},
    {"factors": dict.fromkeys(("kv", "kh_beta", "kf_beta", "kh_alpha", "kf_alpha"), 1)},
    {"center_distance_mm": 122, "pinion_shift": -1}, {"center_distance_mm": 122, "pinion_shift": 1.5},
])
def test_range_ends_are_valid(fields):
    parse(**fields)


# ------------------------------------------------------------------ hatalar

PAIR_FACTORS = ("y_nt", "y_delta_rel", "y_r_rel", "y_x", "z_nt", "z_w", "z_x", "z_bd")


@pytest.mark.parametrize("fields, path, message", [
    ({"power_kw": 0}, "gear_pair.power_kw", "sıfırdan büyük"), ({"power_kw": "on"}, "gear_pair.power_kw", "bir sayı"),
    ({"power_kw": None}, "gear_pair.power_kw", "'gear_pair.torque_nm'. Birini girin"),
    ({"torque_nm": 5}, "gear_pair.torque_nm", "yalnız biri"),
    ({"power_kw": None, "torque_nm": -1}, "gear_pair.torque_nm", "sıfırdan büyük"),
    ({"speed_rpm": 0}, "gear_pair.speed_rpm", "sıfırdan büyük"), ({"speed_rpm": None}, "gear_pair.speed_rpm", "eksik"),
    ({"teeth": None}, "gear_pair.teeth", "eksik"), ({"teeth": [7, 20]}, "gear_pair.teeth[1]", "8…1000"),
    ({"teeth": [20, 1001]}, "gear_pair.teeth[2]", "8…1000"), ({"teeth": [20.5, 61]}, "gear_pair.teeth[1]", "tam sayı"),
    ({"teeth": [61, 20]}, "gear_pair.teeth", "önce küçük dişliyi yazın"), ({"teeth": 20}, "gear_pair.teeth", "iki öğeli"),
    ({"teeth": [20, 61, 5]}, "gear_pair.teeth", "iki öğeli"), ({"teeth": [True, 61]}, "gear_pair.teeth[1]", "bir sayı"),
    ({"module_mm": None}, "gear_pair.module_mm", "eksik"), ({"module_mm": 0.29}, "gear_pair.module_mm", "0,3…50 mm"),
    ({"module_mm": 51}, "gear_pair.module_mm", "0,3…50 mm"), ({"module_mm": "otomatik"}, "gear_pair.module_mm", "auto"),
    ({"width_mm": None}, "gear_pair.width_mm", "'gear_pair.width_ratio'. Birini girin"),
    ({"width_ratio": 6}, "gear_pair.width_ratio", "yalnız biri"), ({"width_mm": 0}, "gear_pair.width_mm", "sıfırdan büyük"),
    ({"width_mm": None, "width_ratio": 0}, "gear_pair.width_ratio", "sıfırdan büyük ve en çok 30"),
    ({"width_mm": None, "width_ratio": 30.1}, "gear_pair.width_ratio", "sıfırdan büyük ve en çok 30"),
    ({"quality": None}, "gear_pair.quality", "eksik"), ({"quality": 3}, "gear_pair.quality", "4…12"),
    ({"quality": 13}, "gear_pair.quality", "4…12"), ({"quality": 7.5}, "gear_pair.quality", "tam sayı"),
    ({"materials": None}, "gear_pair.materials", "eksik"), ({"materials": ["16MnCr5"]}, "gear_pair.materials", "iki öğeli"),
    ({"materials": ["16MnCr5", "X5"]}, "gear_pair.materials[2]", "Geçerli adlar: GG-20, GG-25"),
    ({"materials": [5, "16MnCr5"]}, "gear_pair.materials[1]", "Geçerli adlar"),
    ({"materials": [{"root_strength_mpa": 500}, "St37"]}, "gear_pair.materials[1].contact_strength_mpa", "eksik"),
    ({"materials": [MANUAL | {"e": 1}, "St37"]}, "gear_pair.materials[1].e", "Bilinmeyen alan"),
    ({"materials": [MANUAL | {"root_strength_mpa": 0}, "St37"]}, "gear_pair.materials[1].root_strength_mpa", "sıfırdan"),
    ({"materials": [MANUAL | {"contact_strength_mpa": -1}, "St37"]}, "gear_pair.materials[1].contact_strength_mpa",
     "sıfırdan"),
    ({"materials": ["St37", MANUAL | {"e_gpa": 0}]}, "gear_pair.materials[2].e_gpa", "sıfırdan büyük"),
    ({"materials": ["St37", MANUAL | {"poisson": 0.51}]}, "gear_pair.materials[2].poisson", "0…0,5"),
    ({"materials": ["St37", MANUAL | {"hardened": "evet"}]}, "gear_pair.materials[2].hardened", "true ya da false"),
    ({"application": None}, "gear_pair.application_factor", "Birini girin"),
    ({"application_factor": 1.5}, "gear_pair.application", "yalnız biri"),
    ({"application": None, "application_factor": 0.9}, "gear_pair.application_factor", "1…3"),
    ({"application": None, "application_factor": 3.1}, "gear_pair.application_factor", "1…3"),
    ({"application": {"driver": "türbin"}}, "gear_pair.application.machine", "eksik"),
    ({"application": {"driver": "rüzgar", "machine": "düzgün"}}, "gear_pair.application.driver",
     "elektrik motoru, türbin, çok silindirli motor, tek silindirli motor"),
    ({"application": {"driver": "türbin", "machine": "sakin"}}, "gear_pair.application.machine",
     "düzgün, hafif darbeli, orta darbeli, kuvvetli darbeli"),
    ({"application": "düzgün"}, "gear_pair.application", "anahtar-değer"),
    ({"helix_angle_deg": -1}, "gear_pair.helix_angle_deg", "0…30°"),
    ({"helix_angle_deg": 30.5}, "gear_pair.helix_angle_deg", "0…30°"),
    ({"pressure_angle_deg": 14}, "gear_pair.pressure_angle_deg", "15…25°"),
    ({"pressure_angle_deg": 26}, "gear_pair.pressure_angle_deg", "15…25°"),
    ({"profile_shift": 0.3}, "gear_pair.profile_shift", "iki öğeli"),
    ({"profile_shift": [-1.1, 0]}, "gear_pair.profile_shift[1]", "-1…1,5"),
    ({"profile_shift": [0, 1.6]}, "gear_pair.profile_shift[2]", "-1…1,5"),
    ({"center_distance_mm": 0}, "gear_pair.center_distance_mm", "sıfırdan büyük"),
    ({"center_distance_mm": 122, "profile_shift": [0, 0]}, "gear_pair.profile_shift", "birlikte verilemez"),
    ({"center_distance_mm": 122, "module_mm": "auto"}, "gear_pair.module_mm", "birlikte verilemez"),
    ({"pinion_shift": 0.3}, "gear_pair.pinion_shift", "'gear_pair.center_distance_mm' ile birlikte"),
    ({"center_distance_mm": 122, "pinion_shift": 1.6}, "gear_pair.pinion_shift", "-1…1,5"),
    ({"center_distance_mm": 122, "pinion_shift": -1.1}, "gear_pair.pinion_shift", "-1…1,5"),
    ({"tool": {"dedendum": 1}}, "gear_pair.tool.dedendum", "1,1…1,5"),
    ({"tool": {"dedendum": 1.6}}, "gear_pair.tool.dedendum", "1,1…1,5"),
    ({"tool": {"tip_radius": -0.1}}, "gear_pair.tool.tip_radius", "0…0,5"),
    ({"tool": {"tip_radius": 0.51}}, "gear_pair.tool.tip_radius", "0…0,5"),
    ({"tool": {"tip_radius": 0.5}}, "gear_pair.tool.tip_radius", "en çok 0,471"),
    ({"pressure_angle_deg": 25}, "gear_pair.tool.tip_radius", "en çok 0,317"),
    ({"tool": {"radius": 1}}, "gear_pair.tool.radius", "Bilinmeyen alan"),
    ({"reversing": 1}, "gear_pair.reversing", "true ya da false"),
    ({"safety": {"root": 0.9}}, "gear_pair.safety.root", "en az 1"),
    ({"safety": {"flank": 0.9}}, "gear_pair.safety.flank", "en az 1"),
    ({"safety": {"sf": 2}}, "gear_pair.safety.sf", "Bilinmeyen alan"),
    ({"lubrication": {"viscosity_40_mm2s": 9}}, "gear_pair.lubrication.viscosity_40_mm2s", "10…1000"),
    ({"lubrication": {"viscosity_40_mm2s": 1001}}, "gear_pair.lubrication.viscosity_40_mm2s", "10…1000"),
    ({"lubrication": {"roughness_rz_um": 0.4}}, "gear_pair.lubrication.roughness_rz_um", "0,5…50"),
    ({"lubrication": {"roughness_rz_um": [3, 51]}}, "gear_pair.lubrication.roughness_rz_um[2]", "0,5…50"),
    ({"lubrication": {"roughness_rz_um": [3]}}, "gear_pair.lubrication.roughness_rz_um", "iki öğeli"),
    ({"lubrication": {"oil": 1}}, "gear_pair.lubrication.oil", "Bilinmeyen alan"),
    *(({"factors": {name: 0.99}}, f"gear_pair.factors.{name}", "en az 1")
      for name in ("kv", "kh_beta", "kf_beta", "kh_alpha", "kf_alpha")),
    *(({"factors": {name: 0}}, f"gear_pair.factors.{name}", "sıfırdan büyük") for name in ("z_l", "z_v", "z_r")),
    *(({"factors": {name: [1, 0]}}, f"gear_pair.factors.{name}[2]", "sıfırdan büyük") for name in PAIR_FACTORS),
    ({"factors": {"kv": [1, 1]}}, "gear_pair.factors.kv", "bir sayı"),
    ({"factors": {"z_l": [1, 1]}}, "gear_pair.factors.z_l", "bir sayı"),
    ({"factors": {"ka": 1}}, "gear_pair.factors.ka", "Bilinmeyen alan"),
    ({"moduel": 1}, "gear_pair.moduel", "Bilinmeyen alan"),
])
def test_invalid_fields(fields, path, message):
    with pytest.raises(InputError) as error:
        parse(**fields)
    text = str(error.value)
    assert path in text and message in text
    assert "YAML" not in text


def test_largest_tip_radius_in_the_message_is_accepted():
    parse(tool={"tip_radius": 0.471})
    parse(pressure_angle_deg=25, tool={"tip_radius": 0.317})


@pytest.mark.parametrize("data, message", [
    ({"bearings": {}, "gear": {}}, "Bu bir mil tasarımı; python -m shaft_sizing ile açın."),
    ({"elements": []}, "Bu bir mil tasarımı; python -m shaft_sizing ile açın."),
    ({"power_kw": 5}, "Zorunlu alan eksik: 'gear_pair'"), ([1], "anahtar-değer"), ({"gear_pair": 5}, "'gear_pair'"),
    ({"gear_pair": DUZ["gear_pair"], "bearings": {}}, "Bilinmeyen alan(lar): 'bearings'"),
])
def test_top_level(data, message):
    with pytest.raises(InputError) as error:
        parse_gear_input(data)
    assert message in str(error.value)


@pytest.mark.parametrize("content, message", [
    (None, "bulunamadı"), (b"", "boş"), (b"gear_pair: [1", "biçim hatası"), ("gear_pair: ş".encode("cp1254"), "UTF-8")])
def test_files_that_cannot_be_read(tmp_path, content, message):
    path = tmp_path / "disli.yaml"
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(InputError, match=message) as error:
        load_gear_input(path)
    assert "YAML" not in str(error.value)


def test_example_files_are_read_from_their_own_folder():
    assert sorted(p.name for p in EXAMPLES.iterdir()) == ["delikli.yaml", "duz.yaml", "helis.yaml", "modul.yaml"]
    assert load_gear_input(EXAMPLES / "duz.yaml") == parse()


# ------------------------------------------------------------------ tablolar

MATERIAL_TABLE = """
GG-20 80/300 118 cast | GG-25 110/360 118 cast | GTS-35 330/320 170 cast | GTS-65 410/460 170 normal
GGG-40 370/370 173 cast | GGG-60 450/490 173 normal | GGG-100 520/700 173 normal
GS-52.1 280/320 202 normal | GS-60.1 320/380 202 normal
St37 250/320 206 normal | St50 350/430 206 normal | St60 410/460 206 normal | St70 460/530 206 normal
Ck45N 320…400/430…530 206 normal | 34CrMo4V 430…580/530…710 206 normal | 42CrMo4V 450…620/580…770 206 normal
34CrNiMo6V 460…620/590…780 206 normal | 30CrNiMo8V 470…640/600…790 206 normal
34CrNiMo12.8V 490…650/650…840 206 normal
Alevle sertleştirilmiş (dip sert) 500…750/1000…1230 206 hard*
Alevle sertleştirilmiş (dip yumuşak) 300…450/1000…1230 206 normal*
42CrMo4V nitrürlü 520…740/780…1000 206 hard* | 16MnCr5V nitrürlü 520…740/780…1000 206 hard*
C45N karbonitrürlü 460…600/650…750 206 hard* | 16MnCr5N karbonitrürlü 460…640/650…800 206 hard*
42CrMo4V karbonitrürlü 460…640/650…800 206 hard* | 34Cr4V karbonitrürlü 600…900/1100…1350 206 hard*
31CrMoV9V 560…840/1120…1250 206 hard* | 14CrMoV6.9V 560…840/1120…1250 206 hard*
16MnCr5 620…1000/1300…1500 206 hard* | 15CrNi6 620…1000/1300…1500 206 hard* | 17CrNiMo6 620…1000/1300…1500 206 hard*
"""      # ad σFM/pHlim E grup; * sertleştirilmiş


def test_material_table():
    rows = [row.strip() for line in MATERIAL_TABLE.strip().splitlines() for row in line.split("|")]
    assert len(rows) == len(materials())
    for row in rows:
        name, strengths, e_gpa, kind = row.rsplit(" ", 3)
        m = materials()[name]
        root, contact = (tuple(float(v) for v in part.split("…")) for part in strengths.split("/"))
        assert (m.root_range, m.contact_range) == ((root[0], root[-1]), (contact[0], contact[-1])), name
        assert (m.root_strength, m.contact_strength) == (root[0], contact[0]), name      # alt sınır
        assert (m.e_modulus, m.poisson) == (float(e_gpa) * 1e3, 0.3), name
        assert (m.size_class, m.hardened) == (kind.rstrip("*"), kind.endswith("*")), name
        assert m.group


def test_other_tables():
    assert DRIVERS == ("elektrik motoru", "türbin", "çok silindirli motor", "tek silindirli motor")
    assert [[application_factor(d, m) for d in DRIVERS] for m in MACHINES] == [
        [1, 1.1, 1.25, 1.5], [1.25, 1.35, 1.5, 1.75], [1.5, 1.6, 1.75, 2], [1.75, 1.85, 2, 2.25]]
    assert tuple(APPLICATION_FACTORS) == ("düzgün", "hafif darbeli", "orta darbeli", "kuvvetli darbeli")
    assert MODULE_SERIES == (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 16, 20, 25, 32, 40, 50)
    assert [QUALITY_FACTORS[q] for q in range(4, 13)] == [
        (2.1, 1.9), (3.9, 3.5), (7.5, 6.7), (14.9, 13.3), (26.8, 23.9), (39.1, 34.8), (52.8, 47.0), (76.6, 68.2),
        (102.6, 91.4)]
    assert [width_ratio_limit(q) for q in range(4, 13)] == [19, 19, 19, 11, 8, 8, 4.5, 4.5, 4.5]

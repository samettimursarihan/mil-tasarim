"""3.0'ın 2. bölümündeki kurallar: elle girilen döküm, girişim, büyük kavrama oranı, bölüm numaraları, tablolar."""
import pytest

from gear_sizing.input_loader import parse_gear_input
from gear_sizing.report import print_gear_report
from gear_sizing.tables import materials
from shaft_sizing import __main__ as shaft_cli
from shaft_sizing.input_loader import DesignError, InputError, parse_input
from tests.disli_ornekleri import EXAMPLES, case, changed, design, example, gear

REL = 1e-5
DUZ = example("duz")
CAST = {"root_strength_mpa": 110, "contact_strength_mpa": 360, "e_gpa": 118, "cast_iron": True}
LARGE = gear("torque_nm: 2500, speed_rpm: 60, teeth: [21, 63], module_mm: 16, width_mm: 200, quality: 10, "
             "application_factor: 1.25, materials: [GG-25, GG-25]")


def codes(data=DUZ, **fields):
    return {n.code for n in design(changed(data, **fields)).result.notices}


def lines_of(data):
    lines = []
    print_gear_report(design(data), lines.append)
    return lines


# ------------------------------------------------------------------ elle girilen dökme demir

@pytest.mark.parametrize("material", ["GG-25", CAST])
def test_cast_iron_given_by_hand_equals_the_table(material):
    r = design(changed(LARGE, materials=[material, material])).result
    assert r.y_x == pytest.approx((0.835, 0.835), rel=REL)
    assert r.s_f == pytest.approx((2.47455, 2.69981), rel=REL) and r.s_h == pytest.approx((1.24506, 1.33371), rel=REL)
    assert r.mass == pytest.approx((125.819, 1144.71), rel=REL)


def test_without_cast_iron_the_size_factor_is_that_of_steel():
    material = {k: v for k, v in CAST.items() if k != "cast_iron"}
    r = design(changed(LARGE, materials=[material, material])).result
    assert r.y_x == pytest.approx((0.934, 0.934), rel=REL) and r.s_f == pytest.approx((2.76794, 3.0199), rel=REL)


def test_density_of_a_material_given_by_hand():
    def density(**fields):
        steel = {"root_strength_mpa": 400, "contact_strength_mpa": 500}
        return parse_gear_input(changed(DUZ, materials=[steel | fields, "St37"])).materials[0].density
    assert density() == density(cast_iron=False) == 7850
    assert density(cast_iron=True, e_gpa=118) == 7200
    assert density(density_kg_m3=7100) == density(cast_iron=True, e_gpa=118, density_kg_m3=7100) == 7100


@pytest.mark.parametrize("fields, path, message", [
    ({"cast_iron": True}, "gear_pair.materials[1].e_gpa",
     "kır dökme demirde yaklaşık 118, temperde 170, küresel grafitlide 173 GPa"),
    ({"cast_iron": True, "e_gpa": 118, "hardened": True}, "gear_pair.materials[1].cast_iron", "birlikte verilemez"),
    ({"cast_iron": "evet"}, "gear_pair.materials[1].cast_iron", "true ya da false"),
    ({"density_kg_m3": 0}, "gear_pair.materials[1].density_kg_m3", "sıfırdan büyük"),
])
def test_invalid_cast_iron(fields, path, message):
    data = changed(DUZ, materials=[{"root_strength_mpa": 110, "contact_strength_mpa": 360} | fields, "GG-25"])
    with pytest.raises(InputError) as error:
        parse_gear_input(data)
    assert path in str(error.value) and message in str(error.value)


def test_densities_of_the_table():
    special = {"kır dökme demir": 7200, "siyah temper döküm": 7300, "küresel grafitli dökme demir": 7200}
    assert set(special) < {m.group for m in materials().values()}
    for m in materials().values():
        assert m.density == special.get(m.group, 7850), m.name


# ------------------------------------------------------------------ girişim ve kavrama oranı

@pytest.mark.parametrize("fields, shown, undercut", [
    ({"teeth": [17, 60], "profile_shift": [0, -0.5]}, True, False),
    ({"teeth": [17, 60], "profile_shift": [0, -0.4]}, False, False),
    ({"teeth": [16, 60], "profile_shift": [0, -0.6]}, True, True),
    ({"teeth": [16, 60], "profile_shift": [0, -0.3]}, False, True),
])
def test_interference_of_an_undercut_tooth(fields, shown, undercut):
    """Takım temel dairenin altına iniyorken (LF < 0) de girişim aranır."""
    r = design(changed(DUZ, **fields)).result
    assert r.tool_limit[0] < 0
    assert {n.code for n in r.notices} & {"interference_1", "undercut_1"} == (
        {"interference_1"} if shown else set()) | ({"undercut_1"} if undercut else set())


def test_interference_text():
    r = design(changed(DUZ, teeth=[17, 60], profile_shift=[0, -0.5])).result
    text = next(n.text for n in r.notices if n.code == "interference_1")
    assert text == ("Pinyon: öteki dişlinin başı, bu dişi açan takımdan daha derine iniyor (girişim); kavrama doğrusunda "
                    "-0,107 mm < -0,078 mm. Çoğu zaman x1 + x2'yi büyütmek gerekir.")


def test_interference_lines_in_the_report():
    def lines(data):
        report = lines_of(data)
        start = next(i for i, line in enumerate(report) if line.startswith("Girişim:"))
        assert any(line.startswith("  εα + εβ") for line in report[:start])
        return report[start + 1:start + 3]
    first, second = lines(DUZ)
    assert first == "  pinyon: Y − L2 = 41,5554 − 39,2093 = 2,3462 mm; mn·LF1 = 3·0,4869 = 1,4606 mm → uygun"
    assert second.startswith("  çark  : Y − L1 = ") and second.endswith("→ uygun")
    first, second = lines(case("D9"))
    assert first.endswith("→ girişim") and second.endswith("→ uygun")


@pytest.mark.parametrize("fields, shown", [
    ({"teeth": [40, 80], "pressure_angle_deg": 15}, True), ({"teeth": [40, 80], "pressure_angle_deg": 17.5}, False),
    ({"teeth": [30, 60], "pressure_angle_deg": 16, "helix_angle_deg": 20}, True),
])
def test_high_contact_ratio(fields, shown):
    assert ("high_contact_ratio" in codes(**fields)) == shown


def test_high_contact_ratio_counts_the_normal_section():
    """Helis dişlide εα değil εαn sayılır."""
    r = design(changed(DUZ, teeth=[30, 60], pressure_angle_deg=16, helix_angle_deg=20)).result
    assert (r.eps_alpha, r.eps_alpha_n) == pytest.approx((1.792, 2.0091), rel=1e-4)
    text = next(n.text for n in r.notices if n.code == "high_contact_ratio")
    assert "εαn = 2,009 > 2" in text and "en çok iki diş çiftinin kavradığını kabul eder; sonuç yaklaşıktır." in text


# ------------------------------------------------------------------ mil programı, tablo, ileti

def test_shaft_program_names_the_gear_program(capsys):
    message = "Bu bir dişli tasarımı; python -m gear_sizing ile açın."
    with pytest.raises(InputError) as error:
        parse_input(DUZ)
    assert str(error.value) == message
    assert shaft_cli.main([str(EXAMPLES / "duz.yaml")]) == 1
    assert capsys.readouterr().err == f"HATA: {message}\n"


@pytest.mark.parametrize("quality, spur, helical", [(4, 1, 1), (5, 1, 1), (6, 1, 1), (7, 1, 1.1), (8, 1.1, 1.2), (9, 1.2, 1.4)])
def test_transverse_factors(quality, spur, helical):
    for angle, expected in ((0, spur), (12, helical)):
        r = design(changed(DUZ, quality=quality, helix_angle_deg=angle)).result
        assert r.line_load >= 100 and (r.k_h_alpha, r.k_f_alpha) == (expected, expected)


def test_smallest_center_distance_in_the_message():
    with pytest.raises(DesignError, match="114,173 mm'yi aşmalı"):
        design(changed(DUZ, center_distance_mm=100))

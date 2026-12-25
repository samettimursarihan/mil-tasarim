"""Dişlinin gövdesi: göbek deliği, feder yuvası, ince gövde faktörü YB, kütle ve bunların karara etkisi."""
import math

import pytest

from gear_sizing.body import keyway_area, keyway_size, rim_factor, rim_state
from gear_sizing.input_loader import parse_gear_input
from gear_sizing.report import candidate_columns, candidate_rows, print_gear_report, summary_rows
from shaft_sizing.input_loader import InputError
from tests.disli_ornekleri import CASES, case, changed, design, example
from tests.test_disli_degerler import C_NAMES, compare

REL = 1e-5
DUZ, DELIKLI = example("duz"), example("delikli")

VALUES = """72.946 | 125 | 21.6566 | 0.357523 / 0.0712453 | 0.0122875 | 48.5612 / 199.356 | 45.5125 / 186.841
    | 48.9691 / 201.031 | 55.2874 / 204.651 | 44.0988 / 193.463 | 1.41476 / 2.00898 | -0.177945 / -3.84589 | 1.50369
    | 0.926525 | 3.66143 | 3004.29 | 2979.27 | 1182.98 | 638.582 | 3268.53 | 12.0978 | 21.2188 | 128.755 | 1.1406 | 1.20713
    | 1.1 | 1.1 | 2.29342 / 2.18234 | 1.73828 / 1.80277 | 0.729735 | 0.907348 | 140.818 / 89.4409 | 319.911 / 203.192
    | 1.93804 / 3.05129 | 2.37145 | 189.812 | 0.822986 | 0.989013 | 1.00291 / 1 | 1 | 1 | 1 | 543.205 | 835.583 / 833.157
    | 1.5558 / 1.56033 | 2.12482 / 1.92827"""


def report(data):
    lines = []
    print_gear_report(design(data), lines.append)
    return lines


def test_example():
    pair = design(DELIKLI)
    values = VALUES.split("|")
    assert len(values) == len(C_NAMES)
    for name, text in zip(C_NAMES, values):
        compare(pair.result, name, text)
    r = pair.result
    assert r.rim == pytest.approx((4.7494, 72.4313), rel=REL) and r.tooth_height == pytest.approx(5.59428, rel=REL)
    assert r.y_b == pytest.approx((1.55375, 1), rel=REL) and pair.status == "UYGUN"
    assert [(n.kind, n.code) for n in r.notices] == [("NOT", "thin_rim_1")]


@pytest.mark.parametrize("fields, rim, y_b, s_f, mass, codes", [
    ({"bore_mm": [30, 45], "keyway": [True, False]}, (7.95, 65.25), (1.02998, 1), (2.49529, 2.8277), (0.482489, 5.79484),
     ["thin_rim_1"]),
    ({"bore_mm": [36, 45], "keyway": [True, False]}, (4.95, 65.25), (1.78804, 1), (1.43739, 2.8277), (0.407477, 5.79484),
     ["thin_rim_1"]),
    ({"bore_mm": [42, 0]}, (5.25, None), (1.69389, 1), (1.51728, 2.8277), None, ["thin_rim_1"]),
    ({"bore_mm": [36.2, 0]}, (8.15, None), (1, 1), (2.57011, 2.8277), None, []),
    ({"bore_mm": [36.4, 0]}, (8.05, None), None, None, None, ["thin_rim_1"]),
])
def test_thin_rim(fields, rim, y_b, s_f, mass, codes):
    pair, before = design(changed(DUZ, **fields)), design(DUZ).result
    r = pair.result
    assert r.rim[0] == pytest.approx(rim[0], rel=REL) and r.rim[1] == (None if rim[1] is None else pytest.approx(rim[1]))
    if y_b:
        assert r.y_b == pytest.approx(y_b, rel=REL) and r.s_f == pytest.approx(s_f, rel=REL)
    if mass:
        assert r.mass == pytest.approx(mass, rel=REL)
    assert r.s_h == before.s_h and pair.status == "UYGUN" and [n.code for n in r.notices] == codes


def test_body_alone_fails_the_design():
    pair = design(case("G2"))
    r = pair.result
    assert r.rim[0] == pytest.approx(1.95) and r.y_b == pytest.approx((2.40082, 1), rel=REL)
    assert r.s_f == pytest.approx((1.42522, 3.76464), rel=REL) and r.s_h == pytest.approx((1.49555, 1.6132), rel=REL)
    assert pair.status == r.status == "YETERSİZ" and [n.code for n in r.notices] == ["low_line_load"]
    assert r.failures == ("pinyon gövdesi: sR = 1,95 mm ≤ 0,5·h = 3,38 mm; deliği küçültün, modülü büyütün ya da pinyonu "
                          "mille tek parça yapın",)
    lines = report(case("G2"))
    assert dict((row[0], row[1:]) for row in summary_rows(pair.inp, r))["Durum"] == ["YETERSİZ", "UYGUN"]
    assert next(line for line in lines if line.startswith("Durum")).split() == ["Durum", "YETERSİZ", "UYGUN"]
    assert f"  • {r.failures[0]}" in lines and lines[-1] == "SONUÇ: YETERSİZ"
    assert "  pinyon: sR = (52,5000 − 42)/2 − 3,3 = 1,9500 mm; sR/h = 1,9500/6,7500 = 0,2889 ≤ 0,5 → YETERSİZ" in lines


def test_wheel_body_fails_too():
    r = design(changed(DUZ, bore_mm=[0, 172])).result
    assert r.status == "YETERSİZ" and r.y_b[0] == 1 and r.failures[-1].startswith("çark gövdesi: sR = 1,75 mm ≤ 0,5·h")
    assert "ya da çarkı mille" in r.failures[-1]


def test_bore_that_reaches_the_root():
    pair = design(case("G3"))
    r = pair.result
    assert r.rim[0] == 0 and r.mass[0] is None and r.mass[1] is not None and r.status == "YETERSİZ"
    assert dict((row[0], row[1:]) for row in summary_rows(pair.inp, r))["Kütle [kg]"] == ["–", "6,169"]
    assert "    m = –: delik ya da yuva diş dibine ulaşıyor, sR ≤ 0" in report(case("G3"))


def test_module_selection_looks_at_the_body():
    auto = changed(DELIKLI, width_mm=None, center_distance_mm=None, module_mm="auto", width_ratio=5)
    pair = design(auto)
    r = pair.result
    assert (r.module, r.width, len(pair.candidates)) == (2.5, 40, 5)
    assert r.s_f == pytest.approx((1.73611, 3.62568), rel=REL) and r.s_h == pytest.approx((1.68561, 1.68561), rel=REL)
    assert r.y_b == pytest.approx((1.8961, 1), rel=REL)
    without = design(changed(auto, bore_mm=None, keyway=None))
    r = without.result
    assert (r.module, r.width, len(without.candidates)) == (2, 32, 4)
    assert r.s_f == pytest.approx((1.79597, 1.97811), rel=REL) and r.s_h == pytest.approx((1.24505, 1.24505), rel=REL)
    assert candidate_columns(pair.inp)[-3:] == ["sR1/h", "sR2/h", "Durum"] and len(candidate_rows(pair)[0]) == 11
    assert any("delikli dişlide sR/h > 0,5" in line for line in report(auto))
    assert len(candidate_rows(without)[0]) == 9


def test_module_is_rejected_for_the_body_alone():
    """2,5 mm'de SF ve SH yetiyor, yalnız gövde yetmiyor: seçim 3 mm'ye geçer."""
    data = changed(DELIKLI, width_mm=None, center_distance_mm=None, module_mm="auto", width_ratio=10, bore_mm=[32, 0],
                   keyway=[True, False])
    pair = design(data)
    last = pair.candidates[-2]
    assert last.module == 2.5 and len(last.failures) == 1 and last.failures[0].startswith("pinyon gövdesi: sR = ")
    assert min(last.s_f) >= 1.4 and min(last.s_h) >= 1.2
    assert pair.status == "UYGUN" and pair.result.module == 3


# ------------------------------------------------------------------ formüller ve sınırlar

@pytest.mark.parametrize("ratio, state, value", [
    (3, "uygun", 1), (1.2, "uygun", 1), (1.2 - 1e-10, "uygun", 1), (1.2 - 1e-6, "ince", 1.6 * math.log(2.242 / 1.2)),
    (0.5 + 1e-6, "ince", 2.40082), (0.5 + 1e-10, "yetersiz", 2.40082), (0.5, "yetersiz", 2.40082),
    (0.1, "yetersiz", 2.40082), (-1, "yetersiz", 2.40082),
])
def test_rim_factor_limits(ratio, state, value):
    assert rim_state(ratio * 7, 7) == state and rim_factor(ratio * 7, 7) == pytest.approx(value, rel=REL)
    assert rim_state(None, 7) == "uygun" and rim_factor(None, 7) == 1


@pytest.mark.parametrize("bore, size", [(12.5, (5, 2.3)), (17, (5, 2.3)), (28, (8, 3.3)), (42, (12, 3.3)), (50, (14, 3.8))])
def test_keyway_size_and_area(bore, size):
    assert keyway_size(bore) == size
    width, radius = size[0], bore / 2
    n = 20000                        # yuvanın delik dairesi dışında kalan alanı, şeritlerle
    strips = sum(radius + size[1] - math.sqrt(radius ** 2 - (width * ((i + 0.5) / n - 0.5)) ** 2) for i in range(n))
    assert keyway_area(bore, True) == pytest.approx(strips * width / n, rel=1e-7) and keyway_area(bore, False) == 0


@pytest.mark.parametrize("name, mass", [
    ("duz", (0.65551, 6.16938)), ("helis", (1.78117, 15.8197)), ("modul", (2.54705, 48.3061)),
    ("delikli", (0.360933, 8.18793)), ("D5", (22.2679, 108.838)),
])
def test_mass(name, mass):
    assert design(case(name)).result.mass == pytest.approx(mass, rel=REL)


def test_mass_is_in_the_report():
    lines = report(DELIKLI)
    assert "    m = 7850·35·(1957,372 − π·28²/4 − 27,943)/10⁹ = 0,36093 kg" in lines
    assert next(line for line in lines if line.startswith("Kütle [kg]")).split() == ["Kütle", "[kg]", "0,361", "8,188"]


# ------------------------------------------------------------------ girdi

def test_body_fields():
    inp = parse_gear_input(DELIKLI)
    assert (inp.bore, inp.keyway) == ((28, 42), (True, True))
    assert (inp.project, inp.author) == ("Redüktör, 1. kademe", "Samet Timur Sarıhan")
    single = parse_gear_input(changed(DUZ, bore_mm=25))
    assert (single.bore, single.keyway, single.project, single.author) == ((25, 25), (False, False), "", "")
    assert parse_gear_input(DUZ).bore == (0, 0)
    assert parse_gear_input(DUZ | {"report": None}).project == ""
    assert parse_gear_input(DUZ | {"report": {"author": " A "}}).author == "A"


@pytest.mark.parametrize("fields, path, message", [
    ({"bore_mm": -1}, "gear_pair.bore_mm", "en az 0"), ({"bore_mm": [20, "x"]}, "gear_pair.bore_mm[2]", "bir sayı"),
    ({"bore_mm": [20, 30, 40]}, "gear_pair.bore_mm", "iki öğeli"), ({"keyway": 1}, "gear_pair.keyway", "true ya da false"),
    ({"bore_mm": 20, "keyway": [True, "x"]}, "gear_pair.keyway[2]", "true ya da false"),
    ({"keyway": True}, "gear_pair.keyway", "pinyonun deliği yok"),
    ({"bore_mm": [0, 30], "keyway": True}, "gear_pair.keyway", "[false, true]"),
    ({"bore_mm": [30, 0], "keyway": True}, "gear_pair.keyway", "çarkın deliği yok"),
    ({"bore_mm": [12, 30], "keyway": True}, "gear_pair.keyway", "pinyonun 12 mm çaplı"),
    ({"bore_mm": [30, 50.5], "keyway": True}, "gear_pair.keyway", "12 < d ≤ 50 mm"),
])
def test_invalid_body(fields, path, message):
    with pytest.raises(InputError) as error:
        parse_gear_input(changed(DUZ, **fields))
    assert path in str(error.value) and message in str(error.value)


@pytest.mark.parametrize("report_block, path, message", [
    ({"project": 5}, "report.project", "bir metin"), ({"name": "x"}, "report.name", "Bilinmeyen alan"),
    ("x", "'report'", "anahtar-değer"),
])
def test_invalid_report_block(report_block, path, message):
    with pytest.raises(InputError) as error:
        parse_gear_input(DUZ | {"report": report_block})
    assert path in str(error.value) and message in str(error.value)


@pytest.mark.parametrize("name", [n for n in CASES if n != "D14"])
def test_without_a_bore_nothing_is_checked(name):
    """Deliksiz dişlide YB = 1, gövde kaydı ve satırı yok."""
    r = design(case(name)).result
    assert r.rim == (None, None) and r.y_b == (1, 1) and not any("rim" in n.code for n in r.notices)
    text = "\n".join(report(case(name)))
    assert "YB" not in text and "Gövde" not in text and "sR" not in text and "yuva =" not in text


def test_zero_bore_is_a_solid_gear():
    assert design(changed(DUZ, bore_mm=0)) == design(DUZ)


def test_assumptions_follow_the_bore():
    bored, half, solid = ("\n".join(report(d)) for d in (DELIKLI, changed(DUZ, bore_mm=[30, 0]), DUZ))
    assert "Dişliler dolu gövdelidir" in solid and "sR" not in solid
    for text in (bored, half):
        assert "güvenli taraftadır" in text and "Dişliler dolu gövdelidir" not in text
    assert "Deliği girilmeyen dişli (çark) dolu gövdeli sayılır" in half and "Deliği girilmeyen" not in bored
    assert all("düz disk" in text for text in (bored, half, solid))

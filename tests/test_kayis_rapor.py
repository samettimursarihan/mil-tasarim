"""Kayış raporu ve komut satırı. Satırların aritmetiği dişli raporundaki denetleyiciyle yeniden hesaplanır."""
import math
import random
import re

import pytest
import yaml

from belt_sizing import __main__ as cli
from belt_sizing.report import candidate_columns, candidate_rows, print_belt_report, shaft_inputs, summary_rows
from shaft_sizing.input_loader import DesignError
from tests import test_disli_rapor as checker
from tests.kayis_ornekleri import CASES, EXAMPLE_NAMES, EXAMPLES, belt, case, changed, design, example
from tests.test_disli_rapor import check_lines, section, titles

ALL = [*EXAMPLE_NAMES, *CASES]
UNITS = checker.UNITS | dict.fromkeys(("kW", "kg/m", "Hz", "1/s", "mm²", "adet"), 1)


@pytest.fixture(autouse=True)
def belt_units(monkeypatch):
    """Dişli raporunda geçmeyen birimler ve e^(…)."""
    monkeypatch.setattr(checker, "UNITS", UNITS)
    monkeypatch.setattr(checker, "UNIT", re.compile(
        r"\s(" + "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True)) + r")$"))
    monkeypatch.setattr(checker, "FUNCTIONS", checker.FUNCTIONS | {"e": math.e})
    monkeypatch.setattr(checker, "NUMERIC", re.compile(checker.NUMERIC.pattern.replace("(?:", r"(?:e(?=\^)|", 1)))


def report(data):
    lines = []
    print_belt_report(design(data), lines.append)
    return lines


# ------------------------------------------------------------------ satır denetimi

@pytest.mark.parametrize("line, valid", [
    ("m = e^(μ·β1) = e^(0,3·2,785874) = 2,30657", True), ("m = e^(μ·β1) = e^(0,3·2,785874) = 2,30757", False),
    ("Fs = qt·V² = 0,37000·8,50324² = 26,7529 N (santrifüj payı)", True), ("Fs = qt·V² = 0,37000·8,50324² = 26,7629 N", False),
    ("C1 = 1,25·(1 − 5^(−154,6530°/180°)) = 0,936407", True), ("C1 = 1,25·(1 − 5^(−154,6530°/180°)) = 0,936507", False),
])
def test_checker(line, valid):
    checked, wrong = check_lines([line])
    assert checked and (wrong == []) == valid


# Her raporda hesabı yazılı olması gereken büyüklükler: ortak ve türe özel
COMMON = {"Ph", "a_min", "L", "Lt", "V", "fb", "n1/n2", "n2", "T2", "Ft", "Fs", "F1 + Fs", "F2 + Fs", "F0", "fkol",
          "Fr", "Fr0", "δ", "k1", "k2", "qt"}
OWN = {"flat": {"σe", "σs", "m", "σ_pay", "A", "σ1", "σtop", "F1", "F2"},
       "v": {"P1", "C1", "gerekli z", "B", "m", "F1", "F2", "a − 0,015·L", "a + 0,03·L", "β1", "β2"},
       "timing": {"d1", "d2", "kw", "ze", "β1", "β2"}}


def names(checked):
    return {name.strip() for name in checked}


@pytest.mark.parametrize("name", ALL)
def test_report_arithmetic(name):
    lines = report(case(name))
    checked, wrong = check_lines(lines)
    assert wrong == []
    found = design(case(name))
    if found.result is None:
        assert {"Ph"} <= names(checked)
        return
    missing = (COMMON | OWN[found.inp.type]) - names(checked)
    assert not missing
    assert len(checked) >= 28, len(checked)


SEVERAL = {          # yetersiz, seçimsiz ve uyarılı tasarımlar; kapasitesi sıfır olanlar da
    "geniş düz": "type: flat, power_kw: 200, speed_rpm: 970, small_diameter_mm: 250, ratio: 2.8, material: Kösele HG, "
                 "thickness_mm: 7, service_factor: 1.1",
    "pay yok": "type: flat, power_kw: 5, speed_rpm: 970, small_diameter_mm: 100, ratio: 3, material: Kösele G, thickness_mm: 7, "
               "service_factor: 1",
    "santrifüj": "type: flat, power_kw: 5, speed_rpm: 5000, small_diameter_mm: 250, ratio: 1, material: Kösele HG, "
                 "thickness_mm: 2, service_factor: 1",
    "kayıyor": "type: flat, power_kw: 900, speed_rpm: 100, small_diameter_mm: 100, ratio: 2, material: Kösele HG, "
               "thickness_mm: 1, service_factor: 1",
    "çapraz tork": "type: flat, torque_nm: 90, speed_rpm: 700, small_diameter_mm: 200, large_diameter_mm: 455, crossed: true, "
                   "center_distance_mm: 700, thickness_mm: 5.5, width_mm: 63.5, friction: 0.28, service_factor: 1.234, material: "
                   "{allowable_stress_mpa: 4.1, bending_modulus_mpa: 33, density_kg_m3: 1111, modulus_mpa: 210}",
    "az kayış": "type: v, power_kw: 30, speed_rpm: 1450, profile: SPZ, small_diameter_mm: 100, ratio: 3, belts: 2, "
                "belt_length_mm: 1333, service_factor: 1.4",
    "hızlı V": "type: v, power_kw: 90, speed_rpm: 2900, profile: SPB, small_diameter_mm: 315, ratio: 1.1, service_factor: 1.4",
    "V yok": "type: v, power_kw: 2500, speed_rpm: 700, ratio: 3, service_factor: 1.4",
    "V eldeki": "type: v, torque_nm: 77.7, speed_rpm: 1234.5, small_diameter_mm: 133, ratio: 2.22, center_distance_mm: 610.5, "
                "service: {driver: ağır kalkış, machine: hafif, hours_per_day: 7.5}",
    "dar dişli": "type: timing, power_kw: 4, speed_rpm: 1450, pitch: H, teeth: [16, 40], width_mm: 22, belt_teeth: 77, "
                 "service_factor: 1.5",
    "az diş": "type: timing, power_kw: 0.05, speed_rpm: 5000, pitch: XL, teeth: [10, 40], center_distance_mm: 60, "
              "service_factor: 1.5",
    "dişli santrifüj": "type: timing, power_kw: 1, speed_rpm: 9000, pitch: XXH, teeth: [40, 40], service_factor: 1",
    "dişli yok": "type: timing, power_kw: 400, speed_rpm: 1450, ratio: 2, service_factor: 1.5",
    "dişli yavaş": "type: timing, torque_nm: 1.5, speed_rpm: 5000, ratio: 1.5, service_factor: 1.3",
}


@pytest.mark.parametrize("name", SEVERAL)
def test_report_arithmetic_of_difficult_designs(name):
    checked, wrong = check_lines(report(belt(SEVERAL[name])))
    assert wrong == [] and checked


def test_report_arithmetic_of_random_designs():
    rng, written = random.Random(12), 0
    for _ in range(240):
        kind = rng.choice(["flat", "v", "timing"])
        fields = {"type": kind, "speed_rpm": round(rng.uniform(100, 5000), 1), "service_factor": round(rng.uniform(1, 3), 2),
                  rng.choice(["power_kw", "torque_nm"]): round(10 ** rng.uniform(-1.5, 2), 3)}
        if kind == "timing":
            fields |= rng.choice([{"ratio": round(rng.uniform(1, 6), 2)}, {"teeth": [rng.randint(10, 40), rng.randint(40, 90)],
                                                                           "pitch": rng.choice(["XL", "L", "H", "XH", "XXH"])}])
        else:
            fields |= {"small_diameter_mm": rng.choice([100, 143.5, 250, 280]), "ratio": round(rng.uniform(1, 5), 2)}
        if kind == "flat":
            fields |= {"material": rng.choice(["Kösele HG", "Balata-kordon", "Pamuk"]), "thickness_mm": rng.choice([1, 3.3, 6]),
                       "crossed": rng.random() < 0.4}
        try:
            lines = report({"belt_drive": fields})
        except DesignError:
            continue
        assert check_lines(lines)[1] == [], fields
        written += 1
    assert written > 180


# ------------------------------------------------------------------ içerik

def test_sections_and_last_line():
    last = "Kuvvetler, ön gerilme ve mil hesabına girilecek değerler", "Kontroller", "Özet"
    for name, middle, selection in (("v", "Kayış sayısı", True), ("v_secili", "Kayış sayısı", False),
                                    ("duz", "Gerilmeler ve genişlik", False), ("disli_kayis", "Kayış genişliği", True)):
        lines = report(example(name))
        expected = ["Tork ve hesap gücü", *(["Seçim"] if selection else []), "Geometri ve hız", middle, *last]
        assert titles(lines) == [f"{i}. {t}" for i, t in enumerate(expected, start=1)]
        assert lines[-1] == "SONUÇ: UYGUN" and "Sağlanmayan koşullar:" not in lines
    for name in ("V yok", "dişli yok"):
        lines = report(belt(SEVERAL[name]))
        assert titles(lines) == ["1. Tork ve hesap gücü", "2. Seçim"] and lines[-2:] == ["", "SONUÇ: YETERSİZ"]
        assert "Denenen" in lines[-3] and "hiçbiri uygun değil." in lines[-3]
    assert report(belt(SEVERAL["az kayış"]))[-4:-2] == ["Sağlanmayan koşullar:", next(
        f"  • {f}" for f in design(belt(SEVERAL["az kayış"])).result.failures)]


def test_inputs_show_where_the_values_come_from():
    def inputs(data):
        lines = report(data)
        return "\n".join(lines[:lines.index("1. Tork ve hesap gücü")])
    v, chosen, flat, timing = (inputs(example(name)) for name in ("v", "v_secili", "duz", "disli_kayis"))
    assert "C = 1,3 (tablodan: normal kalkış, ağır iş makinesi, günde 12 saat)" in v
    assert "en çok 5 (varsayılan)" in v and "Kesit: program seçer" in v
    assert "Kesit: SPB (girildi)" in chosen and "d1 = 200 mm (girildi); d2 = 500 mm (girildi)" in chosen
    assert "Kösele HG: σem = 4,5 MPa, Eb = 70 MPa, E = 450 MPa" in flat and "fmax = 25 1/s (tablodan)" in flat
    assert "μ = 0,3 (tablodan)" in flat and "Sarılış: düz (varsayılan)" in flat
    assert "C = 1,2·1,4 = 1,68 (tablodan" in timing
    own = inputs(belt(SEVERAL["çapraz tork"]))
    for text in ("T1 = 90 N·m (girildi)", "C = 1,234 (girildi)", "μ = 0,28 (girildi)", "Sarılış: çapraz (girildi)",
                 "Vmax yok, fmax yok (girildi)", "genişlik b = 63,5 mm (girildi)"):
        assert text in own
    assert "en çok 3 (girildi)" in inputs(changed(example("v"), max_belts=3))
    assert "zb = 77 (girildi)" in inputs(belt(SEVERAL["dar dişli"])) and "L = 1333 mm (girildi)" in inputs(
        belt(SEVERAL["az kayış"]))


def test_selection_section():
    lines = section(report(example("v")), "2. Seçim")
    assert "  SPZ|SPA = 4·(1450/200)^[lg(25/4)/lg(2000/200)] = 19,3547 kW" in lines
    assert any("→ SPZ bölgesi" in line for line in lines)
    assert "Seçilen: SPZ, d1 = 112 mm, d2 = 280 mm, 5 kayış. Bundan sonraki bölümler bu seçimle." in lines
    found = design(example("v"))
    assert candidate_columns(found.inp) == ("Kesit", "d1 [mm]", "d2 [mm]", "a [mm]", "L [mm]", "V [m/s]", "P1 [kW]", "gerekli z",
                                            "z", "Durum")
    assert candidate_rows(found)[-1] == ["SPZ", "112", "280", "382,9", "1400", "8,50", "3,231", "4,923", "5", "UYGUN"]
    assert candidate_rows(found)[0][-1] == "uygun değil: kayış sayısı" and len(candidate_rows(found)) == 6
    timing = design(example("disli_kayis"))
    assert candidate_columns(timing.inp) == ("Hatve", "z1", "z2", "d1 [mm]", "a [mm]", "zb", "V [m/s]", "ze", "b [mm]",
                                             "P(b) [kW]", "Durum")
    assert candidate_rows(timing) == [["H", "18", "36", "72,77", "206,3", "60", "5,52", "7", "50,8", "7,260", "UYGUN"]]
    fast = section(report(belt("type: timing, power_kw: 900, speed_rpm: 1900, ratio: 1, service_factor: 1")), "2. Seçim")
    assert "Bu devir için zmin'i olmayan hatve atlanır: XXH." in fast


def test_width_table_and_center_distance():
    lines = section(report(example("disli_kayis")), "4. Kayış genişliği")
    marked = [line.split() for line in lines if "← seçilen" in line]
    assert [row[0] for row in marked] == ["50,8"]
    assert [line.split()[0] for line in lines if re.match(r"  +\d", line)] == ["19,1", "25,4", "38,1", "50,8", "76,2"]
    assert "a, L(a) = 762 mm denkleminin çözümüdür (sayısal): a = 206,3339 mm > a_min" in report(example("disli_kayis"))


def test_problems_in_the_table():
    found = design(belt("type: v, power_kw: 5, speed_rpm: 1450, small_diameter_mm: 250, ratio: 3, service_factor: 1"))
    first = candidate_rows(found)[0]
    assert first[:9] == ["SPZ", "250", *["–"] * 7] and first[9].startswith("hesaplanamaz: ")


def test_checks_and_notices():
    lines = section(report(belt(SEVERAL["geniş düz"])), "5. Kontroller")
    assert lines[0].startswith("gerilme: σtop = ") and lines[0].endswith("→ SAĞLANMIYOR") and " > σem = 4,5 MPa" in lines[0]
    assert lines[1] == "hız: V = 12,697 ≤ Vmax = 50 m/s → uygun"
    assert section(report(example("v")), "6. Kontroller")[0] == "kayış sayısı: gerekli z = 4,923 ≤ zmax = 5 adet → uygun"
    assert section(report(belt(SEVERAL["az kayış"])), "5. Kontroller")[0].endswith("> z = 2 adet → SAĞLANMIYOR")
    weak = section(report(belt(SEVERAL["dar dişli"])), "5. Kontroller")[0]
    assert re.fullmatch(r"güç: kapasite = [\d,]+ < Ph = 6 kW → SAĞLANMIYOR", weak)
    own = section(report(belt(SEVERAL["çapraz tork"])), "5. Kontroller")
    assert own[1].endswith("sınır girilmedi, denetlenmez") and own[2].endswith("sınır girilmedi, denetlenmez")
    kinds = set()
    for name in ALL:
        found = design(case(name))
        if found.result is None:
            continue
        text = "\n".join(report(case(name)))
        for notice in found.result.notices:
            kinds.add(notice.kind)
            assert f"  • {'UYARI' if notice.kind == 'UYARI' else 'Not'}: {notice.text}" in text
        checks = [line for line in report(case(name)) if line.endswith("SAĞLANMIYOR")]
        assert len(checks) == len(found.result.failures) and (checks == []) == (found.status == "UYGUN")
    assert len(kinds) == 2


def test_force_direction_in_words():
    def direction(data):
        return next(line.strip() for line in report(data) if "merkez doğrusu" in line and "Fr" in line)
    assert "gergin kola doğru 7,67° sapar" in direction(example("v"))
    assert "gevşek kola doğru" in direction(belt(SEVERAL["çapraz tork"]))
    assert direction(belt(SEVERAL["dişli santrifüj"])).startswith("Fr merkez doğrusu üzerindedir")


def test_tables():
    found = design(example("v"))
    assert summary_rows(found.inp, found.result) == [
        ["Etken çap d [mm]", "112", "280"], ["Sarılma açısı β [°]", "154,65", "205,35"], ["n [d/dk]", "1450,0", "580,0"],
        ["T [N·m]", "72,44", "181,11"], ["Mil kuvveti Fr [N]", "2764,4", "2764,4"],
        ["Mil kuvveti katsayısı k", "2,1369", "2,1369"]]
    timing = design(example("disli_kayis"))
    assert shaft_inputs(timing.inp, timing.result) == [
        ("power_kw", ("4", "4")), ("speed_rpm", ("1450", "725")), ("diameter_mm", ("72,7656", "145,5313")),
        ("force_factor", ("1,68000", "1,68000"))]
    assert summary_rows(timing.inp, timing.result)[0] == ["Diş sayısı z", "18", "36"]


def test_force_factor_below_one():
    """Mil programı k ≥ 1 ister; kayma yüzünden k2 bundan küçük çıkabilir."""
    fields = ("type: flat, crossed: true, material: Kösele HG, power_kw: 5, speed_rpm: 970, small_diameter_mm: 250, "
              "large_diameter_mm: 500, center_distance_mm: 420, thickness_mm: 4, friction: 1, service_factor: ")
    low, enough = design(belt(fields + "1")), design(belt(fields + "1.1"))
    assert low.result.force_factor[1] < 1 < enough.result.force_factor[1]
    assert "1 yazın" in "\n".join(report(belt(fields + "1"))) and "1 yazın" not in "\n".join(report(belt(fields + "1.1")))


def test_assumptions():
    for name in EXAMPLE_NAMES:
        text = "\n".join(report(example(name)))
        for part in ("Ön gerilme hesap gücüne", "gergi kasnağı yoktur", "Verim kaybı yoktur", "Küçük kasnak döndürür",
                     "Kapsam dışı: klasik V kayışı"):
            assert part in text
        assert ("kataloğuna bakılmalıdır" in text) == name.startswith("v")


# ------------------------------------------------------------------ komut satırı

@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_command_line(name, capsys):
    before = sorted(EXAMPLES.iterdir())
    assert cli.main([str(EXAMPLES / f"{name}.yaml")]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == report(example(name)) and captured.err == ""
    assert sorted(EXAMPLES.iterdir()) == before


@pytest.mark.parametrize("data, code, message", [
    (belt(SEVERAL["az kayış"]), 0, "SONUÇ: YETERSİZ"), (belt(SEVERAL["V yok"]), 0, "hiçbiri uygun değil."),
    (changed(example("v"), profile="B"), 1, "HATA: "), (changed(example("duz"), center_distance_mm=400), 1, "HATA: "),
    ({"bearings": {"a_mm": 0}}, 1, "HATA: Bu bir mil tasarımı; python -m shaft_sizing ile açın."),
    ({"gear_pair": {}}, 1, "HATA: Bu bir dişli tasarımı; python -m gear_sizing ile açın."),
])
def test_command_line_exit_codes(tmp_path, capsys, data, code, message):
    path = tmp_path / "tasarim.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    assert cli.main([str(path)]) == code
    captured = capsys.readouterr()
    text, other = (captured.err, captured.out) if code else (captured.out, captured.err)
    assert message in text and other == "" and list(tmp_path.iterdir()) == [path]


def test_command_line_with_a_missing_file(tmp_path, capsys):
    assert cli.main([str(tmp_path / "yok.yaml")]) == 1
    assert capsys.readouterr().err.startswith("HATA: ")


def test_no_forbidden_words_in_the_report():
    for data in (*map(case, ALL), *map(belt, SEVERAL.values())):
        text = "\n".join(report(data))
        assert not re.search(r"YAML|None|\bnan\b|\binf\b", text)

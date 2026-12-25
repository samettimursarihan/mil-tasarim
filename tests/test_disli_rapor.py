"""Dişli raporu ve komut satırı.

Rapordaki sayılardan oluşan her 'ifade = sonuç' yazılan sayılarla yeniden hesaplanır. İzin verilen fark, yazılan
sayıların son basamaklarındaki yuvarlamanın sonuca etkisi kadardır.
"""
import math
import re

import pytest
import yaml

from gear_sizing import __main__ as cli
from gear_sizing.formatting import plain, significant
from gear_sizing.geometry import involute
from gear_sizing.report import CANDIDATE_COLUMNS, candidate_rows, geometry_rows, print_gear_report, summary_rows
from tests.disli_ornekleri import BODY_CASES, CASES, EXAMPLE_NAMES, EXAMPLES, case, changed, design, example, gear
from tests.test_rapor_satirlari import joined, left_side, right_side

ALL = (*EXAMPLE_NAMES, *CASES, *BODY_CASES)

# ------------------------------------------------------------------ satır denetimi

UNITS = {"mm": 1, "µm": 1, "MPa": 1, "√MPa": 1, "N": 1, "N/mm": 1, "N·mm": 1, "N·m": 1e3, "m/s": 1, "d/dk": 1, "rad": 1,
         "kg": 1}
UNIT = re.compile(r"\s(" + "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True)) + r")$")
FUNCTIONS = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
             "inv": involute, "lg": math.log10, "ln": math.log, "sqrt": math.sqrt, "max": max, "min": min, "pi": math.pi,
             "deg": math.radians(1)}
NUMBER = re.compile(r"\d+(?:,\d+)?")
NUMERIC = re.compile(r"(?:asin|acos|atan|sin|cos|tan|inv|lg|ln|max|min|[\d\s,;+\-−·/^()\[\]°π√⁰¹²³⁴⁵⁶⁷⁸⁹])+")
SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
CONSTANTS = {"0,0002", "0,0193", "0,0087"}      # formül sabitleri: yuvarlanmış değil


def rounded(text):
    """Yazılan sayının yarım son basamağı; girdi ve sabitlerde (az basamaklı sayılarda) 0."""
    decimals = len(text.partition(",")[2])
    if text in CONSTANTS or not (decimals >= 4 or decimals >= 2 and len(text) >= 6):
        return 0.0
    return 0.5 * 10.0 ** -decimals


def evaluate(text):
    """(değer, yuvarlamadan gelen belirsizlik, birim çarpanı ya da None); sayısal ifade değilse None."""
    unit = UNIT.search(text)
    body = text[:unit.start()] if unit else text
    if not re.search(r"\d", body) or not NUMERIC.fullmatch(body):
        return None
    numbers = [m.group() for m in NUMBER.finditer(body)]
    code = NUMBER.sub("#", body)
    code = re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: f"**{m.group().translate(SUPERSCRIPT)}", code)
    code = re.sub(r"#°", "(#*deg)", code)
    code = re.sub(r"#(?=π)", "#*", code)
    code = re.sub(r"√#", "√(#)", code)
    for old, new in (("·", "*"), ("−", "-"), ("^", "**"), ("[", "("), ("]", ")"), (";", ","), ("π", "pi"), ("√", "sqrt")):
        code = code.replace(old, new)
    parts = code.split("#")
    values = [float(n.replace(",", ".")) for n in numbers]

    def value(changed_values):
        source = "".join(p + (repr(v) if v is not None else "") for p, v in zip(parts, [*changed_values, None]))
        return float(eval(source.strip(), {"__builtins__": {}}, FUNCTIONS))
    center, spread = value(values), 0.0
    for i, text_i in enumerate(numbers):
        if half := rounded(text_i):
            moved = [abs(value([*values[:i], values[i] + sign * half, *values[i + 1:]]) - center) for sign in (1, -1)]
            spread += max(moved)
    return center, spread, UNITS[unit[1]] if unit else None


def check_lines(lines):
    """(denetlenen satır başları, yanlış ya da gereğinden kaba yazılmış adımlar)."""
    checked, wrong = [], []
    for line in joined(lines):
        parts = re.split(r"\s*(?<![≤≥])=\s*", line)
        for left, right in zip(parts, parts[1:]):
            a, b = evaluate(left_side(left)), evaluate(right_side(right))
            if a is None or b is None:
                continue
            checked.append(parts[0])
            scale = a[2] / b[2] if a[2] and b[2] else 1.0
            difference, allowed = abs(a[0] * scale - b[0]), (a[1] * scale + b[1]) * 1.01 + 1e-12
            if difference > allowed or allowed > max(0.01 * abs(b[0]), 6e-4):
                wrong.append(f"{left_side(left)} = {right_side(right)}  (fark {difference:.2g}, izin {allowed:.2g})")
    return checked, wrong


def report(data):
    lines = []
    print_gear_report(design(data), lines.append)
    return lines


@pytest.mark.parametrize("line, valid", [
    ("Ft = 2·98109,20/60,0000 = 3270,31 N", True), ("Ft = 2·98109,20/60,0000 = 3270,41 N", False),
    ("αt = atan(tan(20°)/cos(15°)) = 20,6469°", True), ("αt = atan(tan(20°)/cos(15°)) = 20,6489°", False),
    ("T1 = 60·10⁶·22/(2π·960) = 218838,05 N·mm = 218,8380 N·m", True), ("T1 = 218838,05 N·mm = 218,8480 N·m", False),
    ("KFβ = 1,25^0,8066 = 1,1972", True), ("KFβ = 1,25^0,8066 = 1,1982", False),
    ("G = 0,375 − 1,25 + (-0,11262) = -0,98762", True), ("K3 = max(1; 2,071 − 0,357·0,7141) = 1,8161", True),
    ("p = lg(20,9069·63,8211/100) = 1,12525", True), ("x = inv(20°) + 2·(0,1000 + 0,2000)/77 = 0,02270", True),
])
def test_checker(line, valid):
    checked, wrong = check_lines([line])
    assert checked and (wrong == []) == valid


# Her raporda hesabı yazılı olması gereken büyüklükler
LINE_NAMES = {"E", "u", "n2", "T2", "mt", "αt", "βb", "a_d", "k", "pet", "Y", "sA", "sE", "εα", "εβ", "εαn", "εα + εβ", "v",
              "Ft", "Ftw", "Fr", "Fa", "Fn", "βw", "αwn", "w", "N", "KFβ", "Yε", "Zε", "G", "H", "θ", "sFn", "ρF", "dan",
              "αan", "γa", "αF", "hFa", "YFa", "La", "qs", "YSa", "Yβ", "ZH", "ZE", "Zβ", "ρC1", "pH0", "dibe göre: mn·(SFmin/SF)^(1/2)"}


@pytest.mark.parametrize("name", ALL)
def test_report_arithmetic(name):
    lines = report(case(name))
    checked, wrong = check_lines(lines)
    assert wrong == []
    if name == "D14":                # seçim yok: yalnız girdiler ve tork
        assert len(checked) >= 4
        return
    ratio = "width_ratio" in case(name)["gear_pair"]
    expected = {n for n in LINE_NAMES if not (ratio and n.startswith("dibe"))}
    assert expected <= set(checked)
    # İki dişli için ayrı yazılan adımlar: x_min, L, σF0, σF, σF_em, SF, pH, pH_em, SH
    for gear_name in ("pinyon", "çark"):
        assert sum(c.startswith(f"{gear_name}") for c in checked) >= 9
    assert len(checked) >= 105, len(checked)


@pytest.mark.parametrize("fields", [
    {"module_mm": 0.3, "width_mm": 2, "power_kw": 0.002}, {"module_mm": 40, "width_mm": 700, "power_kw": 9000, "speed_rpm": 9},
    {"helix_angle_deg": 30, "teeth": [97, 803]},
    {"factors": {"kf_beta": 1.3, "kh_alpha": 1.23456, "y_x": [0.9, 0.95], "z_l": 0.97, "z_nt": 1.1}},
])
def test_report_arithmetic_at_the_ends_of_the_range(fields):
    checked, wrong = check_lines(report(changed(example("duz"), **fields)))
    assert wrong == [] and len(checked) >= 100


# ------------------------------------------------------------------ içerik

def section(lines, title):
    """Başlığı title ile başlayan bölümün satırları."""
    start = next(i for i, line in enumerate(lines) if line.startswith(title) and set(lines[i + 1]) == {"-"})
    end = next((i for i in range(start + 2, len(lines)) if set(lines[i]) == {"-"}), len(lines) + 1)
    return [line for line in lines[start + 2:end - 1] if line]


def titles(lines):
    return [a for a, b in zip(lines, lines[1:]) if b and set(b) == {"-"}]


NUMBERS_WITH_MODULE = ["1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9."]


def test_sections_and_last_line():
    lines = report(example("duz"))
    assert [t.split()[0] for t in titles(lines)] == NUMBERS_WITH_MODULE
    assert lines[-1] == "SONUÇ: UYGUN"
    auto = report(example("modul"))
    assert [t.split()[0] for t in titles(auto)] == [*NUMBERS_WITH_MODULE, "10."] and auto[-1] == "SONUÇ: UYGUN"
    nothing = report(case("D14"))
    assert [t.split()[0] for t in titles(nothing)] == ["1.", "2."] and nothing[-1] == "SONUÇ: YETERSİZ"
    assert report(case("D4"))[-5:] == [
        "  • çark diş dibi: SF = 1,16 < 1,50", "  • pinyon yüzeyi: SH = 0,75 < 1,10", "  • çark yüzeyi: SH = 0,74 < 1,10", "",
        "SONUÇ: YETERSİZ"]


def test_inputs_show_where_the_values_come_from():
    text = "\n".join(report(example("duz")))
    assert "KA = 1,25 (tablodan: elektrik motoru, hafif darbeli iş makinesi)" in text
    assert "σFM = 620…1000 MPa, alt sınır 620 MPa; pHlim = 1300…1500 MPa, alt sınır 1300 MPa (tablodan)" in text
    helical = "\n".join(report(example("helis")))
    assert "KA = 1,5 (girildi)" in helical and "σFM = 800 MPa, pHlim = 1400 MPa (girildi)" in helical


@pytest.mark.parametrize("name, expected", [
    ("duz", ["KA = 1,25 (tablodan)", "KHβ = 1,25 (varsayılan)", "KHα = 1,1 (tablodan)", "KFα = 1,1 (tablodan)",
             "YNT = 1 (varsayılan)", "ZL = 1 (varsayılan)", "ZX = 1 (varsayılan)"]),
    ("D4", ["KA = 1,5 (girildi)", "KV = 1,15 (girildi)", "KHβ = 1,4 (girildi)", "KHα = 1 (tablodan)", "KFα = 1,3 (girildi)",
            "YNT = 1,1 / 1 (pinyon / çark) (girildi)", "ZB = 1, ZD = 1 (girildi)", "ZW = 1 / 1,1 (pinyon / çark) (girildi)"]),
])
def test_factor_sources_are_written(name, expected):
    lines = report(case(name))
    for line in expected:
        assert line in lines


def test_assumptions():
    dry, oiled = "\n".join(report(example("duz"))), "\n".join(report(example("helis")))
    for text in ("sonsuz ömür", "alt sınırı", "KHβ = 1,25 rijit", "boşluksuz", "dolu gövdeli", "Kapsam dışı", "scuffing"):
        assert text in dry and text in oiled
    assert "ZL = ZV = ZR = 1." in dry and "ZL = ZV = ZR = 1." not in oiled
    assert "rijit mil" not in "\n".join(report(case("D4")))         # KHβ elle girildi


def test_notices_are_in_the_report():
    pair = design(case("D3"))
    text = "\n".join(report(case("D3")))
    for notice in pair.result.notices:
        assert f"• {'UYARI' if notice.kind == 'UYARI' else 'Not'}: {notice.text}" in text
    assert "UYARI" not in "\n".join(report(example("duz")))


def test_tables():
    pair = design(example("modul"))
    assert CANDIDATE_COLUMNS == ("m [mm]", "b [mm]", "a [mm]", "v [m/s]", "SF1", "SF2", "SH1", "SH2", "Durum")
    assert candidate_rows(pair)[-1] == ["4", "76", "198,000", "2,752", "4,079", "4,220", "1,584", "1,616", "UYGUN"]
    assert len(candidate_rows(pair)) == 7
    rows = {row[0]: row[2:] for row in geometry_rows(pair.inp, pair.result)}
    assert rows["Diş başı dairesi da [mm]"] == ["82,400", "329,600"]
    assert rows["Diş dibi dairesi df [mm]"] == ["64,400", "311,600"]
    assert rows["Temel daire db [mm]"] == ["67,658", "304,460"] and rows["Diş yüksekliği h [mm]"] == ["9,000", "9,000"]
    failing = design(case("D3"))
    summary = {row[0]: row[1:] for row in summary_rows(failing.inp, failing.result)}
    assert summary["SF (en az 1,4)"] == ["4,351", "5,206"] and summary["SH (en az 1,2)"] == ["1,144", "1,368"]
    assert summary["Durum"] == ["YETERSİZ", "UYGUN"]


def test_values_for_the_shaft_design():
    lines = section(report(example("helis")), "4. Kuvvetler")
    rows = {line.split()[0]: line.split()[1:] for line in lines[-3:]}
    assert rows == {"pitch_diameter_mm": ["78,9610", "241,0390"], "pressure_angle_deg": ["20,5145", "20,5145"],
                    "helix_angle_deg": ["15,0510", "15,0510"]}


@pytest.mark.parametrize("value, text", [(5000000, "5000000"), (0.375, "0,375"), (100, "100"), (0, "0"), (-0.3, "-0,3"),
                                         (1e-9, "0"), (12.3456789, "12,3456789")])
def test_plain_numbers(value, text):
    assert plain(value) == text


@pytest.mark.parametrize("value, text", [(0, "0"), (0.0012345, "0,0012345"), (3270.312, "3270,31"), (1.5, "1,5000")])
def test_significant_digits(value, text):
    assert significant(value) == text


# ------------------------------------------------------------------ komut satırı

@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_command_line(name, capsys):
    assert cli.main([str(EXAMPLES / f"{name}.yaml")]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == report(example(name)) and captured.err == ""


@pytest.mark.parametrize("data, code, message", [
    (case("D3"), 0, "SONUÇ: YETERSİZ"), (case("D14"), 0, "Serideki hiçbir modül yetmiyor."),
    (changed(example("duz"), quality=3), 1, "HATA: Kalite ('gear_pair.quality') 4…12"),
    (changed(example("duz"), teeth=[8, 8]), 1, "HATA: Dişler kesintisiz kavramıyor"),
    ({"bearings": {"a_mm": 0}}, 1, "HATA: Bu bir mil tasarımı; python -m shaft_sizing ile açın."),
])
def test_command_line_exit_codes(tmp_path, capsys, data, code, message):
    path = tmp_path / "tasarim.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    assert cli.main([str(path)]) == code
    captured = capsys.readouterr()
    text, other = (captured.err, captured.out) if code else (captured.out, captured.err)
    assert message in text and other == ""


def test_command_line_with_a_shaft_example(capsys):
    assert cli.main([str(EXAMPLES.parent / "ornek.yaml")]) == 1
    assert capsys.readouterr().err == "HATA: Bu bir mil tasarımı; python -m shaft_sizing ile açın.\n"


def test_no_forbidden_words_in_the_report():
    for name in ALL:
        assert "YAML" not in "\n".join(report(case(name)))


def test_gear_helper():
    assert gear("a: 1") == {"gear_pair": {"a": 1}}

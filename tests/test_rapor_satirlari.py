"""Rapordaki hesap satırları ve tablolar yazıldığı gibi doğru mu?

Sayılardan oluşan her 'ifade = sonuç' yeniden hesaplanır. Yazılan her sayı, yuvarlandığı aralıkla temsil edilir;
iki yanın aralıkları kesişmiyorsa satır yanlıştır.
"""
import math
import re

import pytest

from shaft_sizing.cad_report import print_cad_report
from shaft_sizing.fatigue_report import SECTION_COLUMNS, print_fatigue_report, section_rows
from shaft_sizing.pipeline import write_pdf
from shaft_sizing.report import FORCE_COLUMNS, force_rows, print_report, stage1_table
from shaft_sizing.selection_report import PART_COLUMNS, part_rows, print_selection_report
from shaft_sizing.stiffness_report import (
    CRITICAL_COLUMNS,
    STIFFNESS_COLUMNS,
    critical_rows,
    print_stiffness_report,
    stiffness_rows,
)
from tests.test_yukler import NEW_EXAMPLES, OLD_EXAMPLES, analyze, design, run, with_ratio

# ------------------------------------------------------------------ satırları ayrıştırma

UNITS = {"mm": 1e-3, "m": 1.0, "µm": 1e-6, "MPa": 1e6, "GPa": 1e9, "N": 1.0, "kN": 1e3, "N·m": 1.0, "N/m": 1.0, "rad": 1.0,
         "rad/s": 1.0, "rad/m": 1.0, "saat": 1.0, "milyon devir": 1.0, "d/dk": 1.0, "N·m²": 1.0, "mm⁴": 1e-12, "kg/m": 1.0,
         "mm³": 1e-9, "kg": 1.0, "1/mm": 1e3, "1/MPa": 1e-6, "°C": 1.0}
UNIT = re.compile(r"\s+(" + "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r")$")
EXACT = {"0,56", "0,6", "0,5", "0,0005"}         # formüllerdeki ve girdideki sabitler, yuvarlanmış değil
SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
TOKEN = re.compile(r"\s*(?:(?P<num>\d{1,3}(?:\.\d{3})+(?!\d)|\d+(?:,\d+)?(?:e[-+]?\d+)?)|(?P<name>max|min|tan|cos|exp|π|√)"
                   r"|(?P<sup>⁻?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|(?P<op>[-+−·/^()\[\]|;,°]))")
NUMERIC = re.compile(r"(?:max|min|tan|cos|exp|⁻?[⁰¹²³⁴⁵⁶⁷⁸⁹]|[-+−·/^()\[\]|;,°π√\s\d.]|(?<=\d)e(?=[-+]?\d))+")


class Range(tuple):
    """Kapalı aralık (alt, üst)."""
    def __new__(cls, *values):
        return super().__new__(cls, (min(values), max(values)))

    def __add__(self, other):
        return Range(self[0] + other[0], self[1] + other[1])

    def __sub__(self, other):
        return Range(self[0] - other[1], self[1] - other[0])

    def __mul__(self, other):
        return Range(*(a * b for a in self for b in other))

    def __truediv__(self, other):
        assert other[0] > 0 or other[1] < 0, "sıfıra bölme"
        return Range(*(a / b for a in self for b in other))

    def __pow__(self, exponent):
        values = [a ** exponent for a in self]
        return Range(*values, 0.0) if exponent == 2 and self[0] < 0 < self[1] else Range(*values)

    def map(self, function):
        return Range(*(function(a) for a in self))


def number(text):
    """Yazılan sayının temsil ettiği aralık. Küçük tam sayılar kesindir; 1000 ve üstü yuvarlanmış olabilir."""
    if "e" in text:
        digits, _, power = text.partition("e")
        return number(digits) * Range(10.0 ** int(power))
    value = float(text.replace(".", "").replace(",", "."))
    decimals = len(text.partition(",")[2])
    half = 0.0 if text in EXACT or (not decimals and value < 1000) else 0.5 * 10.0 ** -decimals
    return Range(value - half, value + half)


class Expression:
    """Sayısal ifadenin değer aralığı."""

    def __init__(self, text):
        self.tokens, position = [], 0
        text = text.strip()
        while position < len(text):
            match = TOKEN.match(text, position)
            if match is None:
                raise ValueError(f"okunamadı: {text[position:]!r}")
            self.tokens.append((match.lastgroup, match[match.lastgroup]))
            position = match.end()
        self.at = 0
        self.value = self.sum()
        if self.at != len(self.tokens):
            raise ValueError(f"sonu okunamadı: {text!r}")

    def peek(self, *wanted):
        return self.at < len(self.tokens) and self.tokens[self.at][1] in wanted

    def take(self, *wanted):
        if self.at >= len(self.tokens) or wanted and self.tokens[self.at][1] not in wanted:
            raise ValueError(f"{wanted} bekleniyordu")
        self.at += 1
        return self.tokens[self.at - 1]

    def sum(self):
        value = self.product()
        while self.peek("+", "-", "−"):
            value = value + self.product() if self.take()[1] == "+" else value - self.product()
        return value

    def product(self):
        value = self.signed()
        while self.at < len(self.tokens):
            if self.peek("·"):
                self.take()
                value = value * self.signed()
            elif self.peek("/"):
                self.take()
                value = value / self.signed()
            elif self.peek("π", "√", "("):          # çarpma işaretsiz: 2π, 6(1 + ν)
                value = value * self.power()
            else:
                break
        return value

    def signed(self):
        if self.peek("-", "−"):
            self.take()
            return Range(0.0) - self.signed()
        return self.power()

    def power(self):
        value = self.atom()
        while self.at < len(self.tokens):
            if self.tokens[self.at][0] == "sup":
                value = value ** int(self.take()[1].translate(SUPERSCRIPT))
            elif self.peek("^"):
                self.take()
                exponent = self.atom()
                assert exponent[0] == exponent[1]
                value = value ** exponent[0]
            else:
                break
        return value

    def atom(self):
        kind, text = self.take()
        if kind == "num":
            value = number(text)
            if self.peek("°"):
                self.take()
                value = value.map(math.radians)
            return value
        if text == "π":
            return Range(math.pi)
        if text == "√":
            return self.atom().map(lambda v: math.sqrt(max(v, 0.0)))
        if text in ("max", "min"):
            close, values = {"(": ")", "[": "]"}[self.take("(", "[")[1]], [self.sum()]
            while self.peek(";", ","):
                self.take()
                values.append(self.sum())
            self.take(close)
            pick = max if text == "max" else min
            return Range(pick(v[0] for v in values), pick(v[1] for v in values))
        if text in ("tan", "cos", "exp"):
            self.take("(")
            value = self.sum()
            self.take(")")
            return value.map(getattr(math, text))
        if text in "([|":
            value = self.sum()
            self.take({"(": ")", "[": "]", "|": "|"}[text])
            if text == "|":
                low = 0.0 if value[0] < 0 < value[1] else min(map(abs, value))
                return Range(low, max(map(abs, value)))
            return value
        raise ValueError(f"beklenmeyen {text!r}")


def outside(text):
    """text'in ayraçların dışında kalan karakterlerinin yerleri."""
    depth, places = 0, []
    for i, ch in enumerate(text):
        if ch in ")]":
            depth -= 1
        if depth <= 0:
            places.append(i)
        if ch in "([":
            depth += 1
    return places


def left_side(text):
    """'= işaretinden önceki' parça: son ayırıcıdan sonrası."""
    cut = 0
    for i in outside(text):
        if text[i] in "→:;≤≥<>" or text.startswith(", ", i):
            cut = i + 1
    return text[cut:].strip()


def right_side(text):
    """'= işaretinden sonraki' parça: ilk ayırıcıya ya da nota kadar."""
    for i in outside(text):
        if text[i] in "→:;≤≥<>" or text.startswith(", ", i) or \
                (text.startswith(" (", i) and re.search(r"[\w²³⁴)\]]$", text[:i].rstrip())):
            return text[:i].strip()
    return text.strip()


def evaluate(text):
    """(aralık, birimin çarpanı ya da None); harfli ifadede ve (düşey; yatay) gibi vektörlerde None."""
    unit = UNIT.search(text)
    body = text[:unit.start()] if unit else text
    if not re.search(r"\d", body) or not NUMERIC.fullmatch(body) or body.count("(") != body.count(")"):
        return None
    if ";" in body and not re.search("max|min", body):
        return None
    return Expression(body).value, UNITS[unit[1]] if unit else None


def joined(lines):
    """'=' ile başlayan satırlar üsttekinin devamıdır."""
    result = []
    for line in lines:
        text = " ".join(line.split())
        if text.startswith("=") and set(text) != {"="}:
            result[-1] += f" {text}"
        else:
            result.append(text)
    return result


def check_lines(lines):
    """(denetlenen adım sayısı, yanlış adımlar)."""
    count, wrong = 0, []
    for line in joined(lines):
        parts = [p for p in re.split(r"\s*(?<![≤≥])=\s*", line)]
        for left, right in zip(parts, parts[1:]):
            a, b = evaluate(left_side(left)), evaluate(right_side(right))
            if a is None or b is None:
                continue
            count += 1
            (x, unit_x), (y, unit_y) = a, b
            scales = {(unit_x or 1.0) / (unit_y or 1.0)}       # SI ifade → sonucun birimi
            if unit_x is None:
                scales.add(1.0)                                # ifade zaten sonucun biriminde
            if not any(x[0] * s <= y[1] * (1 + 1e-12) + 1e-300 and x[1] * s >= y[0] * (1 - 1e-12) - 1e-300 if y[0] >= 0
                       else x[0] * s <= y[1] + 1e-12 and x[1] * s >= y[0] - 1e-12 for s in scales):
                wrong.append(f"{left_side(left)} = {right_side(right)}")
    return count, wrong


def report_lines(a):
    lines = []
    print_report(a.inp, a.res, lines.append)
    if a.fres is not None:
        print_fatigue_report(a.inp, a.fres, lines.append)
    if a.sres is not None:
        print_selection_report(a.inp, a.sres, lines.append)
    if a.cad is not None:
        print_cad_report(a.cad, None, lines.append)
    if a.stiff is not None:
        print_stiffness_report(a.inp, a.stiff, a.overall, lines.append)
    return lines


# ------------------------------------------------------------------ hesap satırları

@pytest.mark.parametrize("line, valid", [
    ("ω = 2π·400,0/60 = 41,888 rad/s", True), ("ω = 2π·400,0/60 = 41,988 rad/s", False),
    ("x: √(4·64,71² + 3·(-39,79)²) = 146,62 N·m", True), ("x: √(4·64,71² + 3·-39,79²) = 146,62 N·m", False),
    ("S = 295,0/√(35,78² + 3·12,97²) = 6,982", True), ("S = 295,0/√(39,37² + 3·12,97²) = 6,982", False),
    ("θ = √((0,5867)² + (5,7337)²)·10⁻⁴ = 5,7636·10⁻⁴ rad", True),
    ("θ = √((0,5867)² + (5,7337)²) = 5,7636·10⁻⁴ rad", False),
    ("σ = 32·118,977/(π·0,0350³) = 28,27 MPa", True), ("σ = 32·118,977/(π·0,0350³) = 28,27 mm", False),
    ("s = min[280,0 − 27,03·(1 − 0,7265), 470,0 − 27,03] = 272,61 MPa", True),
    ("C = 264,06·1152,0^(3/10) = 2188 N", True), ("C = 264,06·1152,0^(1/3) = 2188 N", False),
    ("Lh = (32500/264,06)^(10/3)·10⁶/(60·960,0) = 161.015.075 saat", True),
    ("sınır = 0,0005·l = 0,0005·200 mm = 100,00 µm", True), ("sınır = 0,0005·200 mm = 10,00 µm", False),
    ("σ = 4·|(-465,15) + 465,15|/(2π·0,0300²) = 0,00 MPa", True), ("d = 0,02337 m = 23,37 mm", True),
    ("d = [3,0406e-08 · 419,70]^(1/3) = 0,02337 m", True),
    ("β = exp(4,2·10⁻⁷·600,0²) = 1,163", True), ("β = exp(4,2·10⁻⁷·600,0²) = 1,173", False),
])
def test_checker(line, valid):
    """Denetleyicinin kendisi: doğru satırı geçirir, yanlışı bulur."""
    count, wrong = check_lines([line])
    assert count == 1 and (wrong == []) == valid


@pytest.mark.parametrize("name, ratio", [("ornek", 1), *((name, ratio) for name in (*OLD_EXAMPLES, *NEW_EXAMPLES)
                                                         if name != "ornek" for ratio in (1, 0, -1))])
def test_report_arithmetic(name, ratio):
    a = analyze(design(name)) if name == "ornek" else run(name, ratio)
    count, wrong = check_lines(report_lines(a))
    assert wrong == []
    assert count >= {"ornek": 15, "kademeli": 60}.get(name, 90), count


@pytest.mark.parametrize("name", ["ara_mil", "tasarim_rijitlik", "kasnak_disli", "helis", "zor"])
def test_report_arithmetic_with_a_roller_bearing(name):
    data = with_ratio(design(name), -0.4)
    data["bearings_design"]["free_bearing"] = "roller"
    count, wrong = check_lines(report_lines(analyze(data)))
    assert wrong == [] and count >= 90


# ------------------------------------------------------------------ tablolar

def table(text):
    return [line.split("|") for line in text.strip().splitlines()]


FORCES = {
    ("ara_mil", 1): """
1. dişli|60,0|1313,0|488,6|279,1|–|-488,6|1313,0|-279,1
2. dişli|140,0|3501,4|1302,9|744,2|–|1302,9|3501,4|744,2""",
    ("kasnak_disli", -1): """
Kasnak|-65,0|–|–|–|994,7|0,0|994,7|0,0
Dişli|95,0|994,7|362,0|–|–|362,0|994,7|0,0
Kasnak ağırlığı|-65,0|–|–|–|40,0|-40,0|0,0|0,0""",
}
STAGE1 = {
    ("ara_mil", 1): """
T [N·m]|R_A [N]|R_B [N]|R_x [N], yatak A|M_max [N·m]|Kritik x [mm]|d_min [mm]
131,30|1983,0|3030,6|465,2|181,84|140,0⁻|23,37""",
    ("kasnak_disli", -1): """
T [N·m]|R_A [N]|R_B [N]|M_max [N·m]|Kritik x [mm]|d_min [mm]
39,79|1827,4|907,8 (r = −1)|77,16 (r = −1)|95,0⁻ (r = −1)|18,00""",
}
SECTIONS = {
    ("ara_mil", 1): """
15,0|Kademe 1|30|1,50|11,22|0,66|279,82|0,900|13,466|28,200|15,47|UYGUN
60,0⁺|1. dişli feder yuvası|35|1,60|28,27|27,03|272,61|0,875|4,746|8,445|26,15|UYGUN
85,0|Kademe 2|35|1,50|32,34|27,03|272,61|0,875|4,425|7,838|26,75|UYGUN
110,0|Kademe 3|35|1,50|36,44|27,03|272,61|0,875|3,927|7,285|27,83|UYGUN
140,0⁺|2. dişli feder yuvası|35|1,60|43,20|0,00|280,00|0,875|3,190|7,755|29,67|UYGUN
170,0|Kademe 4|30|1,50|34,30|0,00|280,00|0,900|4,408|9,767|22,75|UYGUN""",
    ("kasnak_disli", -1): """
-65,0⁺|Kasnak feder yuvası|22|1,60|32,96|0,00|240,00|0,940|3,893|8,950|17,47|UYGUN
-35,0|Kademe 1|22|1,50|43,62|0,00|240,00|0,940|3,138|6,763|18,82|UYGUN
0,0|A yatağı|25|1,70|47,79|0,00|240,00|0,925|2,487|6,173|23,17|UYGUN
12,0|Kademe 2|25|1,50|48,61|0,00|240,00|0,925|2,770|6,068|22,32|UYGUN
60,0|Kademe 3|30|1,50|30,21|0,00|240,00|0,900|4,337|9,764|22,88|UYGUN
95,0⁻|Dişli feder yuvası|30|1,60|31,88|0,00|240,00|0,900|3,854|9,253|23,84|UYGUN
130,0|Kademe 4|25|1,50|29,59|0,00|240,00|0,925|4,552|9,970|18,79|UYGUN""",
}
STIFFNESS = {
    ("ara_mil", 1): """
1. dişlide sehim;31,32 µm;x = 60,0 mm;–;–
2. dişlide sehim;36,12 µm;x = 140,0 mm;–;–
Yataklar arası en büyük sehim;39,81 µm;x = 113,4 mm;–;–
En büyük |sehim|, tüm mil;39,81 µm;x = 113,4 mm;100,00 µm;UYGUN
A yatağında eğim;5,764·10⁻⁴ rad;x = 0,0 mm;–;–
B yatağında eğim;7,168·10⁻⁴ rad;x = 200,0 mm;–;–
En büyük |eğim|, tüm mil;7,168·10⁻⁴ rad;B yatağı (x = 200,0 mm);0,001 rad;UYGUN
Burulma, ortalama;0,00922 rad/m;1. dişli–2. dişli arası;–;–
Burulma, en büyük yerel;0,01100 rad/m;Ø35 kademesi;0,005 rad/m;UYARI""",
    ("kasnak_disli", -1): """
Kasnakta sehim;76,14 µm (r = −1);x = -65,0 mm;–;–
Dişlide sehim;32,73 µm (r = −1);x = 95,0 mm;–;–
Yataklar arası en büyük sehim;32,82 µm (r = −1);x = 90,6 mm;–;–
En büyük |sehim|, tüm mil;110,25 µm (r = −1);sol uç (x = −90,0 mm);90,00 µm;YETERSİZ
A yatağında eğim;7,696·10⁻⁴ rad (r = −1);x = 0,0 mm;–;–
B yatağında eğim;5,821·10⁻⁴ rad (r = −1);x = 180,0 mm;–;–
En büyük |eğim|, tüm mil;1,364·10⁻³ rad (r = −1);kasnak (x = −65,0 mm);0,001 rad;YETERSİZ
Burulma, ortalama;0,01055 rad/m;kasnak–dişli arası;–;–
Burulma, en büyük yerel;0,02136 rad/m;Ø22 kademesi;0,005 rad/m;UYARI""",
}
CRITICAL = {
    ("ara_mil", 1): """
1.|36.286|0,0110|0,85–1,25|UYGUN
2.|134.155|0,0030|0,85–1,25|UYGUN
3.|674.030|0,0006|0,85–1,25|UYGUN""",
    ("kasnak_disli", -1): """
1.|18.728|0,0513|0,85–1,25|UYGUN
2.|67.226|0,0143|0,85–1,25|UYGUN
3.|393.792|0,0024|0,85–1,25|UYGUN""",
}
PARTS = {
    ("ara_mil", 1): """
Yatak A|6206|30×62×16|C = 20,30 kN, Lh = 44.703 saat, s0 = 5,65|sol|UYGUN
Yatak B|6306|30×72×19|C = 29,60 kN, Lh = 38.822 saat, s0 = 5,28|sağ|UYGUN
1. dişli|Feder A|10×8×40|p_mil = 50,0, p_göbek = 75,8, τ = 25,0 MPa|sol|UYGUN
2. dişli|Feder A|10×8×40|p_mil = 50,0, p_göbek = 75,8, τ = 25,0 MPa|sağ|UYGUN""",
    ("kasnak_disli", -1): """
Yatak A|6305|25×62×17|C = 23,40 kN, Lh = 36.454 saat, s0 = 6,35|sol|UYGUN
Yatak B|6005|25×47×12|C = 11,90 kN, Lh = 39.111 saat, s0 = 7,22|sağ|UYGUN
Kasnak|Feder A|6×6×25|p_mil = 54,4, p_göbek = 68,0, τ = 31,7 MPa|sol|UYGUN
Dişli|Feder A|8×7×20|p_mil = 55,3, p_göbek = 67,0, τ = 27,6 MPa|sağ|UYGUN""",
}


@pytest.mark.parametrize("name, ratio", FORCES)
def test_tables(name, ratio):
    a, key = run(name, ratio), (name, ratio)
    assert FORCE_COLUMNS == ("Yük", "x [mm]", "Ft [N]", "Fr [N]", "Fa [N]", "F [N]", "Düşey [N]", "Yatay [N]",
                             "Eksenel [N]")
    assert force_rows(a.inp, a.res) == table(FORCES[key])
    columns, row = stage1_table(a.inp, a.res)
    assert [list(columns), row] == table(STAGE1[key])
    assert SECTION_COLUMNS == ("x", "Kesit", "d", "βk", "σ_vg", "σ_vm", "σ_ed'", "b0", "S_yorulma", "S_akma", "d_ger",
                               "Durum")
    assert section_rows(a.fres) == table(SECTIONS[key])
    assert STIFFNESS_COLUMNS == ("Büyüklük", "Değer", "Konum", "Sınır", "Durum")
    assert stiffness_rows(a.stiff) == [line.split(";") for line in STIFFNESS[key].strip().splitlines()]
    assert CRITICAL_COLUMNS == ("Kritik devir", "n_kr [d/dk]", "n/n_kr", "Yasak bölge", "Durum")
    assert critical_rows(a.stiff) == table(CRITICAL[key])
    assert PART_COLUMNS == ("Konum", "Parça", "Ölçü [mm]", "Değerler", "Montaj", "Durum")
    assert part_rows(a.sres) == table(PARTS[key])


def test_tables_in_the_pdf(tmp_path):
    """PDF'teki girdi ve sonuç tabloları aynı hücreleri aynı satırda gösterir; feder satırlarında emniyet değerleri."""
    fitz = pytest.importorskip("pymupdf")
    data = design("ara_mil")
    data["keys"][0] |= {"p_shaft_allow_mpa": 110, "p_hub_allow_mpa": 85, "tau_allow_mpa": 65}
    a = analyze(data)
    with fitz.open(write_pdf(a, [], tmp_path / "rapor.pdf")) as doc:
        rows = set()
        for page in doc:
            lines = {}
            for x, _, _, bottom, word, *_ in page.get_text("words"):
                lines.setdefault(round(bottom), []).append((x, word))
            rows |= {" ".join(word for _, word in sorted(line)) for line in lines.values()}
    for row in (["Feder", "Yer", "Göbek [mm]", "Form", "p_mil [MPa]", "p_göbek [MPa]", "τ [MPa]"],
                ["1. dişli federi", "1. dişli", "45", "A", "110", "85", "65"],
                ["2. dişli federi", "2. dişli", "50", "A", "100", "80", "60"],
                *table(FORCES["ara_mil", 1]), *table(CRITICAL["ara_mil", 1])):
        assert " ".join(row) in rows, row

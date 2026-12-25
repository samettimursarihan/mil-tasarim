"""Otomatik βk (DIN 743-2): çentik faktörleri, üç burulma türünde kesitler, girdi hataları ve gösterim.

Beklenen değerler programdan bağımsız hesaplanmıştır; bağıl tolerans %0,1. Çaplar mm.
"""
import copy
import math
import re

import matplotlib.pyplot as plt
import pytest

from shaft_sizing.fatigue import SectionCase, evaluate_cases, required_diameter
from shaft_sizing.fatigue_plotting import build_smith_figure
from shaft_sizing.fatigue_report import AUTO_NOTE, print_fatigue_report, print_summary_table, section_rows
from shaft_sizing.form_data import form_from_data, form_to_data
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import FatigueMaterial
from shaft_sizing.notch import NotchFactors, normalize_notch, step_factors, strength_factors
from shaft_sizing.pipeline import write_pdf
from tests.test_eleman_girdisi import assert_round_trip
from tests.test_rapor_satirlari import check_lines
from tests.test_yukler import INF, analyze, close, design

MPA = 1e6


def automatic(data):
    """Bütün kesitlerin βk'si otomatik."""
    data = copy.deepcopy(data)
    for section in data["fatigue"]["sections"]:
        section.pop("alpha_k", None), section.pop("eta_k", None)
        section["beta_k"] = "auto"
    return data


def at_ratio(data, ratio):
    data = copy.deepcopy(data)
    data["fatigue"]["torque_ratio"] = ratio
    return data


def rijitlik_oto(ratio=1):
    return at_ratio(automatic(design("tasarim_rijitlik")), ratio)


def checked(sections):
    """Kesit sonuçları: (S_yorulma, S_akma, gerekli çap [mm])."""
    return [(s.governing.stress.safety_fatigue, s.governing.stress.safety_yield, s.required_diameter * 1e3)
            for s in sections]


def with_powers(line):
    """10^−(…) ve (…)^0,38 gibi üsleri sayıya çevirir: satır denetleyicisi yalnız kesin üsleri okur."""
    def value(match):
        base, sign, exponent = (float(eval(t.replace(",", "."), {})) if t not in ("", "−") else -1.0 if t else 1.0
                                for t in match.groups())
        return f"{base ** (sign * exponent):.7f}".replace(".", ",")
    return re.sub(r"(\([\d,./]+\)|\b10)\^(−?)(\([\d,. +/]+\)|0,\d+)(?![\d/])", value, line)


def lines_of(function, *args, **kwargs):
    lines = []
    function(*args, out=lines.append, **kwargs)
    return lines


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


# ------------------------------------------------------------------ faktörler

@pytest.mark.parametrize("re, d, big, r, alpha, phi, support, beta", [
    (295, 25, 30, 1.25, (1.9841, 2.1676, 1.4875), 0.1306, (1.2599, 1.1728), (1.5748, 1.7205, 1.2683)),
    (295, 30, 35, 1.5, (1.9488, 2.1212, 1.4639), 0.1396, (1.2382, 1.1578), (1.5740, 1.7132, 1.2644)),
    (295, 25, 35, 1.25, (2.0789, 2.3148, 1.5596), 0.1000, (1.2563, 1.1728), (1.6548, 1.8425, 1.3298)),
    (295, 22, 25, 1.2, (1.8561, 2.0176, 1.4141), 0.1545, (1.2680, 1.1764), (1.4638, 1.5912, 1.2020)),
    (335, 30, 50, 2, (1.9456, 2.1757, 1.5027), 0, (1.1698, 1.1200), (1.6633, 1.8600, 1.3416)),
    (335, 42, 50, 2.5, (1.8794, 2.0487, 1.4350), 0.1417, (1.1622, 1.1074), (1.6170, 1.7627, 1.2958)),
    (335, 35, 42, 2, (1.9097, 2.0841, 1.4512), 0.1371, (1.1810, 1.1200), (1.6170, 1.7646, 1.2957)),
    (335, 30, 35, 1.6, (1.9131, 2.0821, 1.4468), 0.1429, (1.2029, 1.1342), (1.5904, 1.7309, 1.2756)),
])
def test_step_factors(re, d, big, r, alpha, phi, support, beta):
    for d1, d2 in ((d, big), (big, d)):          # geçişin yönü fark etmez
        f = step_factors(d1 / 1e3, d2 / 1e3, r / 1e3, re * MPA)
        s = f.step
        assert (s.d, s.big, s.r) == close((d / 1e3, big / 1e3, r / 1e3))
        assert (s.alpha_bending, s.alpha_axial, s.alpha_torsion) == close(alpha)
        assert s.phi == close(phi) and (s.support, s.support_torsion) == close(support)
        assert (f.bending, f.axial, f.torsion) == close(beta)


@pytest.mark.parametrize("d, big, positive", [(67, 100, False), (66.9, 100, False), (67.1, 100, True)])
def test_support_of_the_shoulder_only_above_the_limit(d, big, positive):
    phi = step_factors(d / 1e3, big / 1e3, 2e-3, 295 * MPA).step.phi
    assert phi == (pytest.approx(1 / (4 * math.sqrt((big - d) / 4) + 2)) if positive else 0)


@pytest.mark.parametrize("kind, rm, bending, torsion", [
    ("feder yuvası", 500, 2.3053, 1.3910), ("feder yuvası", 600, 2.4707, 1.4836), ("feder yuvası", 800, 2.7561, 1.6434),
    ("feder yuvası", 1000, 3, 1.78),
    ("sıkı geçme", 250, 1.4876, 1), ("sıkı geçme", 500, 2.0041, 1.3027), ("sıkı geçme", 600, 2.1675, 1.4089),
    ("sıkı geçme", 800, 2.4530, 1.5944), ("sıkı geçme", 1000, 2.7, 1.755),
])
def test_factors_from_the_tensile_strength(kind, rm, bending, torsion):
    f = strength_factors(kind, rm * MPA)
    assert (f.bending, f.axial, f.torsion) == close((bending, bending, torsion)) and f.step is None


def test_factors_are_never_below_one():
    f = step_factors(0.030, 0.0305, 0.0002, 200 * MPA)
    s = f.step
    assert s.alpha_torsion / s.support_torsion < 1 and s.alpha_axial / s.support > 1
    assert f.torsion == 1 and f.bending == max(1, s.alpha_bending / s.support)
    assert strength_factors("feder yuvası", 30 * MPA).bending == 1


@pytest.mark.parametrize("text, kind", [
    ("kademe", "kademe"), (" KADEME ", "kademe"), ("Feder Yuvası", "feder yuvası"), ("FEDER YUVASI", "feder yuvası"),
    ("feder yuvasi", "feder yuvası"), ("SIKI GEÇME", "sıkı geçme"), ("siki gecme", "sıkı geçme"),
    ("sıkı-geçme", "sıkı geçme"), ("kademe geçişi", None), ("feder", None), ("", None),
])
def test_notch_names(text, kind):
    assert normalize_notch(text) == kind


# ------------------------------------------------------------------ kesitler

@pytest.mark.parametrize("ratio, expected", [
    (1, [(25.819, 59.374, 10.389), (4.3690, 11.937, 22.999), (7.9989, 13.486, 18.868), (23.817, 10.763, 14.266),
         (INF, 7.4579, 14.187), (INF, 7.4579, 14.187)]),
    (0, [(25.819, 59.374, 10.389), (4.2814, 11.937, 23.069), (7.4717, 13.486, 19.119), (10.088, 10.763, 14.603),
         (8.4408, 7.4579, 14.187), (7.2944, 7.4579, 14.375)]),
    (-1, [(25.819, 59.374, 10.389), (3.9927, 11.937, 23.547), (6.3060, 13.486, 20.097), (5.4933, 10.763, 17.605),
          (4.3177, 7.4579, 16.851), (3.7313, 7.4579, 17.723)]),
])
def test_sections(ratio, expected):
    a = analyze(rijitlik_oto(ratio))
    for section, values in zip(a.fres.sections, expected, strict=True):
        assert checked([section])[0] == close(values), section.section.name


def test_factor_fields():
    """Sonuçta otomatik kesitin üç faktörü, elle girilende None."""
    data = design("tasarim_rijitlik")
    data["fatigue"]["sections"][2]["beta_k"] = "auto"
    sections = analyze(data).fres.sections
    assert [s.factors is None for s in sections] == [True, True, False, True, True, True]
    f = sections[2].factors
    assert (f.bending, f.axial, f.torsion) == close((1.5740, 1.7132, 1.2644))


CASES = (SectionCase(1.0, 80.0, 150.0, -900.0), SectionCase(0.0, 20.0, 0.0, 300.0))
STEEL = FatigueMaterial(280 * MPA, 470 * MPA, 600 * MPA, 32 * MPA)


@pytest.mark.parametrize("beta", [1.0, 1.6, 2.4])
@pytest.mark.parametrize("ratio", [1, 0, -1, 0.3])
def test_equal_factors_match_a_given_beta(beta, ratio):
    cases = (*CASES, SectionCase(ratio, 35.0, 150.0 * ratio, 100.0)) if ratio not in (0, 1) else CASES
    same = NotchFactors(beta, beta, beta)
    given, computed = (evaluate_cases(cases, 0.030, b, 0.9, STEEL, 335 * MPA, ratio) for b in (beta, same))
    assert computed.safety_fatigue == pytest.approx(given.safety_fatigue, rel=1e-12)
    assert computed.notch_amplitude == pytest.approx(beta * given.sigma_amplitude, rel=1e-12)
    assert (computed.sigma_mean, computed.sigma_amplitude, computed.smith, computed.safety_yield) == \
        (given.sigma_mean, given.sigma_amplitude, given.smith, given.safety_yield)
    a, b = (required_diameter(cases, v, 0.9, STEEL, 335 * MPA, 2, ratio) for v in (beta, same))
    assert a == pytest.approx(b, rel=1e-9)


@pytest.mark.parametrize("ratio", [0, -1])
def test_each_factor_acts_on_its_own_stress(ratio):
    """σ_vg,k = √((βk_e·σ_eg + βk_ç·σ_çg)² + 3·(βk_b·τ_bg)²), gerilmelerin kendisinden."""
    st = evaluate_cases(CASES if ratio == 0 else (*CASES, SectionCase(-1.0, 60.0, -150.0, 1500.0)), 0.030,
                        NotchFactors(1.7, 2.1, 1.3), 0.9, STEEL, 335 * MPA, ratio)
    n = (-900 - 300) / 2 if ratio == 0 else (-900 - 1500) / 2
    area, w = math.pi * 0.030**2 / 4, math.pi * 0.030**3 / 32
    expected = math.hypot(1.7 * 80 / w + 2.1 * abs(n) / area, 1.3 * math.sqrt(3) * 150 / (2 * w) * (1 - ratio) / 2)
    assert st.axial_amplitude == close(abs(n) / area) and st.notch_amplitude == close(expected)
    assert st.safety_fatigue == close(st.smith * st.b0.value * 0.9 / expected)


# ------------------------------------------------------------------ girdi

def changed_section(index, data=None, **fields):
    data = data or rijitlik_oto()
    section = data["fatigue"]["sections"][index]
    section.update(fields)
    return data


def without_fillet(x):
    data = rijitlik_oto()
    data["cad"]["fillets"] = [f for f in data["cad"]["fillets"] if f["x_mm"] != x]
    return data


def without_cad():
    data = rijitlik_oto()
    del data["cad"]
    return data


@pytest.mark.parametrize("make, messages", [
    (lambda: changed_section(0, alpha_k=2, eta_k=0.8), ["'Kademe 1'", "ya beta_k ya da alpha_k ile eta_k"]),
    (lambda: changed_section(0, eta_k=0.8), ["ya beta_k ya da alpha_k ile eta_k"]),
    (lambda: changed_section(1, notch="kama"), ["'Feder yuvası'", r"sections\[2\].notch", "kademe, feder yuvası, sıkı geçme ya da kamalı mil"]),
    (lambda: changed_section(1, notch=5), ["kademe, feder yuvası, sıkı geçme ya da kamalı mil"]),
    (lambda: changed_section(1, notch="kademe"), ["x = 100 mm'de kademe geçişi yok", "15, 120, 185, 215"]),
    (lambda: without_fillet(120), ["'Kademe 2'", "x = 120 mm", "'cad.fillets'", "“Yuvarlatma ve rapor” sekmesi"]),
    (without_cad, ["'Kademe 1'", "x = 15 mm", "'cad.fillets'", "“Yuvarlatma ve rapor” sekmesi"]),
    (lambda: changed_section(0, beta_k="otomatik"), [r"sections\[1\].beta_k", "bir sayı ya da auto olmalı"]),
])
def test_input_errors(make, messages):
    data = make()
    for message in messages:
        with pytest.raises(InputError, match=message):
            parse_input(data)


def test_free_notch_text_and_missing_fillets_are_fine_with_a_given_beta():
    data = design("tasarim_rijitlik")
    data["fatigue"]["sections"][1]["notch"] = "özel çentik"
    del data["cad"]
    assert analyze(data).fres.sections[1].section.notch == "özel çentik"


def test_notch_spelling_does_not_matter():
    data = changed_section(0, notch="KADEME", beta_k="Auto")
    changed_section(1, data, notch="feder yuvasi")
    sections = analyze(data).fres.sections
    assert [s.section.notch for s in sections[:2]] == ["kademe", "feder yuvası"]
    assert checked(sections) == checked(analyze(rijitlik_oto()).fres.sections)


# ------------------------------------------------------------------ uyarı ve notlar

def notices_with(a, fragment):
    return [n for n in a.notices() if fragment in n.text]


def test_range_warnings():
    """r/t < 0,03 ve d/D > 0,98 uyarı verir; değer yine kullanılır. Sınırın kendisi uyarı almaz."""
    data = rijitlik_oto()
    data["fatigue"]["steps"][1]["diameter_mm"] = 45       # t = 10, r = 0,29 → r/t = 0,029
    data["cad"]["fillets"][0]["r_mm"] = 0.29
    a = analyze(data)
    low, = notices_with(a, "αk formülünün geçerli olduğu aralığın dışında")
    assert low.kind == "UYARI" and "Kademe 1: r/t = 0,0290 < 0,03" in low.text
    s = a.fres.sections[0].factors.step
    assert s.r / s.t == close(0.029) and a.fres.sections[0].factors.bending > 1
    data["cad"]["fillets"][0]["r_mm"] = 0.3
    assert notices_with(analyze(data), "αk formülünün") == []

    data = rijitlik_oto()
    data["fatigue"]["steps"][4]["diameter_mm"] = 24.6      # d/D = 0,984
    data["cad"]["fillets"][3]["r_mm"] = 0.1
    high, = notices_with(analyze(data), "αk formülünün geçerli olduğu aralığın dışında")
    assert high.kind == "UYARI" and "Kademe 4: d/D = 0,9840 > 0,98" in high.text
    data["fatigue"]["steps"][4]["diameter_mm"] = 24.5      # tam 0,98
    assert notices_with(analyze(data), "αk formülünün") == []


def test_table_value_note_is_skipped_for_automatic_steps():
    """'βk≈1,5 tablo değeri …' notu yalnız βk'si elle girilen geçişte kalır; yarıçap aralığı uyarısı kalır."""
    manual = [n.text[:9] for n in notices_with(analyze(design("tasarim_rijitlik")), "βk≈1,5")]
    assert len(manual) == 4
    assert notices_with(analyze(rijitlik_oto()), "βk≈1,5") == []
    data = rijitlik_oto()
    changed_section(2, data, beta_k=1.5)
    data["cad"]["fillets"][0]["r_mm"] = 1
    a = analyze(data)
    assert [n.text[:9] for n in notices_with(a, "βk≈1,5")] == ["x=120 mm:"]
    assert len(notices_with(a, "d/20–d/10 aralığının")) == 1


# ------------------------------------------------------------------ rapor, tablo, grafik, PDF

def test_report_steps():
    text = "\n".join(lines_of(print_fatigue_report, *(lambda a: (a.inp, a.fres))(analyze(rijitlik_oto(-1)))))
    for part in ("D = 30 mm, r = 1,25 mm, t = (D − d)/2 = (30 − 25)/2 = 2,5 mm", "= 1,984", "= 1,488",
                 "d/D = 25/30 = 0,833 > 0,67 → φ = 1/(4·√(t/r) + 2) = 1/(4·√(2,5/1,25) + 2) = 0,1306", "1/mm",
                 "n_e = 1 + √G'_e·10^−(0,33 + Re/712)", "βk_e = αk_e/n_e = 1,984/1,260 = 1,575",
                 "βk_b = αk_b/n_b = 1,488/1,173 = 1,268", "βk_e = 3·(Rm/1000)^0,38 = 3·(500,0/1000)^0,38 = 2,305",
                 "βk_b = 0,56·βk_e + 0,1 = 0,56·2,305 + 0,1 = 1,391", "σ_vg,k = √((βk_e·σ_eg)² + 3·(βk_b·τ_bg)²)",
                 "S_yorulma = σ_ed'·b0·b1/σ_vg,k", AUTO_NOTE):
        assert part in text, part
    assert "αk_ç" not in text and "βk_ç" not in text          # eksenel kuvvet yok


@pytest.mark.parametrize("ratio, axial", [(1, False), (0, True), (-1, True)])
def test_axial_factor_is_shown_only_with_an_axial_amplitude(ratio, axial):
    data = automatic(at_ratio(design("helis"), ratio))
    a = analyze(data)
    lines = lines_of(print_fatigue_report, a.inp, a.fres)
    assert any("αk_ç" in line for line in lines) == axial and any("+ βk_ç·σ_çg" in line for line in lines) == axial
    blocks = "\n".join(lines).split("■ ")[1:]
    for block, section in zip(blocks, a.fres.sections, strict=True):
        amplitude = any(s.stress is not None and s.stress.axial_amplitude > 0 for s in section.sides)
        assert ("βk_ç" in block) == amplitude, section.section.name


@pytest.mark.parametrize("name", ["tasarim_rijitlik", "helis"])
@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_report_arithmetic(name, ratio):
    a = analyze(automatic(at_ratio(design(name), ratio)))
    count, wrong = check_lines([with_powers(line) for line in lines_of(print_fatigue_report, a.inp, a.fres)])
    assert wrong == [] and count >= 90


def test_power_conversion_finds_wrong_lines():
    for line, valid in (("n = 1 + √1,9341·10^−(0,33 + 295,0/712) = 1,251", True),
                        ("n = 1 + √1,9341·10^−(0,33 + 335,0/712) = 1,251", False),
                        ("β = 3·(500,0/1000)^0,38 = 2,305", True), ("β = 3·(500,0/1000)^0,43 = 2,305", False)):
        count, wrong = check_lines([with_powers(line)])
        assert count == 1 and (wrong == []) == valid, line


def test_clipped_factor_is_explained():
    data = rijitlik_oto()
    data["material"]["yield_strength_mpa"] = 200
    data["fatigue"]["steps"][4]["diameter_mm"] = 24.6
    data["cad"]["fillets"][3]["r_mm"] = 0.19
    a = analyze(data)
    f = a.fres.sections[4].factors
    assert f.torsion == 1 and f.step.alpha_torsion / f.step.support_torsion < 1
    line, = (line for line in lines_of(print_fatigue_report, a.inp, a.fres) if "→ 1 alınır" in line)
    assert "βk_b = αk_b/n_b" in line


def test_summary_cells():
    a = analyze(rijitlik_oto(0))
    assert [row[3] for row in section_rows(a.fres)] == ["1,57/1,27", "2,31/1,39", "1,57/1,26", "1,65/1,33", "1,46/1,20",
                                                        "2,31/1,39"]
    header, units, *rows = lines_of(print_summary_table, a.fres)
    assert len({row.index("UYGUN") for row in rows}) == 1 and header.index("Durum") == rows[0].index("UYGUN")
    assert all(cell in row for cell, row in zip(("1,57/1,27", "2,31/1,39", "1,57/1,26"), rows))


@pytest.mark.parametrize("ratio", [0, -1])
def test_smith_bars(ratio):
    """Çubuğun yarı boyu σ_vg,k/(b0·b1)."""
    a = analyze(rijitlik_oto(ratio))
    _, zoom = build_smith_figure(a.inp, a.fres)
    assert "σ_vg,k/(b0·b1)" in zoom.get_title(loc="left")
    bars = sorted((line.get_ydata()[1] - line.get_ydata()[0]) / 2 for line in zoom.lines
                  if line.get_linewidth() == 2.2)
    b1 = a.fres.b1.value
    expected = []
    for s in a.fres.sections:
        st, f = s.governing.stress, s.factors
        torsion = math.sqrt(3) * f.torsion * st.sigma_torsion / math.sqrt(3) * (1 - ratio) / 2
        expected.append(math.hypot(f.bending * st.sigma_bending, torsion) / 1e6 / (st.b0.value * b1))
    assert bars == close(sorted(expected))


def test_smith_title_stays_with_given_factors():
    a = analyze(design("tasarim_rijitlik"))
    assert "βk·σ_vg/(b0·b1)" in build_smith_figure(a.inp, a.fres)[1].get_title(loc="left")


FIXED = "Yuvarlatma yarıçapı βk'yi otomatik değiştirmez."


def test_pdf_inputs_assumptions_and_sources(tmp_path):
    fitz = pytest.importorskip("pymupdf")

    def text(data):
        with fitz.open(write_pdf(analyze(data), [], tmp_path / "rapor.pdf")) as doc:
            return " ".join(" ".join(page.get_text() for page in doc).split())
    auto = text(rijitlik_oto())
    assert "Kademe 1 15 kademe otomatik – –" in auto and "1,57/1,27" in auto
    assert "DIN 743-2" in auto[auto.index("G. Kaynaklar"):] and FIXED not in auto
    assert "Gerekli çap aranırken bu değerler değişmez" in auto
    manual = text(design("tasarim_rijitlik"))
    assert FIXED in manual and "DIN 743" not in manual
    mixed = design("tasarim_rijitlik")
    mixed["fatigue"]["sections"][1]["beta_k"] = "auto"       # kademe değil: yarıçapla ilgili varsayım kalır
    mixed = text(mixed)
    assert FIXED in mixed and "DIN 743-2" in mixed[mixed.index("G. Kaynaklar"):]


# ------------------------------------------------------------------ form

def test_form_round_trip():
    data = rijitlik_oto(0)
    form = assert_round_trip(data)
    assert {row["beta_k"] for row in form["sections"]} == {"otomatik"}


@pytest.mark.parametrize("text", ["otomatik", "Otomatik", " OTOMATİK ", "OTOMATIK", "auto", "AUTO"])
def test_form_accepts_the_word(text):
    form = form_from_data(design("tasarim_rijitlik"))
    form["sections"][1]["beta_k"] = text
    assert form_to_data(form)["fatigue"]["sections"][1]["beta_k"] == "auto"


def test_form_reports_other_words_and_double_input():
    form = form_from_data(design("tasarim_rijitlik"))
    form["sections"][1]["beta_k"] = "oto"
    with pytest.raises(InputError, match="Kritik kesitler, 2. satır, βk: “oto” bir sayı değil"):
        form_to_data(form)
    form["sections"][1] |= {"beta_k": "otomatik", "alpha_k": "2", "eta_k": "0,8"}
    with pytest.raises(InputError, match="ya beta_k ya da alpha_k ile eta_k"):
        parse_input(form_to_data(form))

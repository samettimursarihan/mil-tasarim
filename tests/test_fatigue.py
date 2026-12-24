import copy
import math
from pathlib import Path

import pytest
import yaml

from shaft_sizing.calculations import analyze_shaft
from shaft_sizing.fatigue import (
    STATUS_FAIL,
    STATUS_OK,
    STATUS_UNLOADED,
    analyze_fatigue,
    beta_from_alpha_eta,
    fatigue_safety,
    pre_diameter,
    smith_limit,
    zero_if_negligible,
)
from shaft_sizing.fatigue_report import print_fatigue_report
from shaft_sizing.fatigue_tables import normalize_surface, size_factor, surface_factor
from shaft_sizing.input_loader import load_input, parse_input

REL = 1e-3  # %0,1
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def stepped_data():
    with (EXAMPLES / "kademeli.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def run(data):
    inp = parse_input(data)
    res = analyze_shaft(inp)
    return inp, res, analyze_fatigue(inp, res)


def section_at(fres, x_mm):
    found = [s for s in fres.sections if math.isclose(s.section.x * 1e3, x_mm, abs_tol=1e-9)]
    assert len(found) == 1
    return found[0]


def report_text(inp, fres):
    lines = []
    print_fatigue_report(inp, fres, out=lines.append)
    return "\n".join(lines)


@pytest.fixture(scope="module")
def stepped():
    inp = load_input(EXAMPLES / "kademeli.yaml")
    res = analyze_shaft(inp)
    return inp, res, analyze_fatigue(inp, res)


# ------------------------------------------------------------------ referans değerler

def test_pre_diameter(stepped):
    _, _, fres = stepped
    assert fres.pre_diameter * 1e3 == pytest.approx(21.07, rel=REL)


@pytest.mark.parametrize(
    "x_mm, beta_k, s_fatigue, s_yield, d_required",
    [
        (15, 1.5, 27.11, 59.37, 10.22),
        (100, 1.6, 6.295, 11.94, 20.39),
        (120, 1.5, 8.393, 13.49, 18.58),
        (185, 1.5, 26.27, 10.76, 14.27),
        (215, 1.5, None, 7.458, 14.19),   # None: yorulma yok
    ],
)
def test_section_table(stepped, x_mm, beta_k, s_fatigue, s_yield, d_required):
    _, _, fres = stepped
    sec = section_at(fres, x_mm)
    st = sec.governing.stress
    assert sec.section.beta_k == pytest.approx(beta_k, rel=REL)
    if s_fatigue is None:
        assert sec.governing.moment == 0.0
        assert math.isinf(st.safety_fatigue)
    else:
        assert st.safety_fatigue == pytest.approx(s_fatigue, rel=REL)
    assert st.safety_yield == pytest.approx(s_yield, rel=REL)
    assert sec.required_diameter * 1e3 == pytest.approx(d_required, rel=REL)
    assert sec.status == STATUS_OK


def test_x100_intermediate_values(stepped):
    _, _, fres = stepped
    sec = section_at(fres, 100)
    assert sec.governing.side == 1      # tork sıçraması: elverişsiz taraf x⁺
    st = sec.governing.stress
    assert st.sigma_bending / 1e6 == pytest.approx(19.17, rel=REL)
    assert st.sigma_mean / 1e6 == pytest.approx(15.60, rel=REL)
    assert st.smith / 1e6 == pytest.approx(235.73, rel=REL)
    assert st.b0.value == pytest.approx(0.90, rel=REL)
    assert fres.b1.value == pytest.approx(0.91, rel=REL)


def test_yorulma_yok_in_report(stepped):
    inp, _, fres = stepped
    text = report_text(inp, fres)
    assert "yorulma yok" in text


def test_constant_torsion_note_follows_the_result(stepped):
    inp, _, fres = stepped
    lines = report_text(inp, fres).splitlines()
    assert lines[-2:] == ["GENEL SONUÇ: UYGUN", (
        "Not: Burulma sabit kabul edilir. Sık ters dönen ya da dur-kalk çalışan millerde gerçek emniyet "
        "hesaplanandan düşüktür.")]


@pytest.mark.parametrize("sigma_mean, expected", [(0, 240.0), (200, 185.31), (300, 110.0)])
def test_smith_limit(sigma_mean, expected):
    assert smith_limit(sigma_mean * 1e6, 240e6, 410e6) / 1e6 == pytest.approx(expected, rel=REL)


def test_pre_diameter_formula():
    assert pre_diameter(47.746, 26e6) * 1e3 == pytest.approx(21.07, rel=REL)


# ------------------------------------------------------------------ βk = 1 + ηk(αk − 1)

def test_beta_from_alpha_eta():
    assert beta_from_alpha_eta(2.2, 0.5) == pytest.approx(1.6, rel=REL)


def test_alpha_eta_input_gives_same_result(stepped):
    _, _, fres_beta = stepped
    data = stepped_data()
    sec = data["fatigue"]["sections"][1]
    del sec["beta_k"]
    sec["alpha_k"], sec["eta_k"] = 2.2, 0.5
    _, _, fres = run(data)
    a, b = section_at(fres, 100), section_at(fres_beta, 100)
    assert a.section.beta_k == pytest.approx(1.6, rel=REL)
    assert a.section.alpha_k == 2.2 and a.section.eta_k == 0.5
    assert a.governing.stress.safety_fatigue == pytest.approx(b.governing.stress.safety_fatigue, rel=REL)
    assert a.required_diameter == pytest.approx(b.required_diameter, rel=REL)


# ------------------------------------------------------------------ sıfır toleransı ve yüksüz kesit

def test_zero_if_negligible():
    assert zero_if_negligible(0.9e-9 * 50.0, 50.0) == 0.0
    assert zero_if_negligible(-0.9e-9 * 50.0, 50.0) == 0.0
    assert zero_if_negligible(1.1e-9 * 50.0, 50.0) == pytest.approx(1.1e-9 * 50.0)


def test_numerical_zero_moment_at_bearing():
    # x = 200 (B yatağı): M sayısal olarak ~1e-15 olabilir → tam 0 sayılmalı; T ≠ 0
    data = stepped_data()
    data["fatigue"]["sections"].append({"name": "Yatak B", "x_mm": 200, "notch": "yok", "beta_k": 1.0})
    _, _, fres = run(data)
    sec = section_at(fres, 200)
    assert sec.governing.moment == 0.0
    assert math.isinf(sec.governing.stress.safety_fatigue)
    assert sec.status == STATUS_OK


def test_unloaded_section():
    # x = 270 (kaplinin sağı) ve x = −5 (A yatağının solu): M = 0, T = 0
    data = stepped_data()
    data["fatigue"]["sections"] += [
        {"name": "Uç sağ", "x_mm": 270, "notch": "yok", "beta_k": 1.0},
        {"name": "Uç sol", "x_mm": -5, "notch": "yok", "beta_k": 1.0},
    ]
    inp, _, fres = run(data)
    for x in (270, -5):
        sec = section_at(fres, x)
        assert sec.status == STATUS_UNLOADED
        assert sec.required_diameter is None
        assert sec.governing.stress is None
    assert fres.overall_status == STATUS_OK
    text = report_text(inp, fres)
    assert "YÜKSÜZ" in text
    assert "gerekli çap aranmadı" in text


# ------------------------------------------------------------------ kapsam uyarısı

def test_stepped_example_has_no_coverage_warning(stepped):
    inp, _, fres = stepped
    assert fres.coverage_warnings == ()
    assert fres.overall_status == "UYGUN"
    assert "KAPSAM UYARISI" not in report_text(inp, fres)


def test_missing_x100_gives_coverage_warning():
    data = stepped_data()
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != 100]
    inp, _, fres = run(data)
    text = " ".join(fres.coverage_warnings)
    assert "1. aşamada bulunan kritik kesit" in text
    assert "M_max kesiti" in text
    assert fres.overall_status == "UYGUN (eksik kesit var)"
    report = report_text(inp, fres)
    assert "KAPSAM UYARISI" in report
    assert "GENEL SONUÇ: UYGUN (eksik kesit var)" in report


def test_missing_step_transition_gives_coverage_warning():
    data = stepped_data()
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != 185]
    _, _, fres = run(data)
    assert len(fres.coverage_warnings) == 1
    assert "Kademe geçişi (x = 185,0 mm" in fres.coverage_warnings[0]
    assert fres.overall_status == "UYGUN (eksik kesit var)"


# ------------------------------------------------------------------ yetersiz kesitler

def test_fatigue_safety_nonpositive_smith_is_zero():
    assert fatigue_safety(-1.0, 0.9, 0.91, 1.5, 10e6) == 0.0
    assert fatigue_safety(0.0, 0.9, 0.91, 1.5, 10e6) == 0.0
    assert math.isinf(fatigue_safety(100e6, 0.9, 0.91, 1.5, 0.0))


def test_smith_nonpositive_section_is_insufficient():
    # 185–215 kademesi Ø8: σ_vm ≈ 822 MPa > σ_eAk → σ_ed' < 0 → YETERSİZ
    data = stepped_data()
    data["fatigue"]["steps"][3]["diameter_mm"] = 8
    _, _, fres = run(data)
    sec = section_at(fres, 185)
    assert sec.governing.stress.smith <= 0
    assert sec.governing.stress.safety_fatigue == 0.0
    assert sec.status == STATUS_FAIL
    assert fres.overall_status == STATUS_FAIL
    assert any("Smith sınırı" in w for w in fres.table_warnings)
    assert any("b0 tablosu" in w for w in fres.table_warnings)   # Ø8 < 10 mm


def test_insufficient_with_missing_section():
    data = stepped_data()
    data["fatigue"]["steps"][4]["diameter_mm"] = 12   # x = 215: S_akma ≈ 1,2 < 2
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != 100]
    _, _, fres = run(data)
    assert section_at(fres, 215).status == STATUS_FAIL
    assert fres.overall_status == "YETERSİZ (eksik kesit var)"


# ------------------------------------------------------------------ tablolar

def test_size_factor_interpolation():
    assert size_factor(0.025).value == pytest.approx(0.925, rel=REL)
    assert not size_factor(0.025).out_of_range
    assert size_factor(0.050).value == pytest.approx(0.825, rel=REL)
    low, high = size_factor(0.005), size_factor(0.200)
    assert low.value == 1.0 and low.out_of_range
    assert high.value == 0.75 and high.out_of_range


def test_surface_factor_interpolation():
    assert surface_factor("ince_talas", 500e6).value == pytest.approx(0.91, rel=REL)
    assert surface_factor("ince_talas", 550e6).value == pytest.approx(0.905, rel=REL)
    assert surface_factor("tufalli", 900e6).value == pytest.approx(0.47, rel=REL)
    out = surface_factor("kaba_talas", 1200e6)
    assert out.value == 0.78 and out.out_of_range


@pytest.mark.parametrize("name, key", [
    ("ince talaş", "ince_talas"), ("İnce Talaş", "ince_talas"), ("ince_talas", "ince_talas"),
    ("çok ince parlatılmış", "cok_ince_parlatilmis"), ("tufallı", "tufalli"), ("bilinmeyen", None),
])
def test_normalize_surface(name, key):
    assert normalize_surface(name) == key


# ------------------------------------------------------------------ 1. aşama uyumluluğu

def test_stage1_example_has_no_fatigue_block():
    inp = load_input(EXAMPLES / "ornek.yaml")
    assert inp.fatigue is None


def test_stage1_values_unchanged_by_fatigue_block():
    data = stepped_data()
    plain = copy.deepcopy(data)
    del plain["fatigue"]
    r1 = analyze_shaft(parse_input(plain))
    r2 = analyze_shaft(parse_input(data))
    assert r1.min_diameter == r2.min_diameter
    assert r1.max_moment == r2.max_moment

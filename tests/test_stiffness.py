"""5. aşama: sehim, eğim, kritik devirler, burulma. Beklenen değerler %0,1 bağıl toleransla.

`design` varsayılan hesaptır (kayma etkisi açık); `simple` aynı tasarımın basit kiriş teorisiyle sonucudur.
"""
import copy
import math

import numpy as np
import pytest
import yaml

from shaft_sizing.__main__ import main
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import ShaftStep
from shaft_sizing.pipeline import Analysis
from shaft_sizing.stiffness import (
    RPM,
    analyze_stiffness,
    build_beam,
    combine_overall,
    mark_not_computed,
    natural_frequencies,
    peaks,
    poisson_ratio,
    shear_coefficient,
    solve_deflection,
)
from shaft_sizing.stiffness_plotting import build_deflection_figure, exaggeration
from shaft_sizing.stiffness_report import print_stiffness_report
from tests.test_selection import EXAMPLES

REL = 1e-3
E, G, RHO = 210e9, 81e9, 7850.0
RESONANCE, HIGHER, TWIST = "rezonanstan geçer", "daha yüksek modlar kontrol edilmedi", "Burulma:"


def example(name="tasarim_rijitlik"):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def analyze(data=None, **changes):
    data = copy.deepcopy(data or example())
    data.update(changes)
    return Analysis(parse_input(data)).run()


def texts(r):
    return [n.text for n in r.notices]


def without_shear(data=None):
    data = copy.deepcopy(data or example())
    data["stiffness"]["shear_deformation"] = False
    return data


@pytest.fixture(scope="module")
def design():
    return analyze()


@pytest.fixture(scope="module")
def simple():
    return analyze(without_shear())


# ------------------------------------------------------------------ örnek tasarım

def test_example_is_cad_example_plus_stiffness():
    data = example()
    data.pop("stiffness")
    assert data == example("tasarim_cad")


def test_deflection(simple):
    r = simple.stiff
    assert r.y_gear * 1e6 == pytest.approx(17.98, rel=REL)
    assert r.y_coupling * 1e6 == pytest.approx(-14.93, rel=REL)
    assert r.y_right.value * 1e6 == pytest.approx(-22.40, rel=REL)
    assert r.y_right.x == pytest.approx(0.290) and r.y_max == r.y_right
    assert r.y_span.value * 1e6 == pytest.approx(18.03, rel=REL)
    assert r.y_span.x * 1e3 == pytest.approx(96, abs=0.5)
    assert r.deflection_limit == pytest.approx(100e-6)


def test_slope(simple):
    r = simple.stiff
    assert r.slope_a == pytest.approx(2.879e-4, rel=REL)
    assert r.slope_b == pytest.approx(-2.489e-4, rel=REL)
    assert r.slope_max.value == r.slope_a and r.slope_max.x == 0


def test_critical_speeds(simple):
    first, second, third = simple.stiff.critical
    assert first.speed == pytest.approx(29729, rel=REL)
    assert first.ratio == pytest.approx(0.0336, rel=2e-3)      # verilen değer üç haneli
    assert second.speed == pytest.approx(56217, rel=REL)
    assert third.speed > second.speed
    assert simple.stiff.hand_speed == pytest.approx(50759, rel=REL)


REFERENCE = {       # sehim µm, konum mm, eğim 10⁻⁴ rad, devir d/dk
    "design": {"y_gear": 18.965, "y_coupling": -14.985, "y_span": 18.983, "x_span": 97.57, "y_right": -22.478,
               "slope_a": 2.8701, "slope_b": -2.4975, "critical": (29181, 53748, 352583), "hand": 49428},
    "simple": {"y_gear": 17.984, "y_coupling": -14.933, "y_span": 18.031, "x_span": 96.02, "y_right": -22.400,
               "slope_a": 2.8787, "slope_b": -2.4889, "critical": (29729, 56217, 398260), "hand": 50759},
}


@pytest.mark.parametrize("name", REFERENCE)
def test_reference_table(name, request):
    r, expected = request.getfixturevalue(name).stiff, REFERENCE[name]
    values = {"y_gear": r.y_gear * 1e6, "y_coupling": r.y_coupling * 1e6, "y_span": r.y_span.value * 1e6,
              "x_span": r.y_span.x * 1e3, "y_right": r.y_right.value * 1e6, "slope_a": r.slope_a * 1e4,
              "slope_b": r.slope_b * 1e4, "critical": tuple(c.speed for c in r.critical), "hand": r.hand_speed}
    for key, value in expected.items():
        assert values[key] == pytest.approx(value, rel=REL), key


def test_simple_beam_is_kept_for_comparison(design, simple):
    kept, r = design.stiff.simple, simple.stiff
    assert (kept.y_gear, kept.y_max, kept.first_speed) == (r.y_gear, r.y_max, r.critical[0].speed)
    assert r.simple is None


def test_massless_shaft_and_gear_only():
    steps = parse_input(example()).fatigue.steps
    both = build_beam(steps, (0, 0.2), [], E, 0.0, [(0.1, 2.0), (0.26, 1.5)])
    assert natural_frequencies(both)[0] * RPM == pytest.approx(32182, rel=REL)
    gear = build_beam(steps, (0, 0.2), [], E, 0.0, [(0.1, 2.0)])
    frequencies = natural_frequencies(gear)
    assert frequencies[0] * RPM == pytest.approx(50759, rel=REL)
    assert frequencies[1:] == [math.inf, math.inf]


def test_twist(design):
    r = design.stiff
    assert r.angle == pytest.approx(2.023e-3, rel=REL)
    assert r.twist_mean == pytest.approx(0.01264, rel=REL)
    assert r.twist_worst.rate == pytest.approx(0.02563, rel=REL)
    assert r.twist_worst.diameter == pytest.approx(0.022)
    assert r.twist_diameter * 1e3 == pytest.approx(33.10, rel=REL)


def test_overall_ok_with_only_twist_warning(design):
    assert design.overall == "UYGUN" and design.stiff.status == "UYGUN" and design.stiff.reasons == ()
    assert texts(design.stiff) == [
        "Burulma: ortalama 0,0126, en büyük 0,0256 rad/m (Ø22 kademesi); önerilen sınır 0,005 rad/m."]
    assert design.stiff.notices[0] in design.notices()


# ------------------------------------------------------------------ kitap formülleri

def uniform(length, load_x, mass, g_modulus=None):
    d, force = 0.030, 1000.0
    beam = build_beam((ShaftStep(0, length, d),), (0, 0.2), [load_x], E, 0.0, [(load_x, mass)], g_modulus=g_modulus)
    y, slope = solve_deflection(beam, [(load_x, force)])
    return beam, y, slope, E * math.pi * d ** 4 / 64


def test_uniform_shaft_load_at_60():
    beam, y, slope, ei = uniform(0.2, 0.06, 2.0)
    value = y[beam.node(0.06)]
    assert value * 1e6 == pytest.approx(14.08, rel=REL)
    assert value == pytest.approx(1000 * 0.06**2 * 0.14**2 / (3 * ei * 0.2), rel=1e-6)
    # En büyük sehim yükün altında değil: x = l − √((l² − a²)/3)
    peak, _ = peaks(beam, y, slope, 0, 0.2)
    assert peak.x == pytest.approx(0.2 - math.sqrt((0.2**2 - 0.06**2) / 3), rel=1e-6)
    assert peak.value > value


def test_uniform_shaft_overhung_load():
    beam, y, _, ei = uniform(0.3, 0.3, 2.0)
    assert y[-1] * 1e6 == pytest.approx(119.8, rel=REL)
    assert y[-1] == pytest.approx(1000 * 0.1**2 * 0.3 / (3 * ei), rel=1e-6)
    assert natural_frequencies(beam)[0] * RPM == pytest.approx(19512, rel=REL)


def test_uniform_shaft_own_mass():
    beam = build_beam((ShaftStep(0, 0.2, 0.030),), (0, 0.2), [], E, RHO, [])
    first, second, third = (w * RPM for w in natural_frequencies(beam))
    assert first == pytest.approx(91400, rel=REL)
    assert second == pytest.approx(365601, rel=REL)
    assert third == pytest.approx(9 * 91400, rel=REL)


def test_shear_adds_the_formula_term():
    """Sehim = F·a²b²/(3EIl) + F·ab/(κGAl)."""
    nu = poisson_ratio(E, G)
    assert (nu, shear_coefficient(nu)) == pytest.approx((0.29630, 0.88608), abs=5e-6)
    beam, y, _, ei = uniform(0.2, 0.06, 2.0, G)
    shear = 1000 * 0.06 * 0.14 / (shear_coefficient(nu) * G * math.pi * 0.030**2 / 4 * 0.2)
    value = y[beam.node(0.06)]
    assert value * 1e6 == pytest.approx(14.912, rel=REL)
    assert value == pytest.approx(1000 * 0.06**2 * 0.14**2 / (3 * ei * 0.2) + shear, rel=1e-6)
    beam, y, _, _ = uniform(0.3, 0.3, 2.0, G)
    assert y[-1] * 1e6 == pytest.approx(122.72, rel=REL)
    assert natural_frequencies(beam)[0] * RPM == pytest.approx(19275, rel=REL)
    beam = build_beam((ShaftStep(0, 0.2, 0.030),), (0, 0.2), [], E, RHO, [], g_modulus=G)
    assert [w * RPM for w in natural_frequencies(beam)] == pytest.approx([89030, 332295, 680998], rel=REL)


@pytest.mark.parametrize("ratio, simple, shear, solid, simple_speed, shear_speed, solid_speed", [
    (3, 1.819, 2.262, 2.244, 149039, 133716, 134230),
    (4, 4.311, 4.903, 4.879, 95235, 89309, 89519),
    (6, 14.551, 15.438, 15.402, 50167, 48699, 48753),
    (10, 67.367, 68.846, 68.784, 21936, 21697, 21706),
])
def test_against_3d_elasticity(ratio, simple, shear, solid, simple_speed, shear_speed, solid_speed):
    """Düz Ø30 mil, l = ratio·d, ortada 1000 N ve 2 kg. solid: ayrı yapılmış 3B elastisite çözümü."""
    length, results = ratio * 0.030, []
    for g_modulus in (None, G):
        beam = build_beam((ShaftStep(-0.015, length + 0.015, 0.030),), (0, length), [length / 2], E, RHO,
                          [(length / 2, 2.0)], g_modulus=g_modulus)
        y, _ = solve_deflection(beam, [(length / 2, 1000.0)])
        results.append((y[beam.node(length / 2)] * 1e6, natural_frequencies(beam)[0] * RPM))
    assert results[0] == pytest.approx((simple, simple_speed), rel=REL)
    assert results[1] == pytest.approx((shear, shear_speed), rel=REL)
    assert results[1][0] == pytest.approx(solid, rel=0.01) and results[1][1] == pytest.approx(solid_speed, rel=0.005)


def test_half_element_size_changes_little(design):
    inp, res = design.inp, design.res
    size = float(np.diff(design.stiff.beam.x).max())
    fine = analyze_stiffness(inp, res, max_length=size / 2)
    assert len(fine.beam.x) > 1.8 * len(design.stiff.beam.x)

    def values(r):
        return [r.y_gear, r.y_coupling, r.y_span.value, r.y_right.value, r.slope_a, r.slope_b,
                *(c.speed for c in r.critical)]
    assert values(fine) == pytest.approx(values(design.stiff), rel=1e-4)


# ------------------------------------------------------------------ kararlar

def test_50_kw_fails_with_place_and_amount():
    a = analyze(power_kw=50)
    r = a.stiff
    assert not r.deflection_ok and not r.slope_ok and r.speed_ok
    assert r.status == "YETERSİZ" and a.overall.startswith("YETERSİZ")
    text = "\n".join(r.reasons)
    assert "B yatağının sağında sehim 0,2248 mm (sağ uç, x = 290,0 mm), sınır 0,1 mm; sınırın 2,25 katı" in text
    assert "yataklar arasında sehim 0,1898 mm" in text
    assert "A yatağında eğim 2,870·10⁻³ rad, sınır 0,001 rad; sınırın 2,87 katı" in text
    assert "B yatağında eğim 2,498·10⁻³ rad, sınır 0,001 rad; sınırın 2,50 katı" in text


def test_50_kw_without_shear():
    text = "\n".join(analyze(without_shear(), power_kw=50).stiff.reasons)
    assert "B yatağının sağında sehim 0,2240 mm (sağ uç, x = 290,0 mm), sınır 0,1 mm; sınırın 2,24 katı" in text
    assert "yataklar arasında sehim 0,1803 mm" in text
    assert "A yatağında eğim 2,879·10⁻³ rad, sınır 0,001 rad; sınırın 2,88 katı" in text
    assert "B yatağında eğim 2,489·10⁻³ rad, sınır 0,001 rad" in text


@pytest.mark.parametrize("speed, status, mode, resonance, higher", [
    (1000, "UYGUN", None, False, False),
    (30000, "YETERSİZ", 1, False, False),
    (42000, "UYGUN", None, True, False),
    (55000, "YETERSİZ", 2, False, False),
    (345000, "YETERSİZ", 3, False, True),
    (600000, "UYGUN", None, True, True),
])
def test_speed_decisions(speed, status, mode, resonance, higher):
    r = analyze(speed_rpm=speed).stiff
    assert r.status == status
    assert [c.mode for c in r.critical if c.in_zone] == ([mode] if mode else [])
    assert any(f"{mode}. kritik devrin" in t for t in r.reasons) == (mode is not None)
    assert any(RESONANCE in t for t in texts(r)) == resonance
    assert any(HIGHER in t for t in texts(r)) == higher


def test_zone_borders_are_included(design):
    first = design.stiff.critical[0].speed
    for ratio, inside in ((0.85, True), (0.8499, False), (1.25, True), (1.2501, False)):
        assert analyze(speed_rpm=first * ratio).stiff.critical[0].in_zone == inside, ratio


def test_twist_is_judged_by_worst_step():
    data = example()
    data["stiffness"]["limits"]["twist_rad_per_m"] = 0.02      # ortalama altında, Ø22 üstünde
    r = analyze(data).stiff
    assert not r.twist_ok and r.status == "UYGUN" and TWIST in texts(r)[0]
    data["stiffness"]["limits"]["twist_rad_per_m"] = 0.03
    assert texts(analyze(data).stiff) == []


def test_missing_section_suffix_is_kept():
    data = example()
    data["fatigue"]["sections"].pop()
    a = analyze(data, power_kw=50)
    assert a.overall == "YETERSİZ (eksik kesit var)"
    assert combine_overall("UYGUN (eksik kesit var)", None) == "UYGUN (eksik kesit var)"
    assert mark_not_computed("UYGUN (eksik kesit var)") == "UYGUN (eksik kesit var, rijitlik hesaplanmadı)"


def test_stiffness_without_selection_changes_overall():
    data = example("kademeli")
    data["stiffness"] = {"gear_mass_kg": 2, "coupling_mass_kg": 0, "limits": {"slope_rad": 1e-6}}
    a = analyze(data)
    assert a.sres is None and a.fres.overall_status == "UYGUN" and a.overall == "YETERSİZ"


# ------------------------------------------------------------------ girdi

def test_defaults_and_density_source():
    data = example()
    data["stiffness"] = {"gear_mass_kg": 2.0, "coupling_mass_kg": 1.5}
    data["cad"].pop("density_kg_m3")
    st = parse_input(data).stiffness
    assert (st.e_modulus, st.g_modulus, st.density) == (210e9, 81e9, 7850)
    assert (st.deflection_ratio, st.slope_limit, st.twist_limit) == (0.0005, 0.001, 0.005)
    assert (st.critical_low, st.critical_high, st.density_source) == (0.85, 1.25, "varsayılan")
    assert st.shear_deformation is True
    data["stiffness"]["density_kg_m3"] = 2700
    assert (parse_input(data).stiffness.density, parse_input(data).stiffness.density_source) \
        == (2700, "stiffness bloğundan")
    data["cad"]["density_kg_m3"] = 7800
    assert (parse_input(data).stiffness.density, parse_input(data).stiffness.density_source) \
        == (7800, "cad bloğundan")


@pytest.mark.parametrize("change, message", [
    ({"gear_mass_kg": -1}, "Dişli kütlesi .* negatif olamaz"),
    ({"coupling_mass_kg": "ağır"}, "bir sayı olmalı"),
    ({"e_gpa": 0}, "Elastisite modülü E .* sıfırdan büyük"),
    ({"kutle": 1}, "stiffness"),
    ({"limits": {"slope_rad": 0}}, "Eğim sınırı .* sıfırdan büyük"),
    ({"limits": {"critical_low": 1.1}}, "Kritik bölge 1'i içermeli"),
    ({"limits": {"yok": 1}}, "stiffness.limits"),
    ({"shear_deformation": "evet"}, "stiffness.shear_deformation.*true ya da false"),
    ({"shear_deformation": 0}, "stiffness.shear_deformation.*true ya da false"),
    ({"shear_deformation": None}, "stiffness.shear_deformation.*true ya da false"),
    ({"g_gpa": 69}, "E .*210 GPa.* ve G .*69 GPa.* uyumsuz: ν = .*0,521739, 0 ile 0,5 arasında"),
    ({"e_gpa": 70}, "uyumsuz: ν = .*-0,567901, 0 ile 0,5 arasında"),
])
def test_invalid_inputs(change, message):
    data = example()
    data["stiffness"].update(change)
    with pytest.raises(InputError, match=message):
        parse_input(data)


@pytest.mark.parametrize("g_gpa", [70, 105])        # ν = 0,5 ve ν = 0
def test_poisson_limits_are_included(g_gpa):
    data = example()
    data["stiffness"]["g_gpa"] = g_gpa
    assert analyze(data).stiff.y_gear > 0


def test_moduli_are_not_compared_without_shear():
    data = without_shear()
    data["stiffness"]["g_gpa"] = 60
    assert analyze(data).stiff.y_gear * 1e6 == pytest.approx(17.984, rel=REL)


def test_masses_are_required_and_steps_needed():
    data = example()
    del data["stiffness"]["gear_mass_kg"]
    with pytest.raises(InputError, match="gear_mass_kg"):
        parse_input(data)
    data = example("ornek")
    data["stiffness"] = {"gear_mass_kg": 1, "coupling_mass_kg": 1}
    with pytest.raises(InputError, match="fatigue.steps"):
        parse_input(data)


def test_zero_masses_skip_hand_check():
    data = example()
    data["stiffness"].update(gear_mass_kg=0, coupling_mass_kg=0)
    r = analyze(data).stiff
    assert r.hand_speed is None and math.isfinite(r.critical[0].speed)


# ------------------------------------------------------------------ çıktılar

def test_terminal_output(capsys, tmp_path):
    assert main([str(EXAMPLES / "tasarim_rijitlik.yaml"), "--output-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("GENEL SONUÇ") == 1 and "GENEL SONUÇ (TÜM AŞAMALAR): UYGUN" in out
    assert out.index("3. AŞAMA SONUCU: UYGUN") < out.index("5. AŞAMA – RİJİTLİK") < out.index("GENEL SONUÇ")
    for text in ("29.181", "53.748", "352.583", "18,96 µm", "22,48 µm", "49.428", "0,0343", "33,10 mm"):
        assert text in out, text
    assert (tmp_path / "tasarim_rijitlik_sehim.png").is_file()


def test_report_names_the_beam_model(design, simple):
    def report(a):
        lines = []
        print_stiffness_report(a.inp, a.stiff, a.overall, lines.append, details_only=True)
        return "\n".join(lines)
    comparison = "Kayma etkisi olmasaydı: dişlide sehim 17,98 µm, en büyük sehim 22,40 µm, n_kr1 29.729 d/dk"
    with_shear, basic = report(design), report(simple)
    for text in ("Timoshenko", "= 210/(2·81) − 1 = 0,2963", "= 0,8861", "kesitlerin dönme eylemsizliği"):
        assert text in with_shear and text not in basic, text
    assert with_shear.splitlines().count(comparison) == 1 and "olmasaydı" not in basic
    assert "Euler-Bernoulli" in basic and "Euler-Bernoulli" not in with_shear


def test_without_block_nothing_is_added(capsys, tmp_path):
    a = analyze(example("tasarim_cad"))
    assert a.stiff is None and a.overall == a.sres.overall_status
    assert main([str(EXAMPLES / "tasarim_cad.yaml"), "--output-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "5. AŞAMA" not in out and "3. AŞAMA SONUCU" not in out
    assert {p.name for p in tmp_path.iterdir()} == {f"tasarim_cad_{n}.png" for n in ("diyagramlar", "profil", "smith")}


def test_figure_shows_exaggeration(design):
    import matplotlib.pyplot as plt
    fig, scale = build_deflection_figure(design.inp, design.stiff)
    assert scale == 1000 and any("1000 kat abartılı" in ax.get_title(loc="left") for ax in fig.axes)
    plt.close(fig)
    assert [exaggeration(y, 0.035) for y in (0.0, 0.05, 0.01, 7e-4, 17.5e-6)] == [1, 1, 2, 50, 2000]


def test_pdf(tmp_path):
    pytest.importorskip("reportlab")
    pymupdf = pytest.importorskip("pymupdf")
    data = example()
    data["power_kw"] = 50
    path = tmp_path / "girdi.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    assert main([str(path), "--pdf", "--output-dir", str(tmp_path)]) == 0
    with pymupdf.open(tmp_path / "girdi_rapor.pdf") as doc:
        pages = [" ".join(p.get_text().split()) for p in doc]
    body = " ".join(pages)
    assert "YETERSİZ" in pages[0]
    for text in ("5. AŞAMA – RİJİTLİK", "Kritik devirler (n = 1000,0 d/dk)", "53.748", "yatak yuvaları esnektir",
                 "A yatağında eğim 2,870·10⁻³ rad, sınır 0,001 rad", "Şekil değişimi, sehim ve eğim eğrileri",
                 "Timoshenko kiriş modelidir", "ν = E/(2G) − 1", "= 0,8861 (dolu dairesel kesit)",
                 "Kayma etkisi olmasaydı: dişlide sehim 179,84 µm", "Kayma etkisi hesaba katıldı"):
        assert text in body, text
    assert "\ufffd" not in body

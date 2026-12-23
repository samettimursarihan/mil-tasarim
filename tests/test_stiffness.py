"""5. aşama: sehim, eğim, kritik devirler, burulma. Beklenen değerler %0,1 bağıl toleransla."""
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
    solve_deflection,
)
from shaft_sizing.stiffness_plotting import build_deflection_figure, exaggeration
from tests.test_selection import EXAMPLES

REL = 1e-3
E, RHO = 210e9, 7850.0
RESONANCE, HIGHER, TWIST = "rezonanstan geçer", "daha yüksek modlar kontrol edilmedi", "Burulma:"


def example(name="tasarim_rijitlik"):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def analyze(data=None, **changes):
    data = copy.deepcopy(data or example())
    data.update(changes)
    return Analysis(parse_input(data)).run()


def texts(r):
    return [n.text for n in r.notices]


@pytest.fixture(scope="module")
def design():
    return analyze()


# ------------------------------------------------------------------ örnek tasarım

def test_example_is_cad_example_plus_stiffness():
    data = example()
    data.pop("stiffness")
    assert data == example("tasarim_cad")


def test_deflection(design):
    r = design.stiff
    assert r.y_gear * 1e6 == pytest.approx(17.98, rel=REL)
    assert r.y_coupling * 1e6 == pytest.approx(-14.93, rel=REL)
    assert r.y_right.value * 1e6 == pytest.approx(-22.40, rel=REL)
    assert r.y_right.x == pytest.approx(0.290) and r.y_max == r.y_right
    assert r.y_span.value * 1e6 == pytest.approx(18.03, rel=REL)
    assert r.y_span.x * 1e3 == pytest.approx(96, abs=0.5)
    assert r.deflection_limit == pytest.approx(100e-6)


def test_slope(design):
    r = design.stiff
    assert r.slope_a == pytest.approx(2.879e-4, rel=REL)
    assert r.slope_b == pytest.approx(-2.489e-4, rel=REL)
    assert r.slope_max.value == r.slope_a and r.slope_max.x == 0


def test_critical_speeds(design):
    first, second, third = design.stiff.critical
    assert first.speed == pytest.approx(29729, rel=REL)
    assert first.ratio == pytest.approx(0.0336, rel=2e-3)      # verilen değer üç haneli
    assert second.speed == pytest.approx(56217, rel=REL)
    assert third.speed > second.speed
    assert design.stiff.hand_speed == pytest.approx(50759, rel=REL)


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

def uniform(length, load_x, mass):
    d, force = 0.030, 1000.0
    beam = build_beam((ShaftStep(0, length, d),), (0, 0.2), [load_x], E, 0.0, [(load_x, mass)])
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
])
def test_invalid_inputs(change, message):
    data = example()
    data["stiffness"].update(change)
    with pytest.raises(InputError, match=message):
        parse_input(data)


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
    for text in ("29.729", "56.217", "17,98 µm", "50.759", "33,10 mm"):
        assert text in out, text
    assert (tmp_path / "tasarim_rijitlik_sehim.png").is_file()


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
    for text in ("5. AŞAMA – RİJİTLİK", "Kritik devirler (n = 1000,0 d/dk)", "56.217", "yatak yuvaları esnektir",
                 "A yatağında eğim 2,879·10⁻³ rad, sınır 0,001 rad", "Şekil değişimi, sehim ve eğim eğrileri"):
        assert text in body, text
    assert "\ufffd" not in body

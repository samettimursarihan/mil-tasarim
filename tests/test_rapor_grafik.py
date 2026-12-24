"""Yeni düzenlerin rapor metinleri, PDF'i ve grafikleri; çizilen noktalar hesapla aynı mı."""
import math
import re

import matplotlib.pyplot as plt
import numpy as np
import pytest
import yaml
from matplotlib.colors import to_hex

from shaft_sizing.__main__ import main
from shaft_sizing.fatigue_plotting import build_profile_figure, build_smith_figure
from shaft_sizing.fatigue_report import print_fatigue_report
from shaft_sizing.force_plotting import build_force_figure
from shaft_sizing.pipeline import create_plots
from shaft_sizing.plotting import COLOR_Y, COLOR_Z, TEXT, TEXT_2, build_diagram_figure
from shaft_sizing.report import fmt, print_report
from shaft_sizing.selection_report import print_selection_report
from shaft_sizing.stiffness_plotting import build_deflection_figure, shape_direction
from shaft_sizing.stiffness_report import print_stiffness_report
from tests.test_yukler import analyze, close, design, run, with_ratio


CASE_TEXT = re.compile(r"Yük durumları|\br = [−\d]")     # yük durumlarına ait metinler


def lines_of(function, *args):
    lines = []
    function(*args, lines.append)
    return lines


def report(a):
    """Dört raporun satırları, boşlukları sadeleştirilmiş."""
    lines = [*lines_of(print_report, a.inp, a.res), *lines_of(print_fatigue_report, a.inp, a.fres),
             *lines_of(print_selection_report, a.inp, a.sres),
             *lines_of(print_stiffness_report, a.inp, a.stiff, a.overall)]
    return "\n".join(" ".join(line.split()) for line in lines)


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


# ------------------------------------------------------------------ rapor

def test_element_forces_in_the_report():
    text = report(run("ara_mil"))
    for part in ("1. dişli: x = 60,0 mm, d = 200,0 mm, α_n = 20,0°, β = 12,0° (sağ helis), kavrama yeri 0°; gücü mile verir",
                 "kavrama yeri 180°; milden güç alır", "sabit yatak: A", "dönüş: saat yönü (sol uçtan bakınca)",
                 "= 2·131,303 / 0,200 = 1313,03 N, yönü 90° (sağa)", "= 488,58 N, yönü 180° (aşağı)",
                 "= 1302,88 N, yönü 0° (yukarı)", "Fa = 279,09 N, sola", "Fa = 744,25 N, sağa",
                 "(düşey, yatay, eksenel) = (-488,58; 1313,03; -279,09) N", "= 0,1000·279,09 = 27,909 N·m",
                 "R_B = −[Σ F_i·(x_i − x_A) − Σ ΔM_i]/(x_B − x_A)", "− (-27909) − (-27909)] / (200,0 − 0,0) = -1044,53 N",
                 "R_x = −Σ Fx = −[(-279,09) + 744,25] = -465,15 N (sola)",
                 "0,0…60,0 mm: N = 465,15 N (çekme)", "60,0…140,0 mm: N = 744,25 N (çekme)",
                 "Kritik kesit: x = 140,0⁻ mm, M = 174,20 N·m, T = -131,30 N·m, N = 744,25 N"):
        assert part in text, part
    assert not CASE_TEXT.search(text)
    text = report(run("kasnak_disli"))
    for part in ("Kasnak: x = -65,0 mm, D = 160,0 mm, k = 2, çekme yönü 90°; gücü mile verir",
                 "= 2·2·39,789 / 0,160 = 994,72 N, yönü 90° (sağa)", "■ Ek kuvvet: Kasnak ağırlığı",
                 "(düşey, yatay, eksenel) = (-40,00; 0,00; 0,00) N"):
        assert part in text, part
    assert "ΔM" not in text and "Eksenel kuvvet" not in text


def test_bearing_steps_in_the_report():
    text = report(run("ara_mil"))
    for part in ("Fr = bileşke tepki = 1982,95 N, Fa = |Σ Fx| = 465,15 N",
                 "q = f0·Fa/C0 = 14·465,15/11200 = 0,5814 → e = 0,2481", "Fa/Fr = 0,2346 ≤ e → X = 1, Y = 0, P = Fr = 1982,95 N",
                 "Fa/Fr = 0,2346 > e → X = 0,56, Y = 1,9221", "s0 = C0/P0 = 11200/1982,95 = 5,65"):
        assert part in text, part


def test_fatigue_steps_with_axial_force():
    """Ara değerler: σ_ç eklense de τ_bd yalnız torktan gelir."""
    text = report(run("ara_mil"))
    first = text[text.index("■ Kademe 1 –"):text.index("■ 1. dişli feder yuvası –")]
    for part in ("τ_bd = τ·(1 + R)/2 = 0,00·(1 + 1)/2 = 0,00 MPa", "σ_çd = 4·|N₁ + N_R|/(2πd²) = 4·|465,15 + 465,15|",
                 "= 0,66 MPa", "σ_vm = √(σ_çd² + 3τ_bd²) = √(0,66² + 3·0,00²) = 0,66 MPa",
                 "= 335,0/√((11,22 + 0,66)² + 3·0,00²) = 28,200"):
        assert part in first, part


def test_load_cases_in_the_report():
    text = report(run("kasnak_disli", -1))
    for part in ("r |R_A| [N] |R_B| [N] M_max [N·m] x [mm]", "1 1827,37 264,06 64,71 0,0", "−1 891,84 907,77 77,16 95,0",
                 "0 1355,02 359,49 64,71 0,0", "En büyük moment r = −1 durumundadır: 77,16 N·m, x = 95,0 mm.",
                 "F = bileşke tepki = 907,77 N (r = −1)", "|δ|max = 110,25 µm (r = −1) > 90,00 µm → YETERSİZ",
                 "Kasnakta sehim 76,14 µm (r = −1)", "Kasnak: δ = √((−8,10)² + (44,50)²) = 45,23 µm",
                 "Belirleyici yük durumu tam tork olmayan kesitler:"):
        assert part in text, part
    # Eski düzende yük durumları yazılmaz: en elverişsizi hep tam torktur
    old = analyze(with_ratio(design("tasarim_rijitlik"), -1))
    assert not CASE_TEXT.search(report(old))
    assert {s.governing.bending_case.ratio for s in old.fres.sections} == {1} and old.res.critical.ratio == 1


def test_key_note_only_for_helical_gears():
    note = "Feder eksenel kuvvet taşımaz; eksenel kuvvet omuz, burç ya da segmanla karşılanmalı."
    assert [n.text for n in run("ara_mil").notices()].count(note) == 1
    assert note not in [n.text for n in run("kasnak_disli").notices()]
    data = design("ara_mil")
    data.pop("keys")
    assert note not in [n.text for n in analyze(data).notices()]


def test_pdf_assumptions_follow_the_design(tmp_path):
    fitz = pytest.importorskip("pymupdf")

    def body(name, ratio=1):
        path = tmp_path / f"{name}{ratio}.yaml"
        path.write_text(yaml.safe_dump(with_ratio(design(name), ratio), allow_unicode=True), encoding="utf-8")
        assert main([str(path), "--pdf", "--output-dir", str(tmp_path)]) == 0
        with fitz.open(tmp_path / f"{path.stem}_rapor.pdf") as doc:
            return " ".join(" ".join(p.get_text() for p in doc).split())
    helical, belt = body("ara_mil"), body("kasnak_disli", -1)
    always = ("Rulman ömrü sürekli en büyük eşdeğer yükle hesaplanır.", "Kuvvet şeması", "Sabit yatak")
    axial = ("Eksenel kuvvetin tamamını sabit yatak (A) alır", "Burkulma kontrol edilmez.",
             "Eksenel kuvvetin sehme etkisi hesaba katılmaz.", "Feder eksenel kuvvet taşımaz")
    belted = ("Eksenel yük yoktur.", "Kayış kuvveti ön gerilmeden gelir; tork azalsa da sabit kabul edilir.",
              "Ek kuvvetlerin kütlesi kritik devir hesabına katılmaz.", "r = T/Tmax'ın 1, −1 ve 0 değerleri")
    for s in always:
        assert s in helical and s in belt, s
    for s in axial:
        assert s in helical and s not in belt, s
    for s in belted:
        assert s in belt and s not in helical, s
    assert "Ft yatay, Fr düşey düzlemde" not in helical + belt


# ------------------------------------------------------------------ grafikler

def texts(ax):
    return [t.get_text() for t in ax.texts if t.get_text()]


def test_axial_diagram_and_dashed_cases():
    fig = build_diagram_figure(run("ara_mil", -1).inp, run("ara_mil", -1).res)
    assert [ax.get_ylabel() for ax in fig.axes] == ["Kesme kuvveti [N]", "Eğilme momenti [N·m]", "İç tork [N·m]",
                                                    "Eksenel kuvvet [N]"]
    dist = run("ara_mil", -1).res.distributions
    axial = max(fig.axes[3].lines, key=lambda line: len(line.get_xdata()))
    assert np.allclose(axial.get_xdata(), dist.x * 1e3) and np.allclose(axial.get_ydata(), dist.axial)
    curves = {line.get_label(): line for line in fig.axes[1].lines if not line.get_label().startswith("_")}
    for case, label, style in ((1, "M bileşke, r = −1", "--"), (2, "M bileşke, r = 0", ":")):
        assert curves[label].get_linestyle() == style
        assert np.allclose(curves[label].get_ydata(), run("ara_mil", -1).res.cases[case].distributions.moment_resultant)
    a = run("kasnak_disli")
    fig = build_diagram_figure(a.inp, a.res)
    assert len(fig.axes) == 3 and not any("r =" in line.get_label() for line in fig.axes[1].lines)


def arrows(ax, color):
    """Oklar: (başlangıç, bitiş)."""
    return [(np.array(t.xyann), np.array(t.xy)) for t in ax.texts
            if getattr(t, "arrow_patch", None) is not None and to_hex(t.arrow_patch.get_edgecolor()) == color]


@pytest.mark.parametrize("name", ["ara_mil", "kasnak_disli", "helis", "zor"])
def test_force_figure_directions(name):
    """Şemadaki oklar mile sol uçtan bakışta (yatay, düşey) = (Fz, Fy) yönündedir."""
    a = run(name)
    fig = build_force_figure(a.inp, a.res)
    loads = iter(a.res.forces)
    for ax, e, mag in zip(fig.axes, a.inp.elements, a.res.element_forces):
        (start, end), = arrows(ax, TEXT_2)
        turn = start[0] * end[1] - start[1] * end[0]
        assert (turn < 0) == (a.inp.rotation == 1)          # saat yönü
        if e.kind == "coupling":
            assert not arrows(ax, COLOR_Y) and not arrows(ax, COLOR_Z)
            continue
        f, total = next(loads), np.zeros(2)
        for color, size in ((COLOR_Y, mag.tangential or mag.belt), (COLOR_Z, mag.radial)):
            for start, end in arrows(ax, color):
                total += size * (end - start) / np.linalg.norm(end - start)
        assert total == close(np.array([f.fz, f.fy]), 1e-6, 1e-6)
        if e.kind == "gear":                                # Ft ve Fr, dişlinin karşı dişliye değdiği noktadan başlar
            contact = [math.sin(e.mesh_angle), math.cos(e.mesh_angle)]
            assert all(start == close(np.array(contact), 1e-9) for start, _ in arrows(ax, COLOR_Y) + arrows(ax, COLOR_Z))
        assert ("⊗" in texts(ax)) == (f.fx > 0) and ("⊙" in texts(ax)) == (f.fx < 0)
    plt.close(fig)


@pytest.mark.parametrize("power_input", [1, 2])
@pytest.mark.parametrize("rotation", ["cw", "ccw"])
@pytest.mark.parametrize("name", ["ara_mil", "kasnak_disli", "helis", "zor"])
def test_arrows_follow_the_forces(name, rotation, power_input):
    """Dönüş yönü ve güç girişinin dört birleşiminde oklar hesaplanan kuvvetlerin yönünde."""
    a = analyze(design(name) | {"rotation": rotation, "power_input": power_input})
    assert (a.inp.rotation, a.inp.power_input) == ({"cw": 1, "ccw": -1}[rotation], power_input)
    spin = a.inp.rotation
    loads = iter(a.res.forces)
    for i, (ax, e, mag) in enumerate(zip(build_force_figure(a.inp, a.res).axes, a.inp.elements, a.res.element_forces)):
        if e.kind == "coupling":
            continue
        f = next(loads)
        found = {color: [end - start for start, end in arrows(ax, color)] for color in (COLOR_Y, COLOR_Z)}
        units = {color: [v / np.linalg.norm(v) for v in vectors] for color, vectors in found.items()}
        if e.kind == "pulley":
            assert units[COLOR_Z] == [] and units[COLOR_Y][0] * mag.belt == close(np.array([f.fz, f.fy]), 1e-6, 1e-6)
            continue
        (ft,), (fr,) = units[COLOR_Y], units[COLOR_Z]
        assert mag.tangential * ft + mag.radial * fr == close(np.array([f.fz, f.fy]), 1e-6, 1e-6)
        # Fr merkeze doğrudur; Ft'nin mile verdiği tork gücü veren elemanda dönüş yönünde, alanda terstir
        contact = np.array([math.sin(e.mesh_angle), math.cos(e.mesh_angle)])
        assert fr == close(-contact, 1e-6, 1e-6)
        clockwise = contact[1] * ft[0] - contact[0] * ft[1]
        assert clockwise == close(spin if i + 1 == power_input else -spin, 1e-6)
        assert ("⊗" in texts(ax)) == (f.fx > 0) and ("⊙" in texts(ax)) == (f.fx < 0)

    r = a.stiff                                              # sehim grafiği: en büyük sehmin durumu ve yönü
    direction, forces = shape_direction(r), next(c.forces for c in a.res.cases if c.ratio == r.y_max.ratio)
    expected = {}
    for f in forces:
        expected[round(f.x * 1e3, 6)] = expected.get(round(f.x * 1e3, 6), 0) + f.fy * direction[0] + f.fz * direction[1]
    panel = build_deflection_figure(a.inp, r, a.res)[0].axes[0]
    drawn = {round(float(end[0]), 6): end[1] - start[1] for start, end in arrows(panel, TEXT)}
    largest = max(map(abs, expected.values()))
    expected = {x: v for x, v in expected.items() if abs(v) > 1e-6 * largest}
    assert drawn.keys() == expected.keys() and len(drawn) >= 1
    assert all((drawn[x] > 0) == (v > 0) for x, v in expected.items())
    labels = {round(float(t.xy[0]), 6): t.get_text() for t in panel.texts if t.get_text().startswith("F = ")}
    assert labels == {x: f"F = {fmt(abs(v), 0)} N" for x, v in expected.items()}
    assert panel.yaxis_inverted() == (not r.two_planes)


def test_force_figure_only_for_new_layouts(tmp_path):
    new, old = (create_plots(run(n), tmp_path, n) for n in ("ara_mil", "tasarim_rijitlik"))
    assert [p.name for _, p in new][0] == "ara_mil_kuvvetler.png" and len(new) == 5
    assert not any("kuvvetler" in p.name for _, p in old) and len(old) == 4
    assert all(p.stat().st_size > 10_000 for _, p in new)


def many_loads(count):
    data = design("ara_mil")
    data["extra_loads"] = [{"name": f"Ağırlık {i}", "x_mm": 3 + 4 * i, "fy_n": -20} for i in range(count)]
    return analyze(data)


@pytest.mark.parametrize("count, notes", [(0, 1), (3, 4), (20, 21), (45, 22)])
def test_force_figure_with_many_extra_loads(count, notes):
    """Not satırları şemanın altına sığar, daireler küçülmez, uzun listenin sonu özetlenir."""
    a = many_loads(count)
    fig = build_force_figure(a.inp, a.res)
    fig.canvas.draw()
    lines = fig.get_supxlabel().split("\n")
    assert len(lines) == notes and ("… ve 25 ek kuvvet daha" in lines[-1]) == (count == 45)
    text, title = (t.get_window_extent() for t in (fig._supxlabel, fig._suptitle))
    panels = [ax.get_window_extent() for ax in fig.axes]
    assert text.y0 >= 0 and text.y1 <= min(p.y0 for p in panels) and title.y1 <= fig.bbox.y1
    assert min(p.height for p in panels) / fig.dpi > 4


def test_extra_load_names_are_plain_text():
    """Ek kuvvet yatak adını taşısa da mesnet yerinde kalır; $ işareti formül başlatmaz."""
    data = design("ara_mil")
    names = ["Yatak A", "Yatak B", r"$\frac$", "a$b$", "5 $"]
    data["extra_loads"] = [{"name": n, "x_mm": 20 + 30 * i, "fy_n": -50} for i, n in enumerate(names)]
    data["fatigue"]["sections"][0]["name"] = r"$\kesit$"
    a = analyze(data)
    deflection = build_deflection_figure(a.inp, a.stiff, a.res)[0]
    supports = [line.get_xdata()[0] for line in deflection.axes[0].lines if line.get_marker() == "^"]
    assert supports == close([0, 200])
    forces = build_force_figure(a.inp, a.res)
    for fig in (deflection, forces, build_diagram_figure(a.inp, a.res), build_profile_figure(a.inp, a.fres, a.sres)[0],
                build_smith_figure(a.inp, a.fres)[0]):
        fig.canvas.draw()                                   # formül sayılsaydı çizim hata verirdi
    assert all(n in forces.get_supxlabel() for n in names)


@pytest.mark.parametrize("name, expected", [
    ("ara_mil", {"1. dişli Ø200": 200, "2. dişli Ø75": 75}), ("kasnak_disli", {"Kasnak Ø160": 160, "Dişli Ø80": 80}),
])
def test_profile_shows_both_elements(name, expected):
    a = run(name)
    fig, ax = build_profile_figure(a.inp, a.fres, a.sres)
    heights = {round(p.get_height(), 6) for p in ax.patches}
    labels = " ".join(texts(ax))
    for label, height in expected.items():
        assert label in labels and height in heights


# ------------------------------------------------------------------ v2.1'den kalan denetimler

def test_deflection_limit_uses_the_bearing_distance():
    """Yataklar 137 ve 337 mm'deyken de sınır l/2000 = 100 µm'dir (B'nin konumu değil, aradaki uzaklık)."""
    data = design("tasarim_rijitlik")
    for name in ("a_mm", "b_mm"):
        data["bearings"][name] += 137
    for item in (data["gear"], data["coupling"], *data["fatigue"]["sections"], *data["cad"]["fillets"]):
        item["x_mm"] += 137
    for step in data["fatigue"]["steps"]:
        step["start_mm"] += 137
        step["end_mm"] += 137
    r = analyze(data).stiff
    assert (data["bearings"]["a_mm"], data["bearings"]["b_mm"]) == (137, 337)
    assert r.span == pytest.approx(0.2) and r.deflection_limit == pytest.approx(100e-6)


@pytest.mark.parametrize("name, ratio", [("tasarim_rijitlik", 1), ("tasarim_rijitlik", 0), ("kasnak_disli", 1),
                                         ("ara_mil", -1)])
def test_smith_bars_show_the_computed_stresses(name, ratio):
    """Çubuğun ortası σ_vm, yarı boyu βk·σ_vg/(b0·b1) [MPa]."""
    a = analyze(with_ratio(design(name), ratio))
    fig, zoom = build_smith_figure(a.inp, a.fres)
    expected, places = [], []
    for s in a.fres.sections:
        st = s.governing.stress
        if st is not None and st.sigma_amplitude:
            expected.append((st.sigma_mean / 1e6, s.section.beta_k * st.sigma_amplitude / (st.b0.value * a.fres.b1.value) / 1e6))
    for ax in fig.axes:
        bars = [line for line in ax.lines if line.get_marker() == "_"]
        drawn = [(sum(b.get_ydata()) / 2, (b.get_ydata()[1] - b.get_ydata()[0]) / 2) for b in bars]
        assert np.array(ordered(drawn)) == close(np.array(ordered(expected)), 1e-9, 1e-6)
        places = [b.get_xdata()[0] for b in bars]
    moved = any(min(abs(x - m) for m, _ in expected) > 1e-9 for x in places)
    note = "Üst üste binen çubuklar yana kaydırılmıştır."
    assert moved and fig.get_supxlabel() == note


def test_smith_note_only_when_bars_are_moved():
    data = design("ara_mil")
    data["fatigue"]["sections"] = data["fatigue"]["sections"][:1]
    a = analyze(data)
    fig, zoom = build_smith_figure(a.inp, a.fres)
    bar, = (line for line in zoom.lines if line.get_marker() == "_")
    assert bar.get_xdata()[0] == close(a.fres.sections[0].governing.stress.sigma_mean / 1e6, 1e-9)
    assert not fig.get_supxlabel()


def ordered(pairs):
    return sorted(pairs, key=lambda p: (round(p[0], 6), round(p[1], 6)))


def curve_points(ax, x_nodes):
    """Panelin uzun eğrileri, düğümlerdeki değerleriyle."""
    curves = [line for line in ax.lines if len(line.get_xdata()) > 100]
    result = {}
    for line in curves:
        x, y = line.get_xdata(), line.get_ydata()
        result[line.get_label()] = np.array([y[np.argmin(abs(x - xn))] for xn in x_nodes])
        assert min(x) == close(x_nodes[0]) and max(x) == close(x_nodes[-1])
        assert all(min(abs(x - xn)) < 1e-9 for xn in x_nodes)
    return result


def test_deflection_figure_shows_the_computed_points():
    """x mm, sehim µm, eğim 10⁻³ rad."""
    a = run("tasarim_rijitlik")
    fig, _ = build_deflection_figure(a.inp, a.stiff)
    case = a.stiff.cases[0]
    y, slope = case.parts[0]
    nodes = case.beam.x * 1e3
    (drawn_y,), (drawn_slope,) = (curve_points(ax, nodes).values() for ax in fig.axes[1:3])
    assert drawn_y == close(y * 1e6, 1e-9, 1e-9) and drawn_slope == close(slope * 1e3, 1e-9, 1e-9)
    assert max(drawn_y) == pytest.approx(a.stiff.y_span.value * 1e6, rel=1e-3)
    marked = [(line.get_xdata()[0], line.get_ydata()[0]) for line in fig.axes[1].lines if line.get_marker() == "o"]
    assert marked[0] == close((a.stiff.y_span.x * 1e3, a.stiff.y_span.value * 1e6), 1e-9)
    assert (fig.axes[1].get_ylabel(), fig.axes[2].get_ylabel()) == ("Sehim y [µm]", "Eğim θ [10⁻³ rad]")


def test_deflection_figure_in_two_planes():
    a = run("kasnak_disli", -1)
    fig, scale = build_deflection_figure(a.inp, a.stiff, a.res)
    case = a.stiff.case(-1)                                 # en büyük sehim bu durumda
    nodes = case.beam.x * 1e3
    for ax, k, factor in ((fig.axes[1], 0, 1e6), (fig.axes[2], 1, 1e3)):
        drawn = curve_points(ax, nodes)
        parts = [part[k] * factor for part in case.parts]
        assert drawn["düşey"] == close(parts[0], 1e-9, 1e-9) and drawn["yatay"] == close(parts[1], 1e-9, 1e-9)
        assert drawn["bileşke"] == close(np.hypot(*parts), 1e-9, 1e-9)
    # Şekil değişimi: en büyük sehimin yönündeki izdüşüm
    peak = a.stiff.y_max
    direction = shape_direction(a.stiff)
    assert np.dot(direction, case.deflection_at(peak.x)) == close(peak.value, 1e-9)
    outlines = [line for line in fig.axes[0].lines if line.get_linestyle() == "-" and len(line.get_xdata()) > 20]
    left = min(outlines, key=lambda line: min(line.get_xdata()))
    at_end = [y for x, y in zip(left.get_xdata(), left.get_ydata()) if abs(x - peak.x * 1e3) < 1e-9]
    assert (max(at_end) + min(at_end)) / 2 == close(peak.value * scale * 1e3)
    assert "r = −1" in fig.axes[0].get_title(loc="left")


@pytest.mark.parametrize("a_mm, b_mm", [(0, 200), (0.3, 200.1)])
def test_no_moment_no_moment_section(a_mm, b_mm):
    """Kuvvetler yalnız yatakların üstündeyken moment sıfırdır; M_max kesiti ve moment sınırı aranmaz."""
    data = design("ara_mil")
    data.pop("keys")
    data["elements"] = [{"type": "coupling", "x_mm": 60}, {"type": "coupling", "x_mm": 140}]
    data["bearings"].update(a_mm=a_mm, b_mm=b_mm)
    data["extra_loads"] = [{"x_mm": a_mm, "fy_n": -333.3, "fz_n": 77.7}, {"x_mm": b_mm, "fy_n": -333.3, "fa_n": 50}]
    a = analyze(data)
    assert a.res.max_moment == 0 and not a.res.distributions.moment_resultant.any()
    assert not a.fres.coverage_warnings and not any("M_max" in n.text for n in a.notices())
    assert {c.moment for s in a.fres.sections for side in s.sides for c in side.cases} == {0}
    assert a.res.reaction_a.resultant == close(math.hypot(333.3, 77.7))


@pytest.mark.parametrize("name, ratio", [("tasarim_rijitlik", 0), ("tasarim_rijitlik", -1), ("ara_mil", -0.4), ("kasnak_disli", 0)])
def test_single_coverage_warning_per_position(name, ratio):
    """Burulma değişken ve feder varken aynı yer iki kez uyarı vermez."""
    data = with_ratio(design(name), ratio)
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["name"] == "Kademe 1"]
    a = analyze(data)
    warnings = a.sres.coverage_warnings
    positions = [w.split("x = ")[1].split(" mm")[0].rstrip("⁻⁺") for w in warnings]
    assert len(positions) == len(set(positions))
    for k in a.sres.keys:                                   # feder yerleri yine listede
        assert f"{k.x * 1e3:.1f}".replace(".", ",") in positions

"""Dişli çizimleri: noktaların yeri, PNG'lerin oluşması, yazıların birbirine binmemesi."""
import math

import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.patches import Polygon
from matplotlib.text import Text

from gear_sizing import plotting
from gear_sizing.pipeline import create_plots
from gear_sizing.profile import bore_outline, contact_points, contact_rotation, gear_outline, root_section
from tests.disli_ornekleri import case, changed, design, example

NAMES = ("duz", "helis", "delikli", "D3", "D7", "D10", "D12", "D15", "D18")


def pair(name):
    d = design(case(name) if isinstance(name, str) else name)
    return d.inp, d.result


# ------------------------------------------------------------------ noktalar

@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("i", [0, 1])
def test_root_section_points(name, i):
    inp, r = pair(name)
    s = root_section(inp, r, i, points=3000)
    right = s.x > 0
    order = np.argsort(s.y[right])
    # Kritik kesit dip eğrisindedir; aynı yükseklikte dişin yarı kalınlığı sFn/2'dir
    assert np.interp(s.section, s.y[right][order], s.x[right][order]) == pytest.approx(r.tooth[i].s_fn / 2, abs=1e-3)
    assert s.half_width == r.tooth[i].s_fn / 2 and s.force - s.section == pytest.approx(r.tooth[i].h_fa)
    # Kuvvet doğrusu başın köşesinden geçer
    x, y = s.corner
    assert s.force + x * math.tan(s.load_angle) == pytest.approx(y, abs=1e-9)
    assert math.hypot(x, y) == pytest.approx(r.tooth[i].tip_diameter / 2) and y == pytest.approx(s.y.max(), abs=0.03)


@pytest.mark.parametrize("name", NAMES)
def test_contact_points(name):
    inp, r = pair(name)
    points = {k: np.array(v) for k, v in contact_points(r).items()}
    first, second = np.array([0, 0]), np.array([r.center_distance, 0])
    assert points["C"] == pytest.approx([r.dw[0] / 2, 0])
    for point, center, radius in (("N1", first, r.db[0]), ("N2", second, r.db[1]), ("E", first, r.da[0]),
                                  ("A", second, r.da[1])):
        distance = np.linalg.norm(points[point] - center)
        # Alttan kesmede A ya da E, başın temas etmediği yerdedir
        assert distance == pytest.approx(radius / 2) if point[0] == "N" else distance <= radius / 2 + 1e-9
    line = points["N2"] - points["N1"]
    assert np.linalg.norm(line) == pytest.approx(r.line_length)
    assert abs(line @ (points["N1"] - first)) < 1e-6 and abs(line @ (points["N2"] - second)) < 1e-6      # teğet
    assert np.linalg.norm(points["E"] - points["B"]) == pytest.approx(r.base_pitch)
    assert np.linalg.norm(points["D"] - points["A"]) == pytest.approx(r.base_pitch)
    heights = [points[n][1] for n in ("N1", "A", "B", "D", "E", "N2")]
    assert heights == sorted(heights)


def test_single_contact_limits_only_below_two():
    _, r = pair(changed(example("duz"), teeth=[40, 80], pressure_angle_deg=15))
    assert r.eps_alpha > 2 and set(contact_points(r)) == {"N1", "A", "C", "E", "N2"}


@pytest.mark.parametrize("name", NAMES)
def test_teeth_touch_at_the_pitch_point(name):
    inp, r = pair(name)
    c = contact_points(r)["C"]
    for i in (0, 1):
        x, y = gear_outline(inp, r, i, contact_rotation(inp, r, i), points=4000)
        assert np.hypot(x - c[0], y - c[1]).min() < 2e-3 * r.module


def test_bore_outline():
    inp, r = pair("delikli")
    for i, (bore, width, depth) in enumerate(((28, 8, 3.3), (42, 12, 3.3))):
        x, y = bore_outline(inp, r, i)
        x = x - (0, 125)[i]
        assert (x.min(), x.max(), y.min(), y.max()) == pytest.approx((-bore / 2, bore / 2, -bore / 2, bore / 2 + depth), abs=5e-3)
        assert np.ptp(x[y > bore / 2 + 1e-9]) == pytest.approx(width)
    inp, r = pair(changed(example("duz"), bore_mm=[0, 40]))
    assert bore_outline(inp, r, 0) is None and np.hypot(bore_outline(inp, r, 1)[0] - r.center_distance,
                                                        bore_outline(inp, r, 1)[1]) == pytest.approx(20)


# ------------------------------------------------------------------ dosyalar ve yazılar

def test_files(tmp_path):
    images = create_plots(design(case("delikli")), tmp_path / "ğş", "ad")
    assert [(title, p.name) for title, p in images] == [
        ("Dişli çifti (enine kesit)", "ad_cift.png"), ("Kavrama ayrıntısı", "ad_kavrama.png"),
        ("Diş dibi kesiti", "ad_dis_dibi.png")]
    assert all(p.read_bytes()[:4] == b"\x89PNG" for _, p in images)
    assert not plt.get_fignums()


def test_no_drawing_without_a_module(tmp_path):
    assert create_plots(design(case("D14")), tmp_path, "ad") == [] and list(tmp_path.iterdir()) == []


BUILDERS = (plotting.build_pair_figure, plotting.build_mesh_figure, plotting.build_root_figure)
LARGE = changed(example("duz"), teeth=[8, 400], profile_shift=[0.4, 0.2], module_mm=1)
MANY = changed(example("duz"), teeth=[40, 80], pressure_angle_deg=15)


@pytest.mark.parametrize("name", [*NAMES, LARGE, MANY], ids=[*NAMES, "8-400", "40-80"])
@pytest.mark.parametrize("build", BUILDERS)
def test_texts_do_not_overlap(build, name):
    fig = build(*pair(name))
    fig.draw_without_rendering()
    texts = [*fig.texts, *(t for ax in fig.axes for t in ax.texts), *(t for legend in fig.legends for t in legend.get_texts())]
    texts = [t for t in texts if t.get_text()]
    boxes = [Text.get_window_extent(t) for t in texts]          # okun kapladığı yer sayılmaz
    width, height = fig.canvas.get_width_height()
    for i, (text, box) in enumerate(zip(texts, boxes)):
        assert "." not in text.get_text().replace("...", ""), text.get_text()       # ondalık virgül
        assert box.x0 >= 0 and box.y0 >= 0 and box.x1 <= width and box.y1 <= height, text.get_text()
        for other, other_box in zip(texts[i + 1:], boxes[i + 1:]):
            assert not box.overlaps(other_box), (text.get_text(), other.get_text())
    plt.close(fig)


@pytest.mark.parametrize("name", [*NAMES, LARGE], ids=[*NAMES, "8-400"])
def test_texts_are_not_on_the_teeth(name):
    """Dişlilerin yanındaki, ölçülerdeki ve kuvvetin yanındaki yazılar boyalı alana değmez."""
    inp, r = pair(name)
    for build in (plotting.build_pair_figure, plotting.build_root_figure):
        fig = build(inp, r)
        fig.draw_without_rendering()
        for ax in fig.axes:
            shapes = [ax.transData.transform(p.get_xy()) for p in ax.patches if isinstance(p, Polygon)]
            assert shapes
            for text in [*fig.texts, *ax.texts]:
                if text.get_text():
                    box = Text.get_window_extent(text)
                    for xy in shapes:
                        inside = (xy[:, 0] > box.x0) & (xy[:, 0] < box.x1) & (xy[:, 1] > box.y0) & (xy[:, 1] < box.y1)
                        assert not inside.any(), text.get_text()
        plt.close(fig)


def test_texts_of_the_pair_drawing():
    fig = plotting.build_pair_figure(*pair("delikli"))
    text = "\n".join(t.get_text() for t in [*fig.texts, *fig.axes[0].texts])
    for part in ("Pinyon", "Çark", "z = 19", "x = 0,3575", "da = 204,651 mm", "dw = 48,969 mm", "n = 350,8 d/dk",
                 "T = 72,95 N·m", "a = 125,000 mm"):
        assert part in text
    plt.close(fig)


def test_texts_of_the_other_drawings():
    inp, r = pair("delikli")
    fig = plotting.build_mesh_figure(inp, r)
    texts = [t.get_text() for t in fig.axes[0].texts]
    assert {"αwt = 21,657°", "εα = 1,504", "A", "B", "C", "D", "E", "kavramanın başı", "yuvarlanma noktası"} <= set(texts)
    plt.close(fig)
    fig = plotting.build_root_figure(inp, r)
    for i, values in enumerate((("YFa = 2,293", "YSa = 1,738", "σF = 319,9 MPa", "SF = 1,938", "sFn = 2,140", "hFa = 1,951",
                                 "αF = 32,57°", "30°"), ("YFa = 2,182", "SF = 3,051", "sFn = 2,253", "αF = 23,07°"))):
        text = "\n".join(t.get_text() for t in fig.axes[i].texts)
        assert all(v in text for v in values), text
    plt.close(fig)

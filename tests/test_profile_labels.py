import matplotlib.pyplot as plt
import pytest

from shaft_sizing.fatigue_plotting import build_profile_figure, build_smith_figure
from tests.test_cad_input import cad_data, run


@pytest.mark.parametrize("name", [None, "Kaplin tarafındaki çok uzun adlı feder yuvası kesiti (deneme etiketi)"])
def test_labels_stay_inside_axes(name):
    data = cad_data()
    if name:
        data["fatigue"]["sections"][-1]["name"] = name
    inp, _, fres, sres, _ = run(data)
    fig, ax = build_profile_figure(inp, fres, sres)
    fig.canvas.draw()
    box = ax.get_window_extent()
    for t in ax.texts:
        b = t.get_window_extent()
        assert b.y1 <= box.y1 + 0.5 and b.y0 >= box.y0 - 0.5, t.get_text()
    plt.close(fig)


@pytest.mark.parametrize("ratio, extra", [(1, 0), (0, 0), (-1, 0), (-1, 8)])     # -1: bütün kesitler σ_m = 0'da
def test_smith_labels_do_not_overlap(ratio, extra):
    data = cad_data()                           # x = 215 ve x = 260 aynı noktada
    data["fatigue"]["torque_ratio"] = ratio
    data["fatigue"]["sections"] += [{"name": f"Ek kesit {i}", "x_mm": 125 + 4 * i, "notch": "kademe",
                                     "beta_k": 1.5 + 0.12 * i} for i in range(extra)]
    inp, _, fres, _, _ = run(data)
    fig, ax = build_smith_figure(inp, fres)
    fig.canvas.draw()
    boxes = [t.get_window_extent() for t in ax.texts]
    assert all(not a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert max(b.y1 for b in boxes) <= ax.get_window_extent().y1 + 0.5
    bars = [line.get_window_extent() for line in ax.lines if line.get_marker() == "_"]
    assert len(bars) == sum(s.governing.stress.sigma_amplitude > 0 for s in fres.sections)
    assert max(b.height for b in bars) > 0.45 * ax.get_window_extent().height     # çubuklar okunur boyda kalır
    for bar in bars:                            # etiket çubuğun üstüne yazılmaz
        middle = (bar.x0 + bar.x1) / 2
        assert not any(b.x0 < middle < b.x1 and b.y0 < bar.y1 and b.y1 > bar.y0 for b in boxes)
    joined = " ".join(t.get_text() for t in ax.texts)
    assert all(s.section.name in joined for s in fres.sections)
    plt.close(fig)


@pytest.mark.parametrize("extra", [(), (102, 103, 187, 262, 264), (-10, -9, 288, 290), tuple(range(100, 114, 2))])
def test_crowded_section_labels_move_sideways(extra):
    data = cad_data()                           # kesitler: x = 15, 100, 120, 185, 215, 260
    data["fatigue"]["sections"] += [{"name": f"Ek kesit {x}", "x_mm": x, "notch": "segman kanalı", "beta_k": 1.5}
                                    for x in extra if x != 100]
    inp, _, fres, sres, _ = run(data)
    fig, ax = build_profile_figure(inp, fres, sres)
    fig.canvas.draw()
    labels = sorted((t for t in ax.texts if t.get_rotation() == 90), key=lambda t: t.get_position()[0])
    boxes = [t.get_window_extent() for t in labels]
    frame = ax.get_window_extent()
    assert all(a.x1 < b.x0 for a, b in zip(boxes, boxes[1:]))
    assert boxes[0].x0 >= frame.x0 and boxes[-1].x1 <= frame.x1
    sections = sorted(fres.sections, key=lambda s: s.section.x)         # sıra değişmez
    assert [t.get_text() for t in labels] == [f"{s.section.name} · {s.status}" for s in sections]
    lines = [line for line in ax.lines if line.get_linestyle() == "--"]
    for s, t in zip(sections, labels):          # çizgi kesitten başlar, etiketinde biter
        x, place = 1000 * s.section.x, t.get_position()[0]
        assert any(line.get_xdata()[0] == pytest.approx(x) and line.get_xdata()[-1] == pytest.approx(place)
                   for line in lines), s.section.name
        if all(abs(x - 1000 * o.section.x) > 25 for o in sections if o is not s):
            assert place == pytest.approx(x)    # kalabalık olmayan yerde etiket kaymaz
    plt.close(fig)

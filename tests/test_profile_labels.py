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


def test_smith_labels_do_not_overlap():
    inp, _, fres, _, _ = run(cad_data())        # x = 215 ve x = 260 aynı noktada
    fig, ax = build_smith_figure(inp, fres)
    fig.canvas.draw()
    boxes = [t.get_window_extent() for t in ax.texts]
    assert all(not a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    joined = " ".join(t.get_text() for t in ax.texts)
    assert all(s.section.name in joined for s in fres.sections)
    plt.close(fig)

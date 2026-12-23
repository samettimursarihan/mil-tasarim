import math

import pytest

cq = pytest.importorskip("cadquery")

from shaft_sizing.cad_model import Keyway, build_shaft, create_step_model, keyways_from_selection  # noqa: E402
from shaft_sizing.input_loader import load_input  # noqa: E402
from tests.test_cad_input import cad_data, run  # noqa: E402
from tests.test_fatigue import stepped_data  # noqa: E402
from tests.test_selection import EXAMPLES, design_data  # noqa: E402

REL = 1e-3  # %0,1


@pytest.fixture(scope="module")
def cad():
    inp, _, _, sres, _ = run(cad_data())
    keyways, warnings = keyways_from_selection(sres)
    assert warnings == ()
    return inp, sres, keyways


def volume(shape):
    return shape.val().Volume()


def test_steps_only(cad):
    inp, *_ = cad
    assert volume(build_shaft(inp.fatigue.steps)) == pytest.approx(192_265.5, rel=REL)


def test_steps_with_keyways(cad):
    inp, _, keyways = cad
    assert volume(build_shaft(inp.fatigue.steps, keyways=keyways)) == pytest.approx(191_103.5, rel=REL)


@pytest.mark.parametrize("index, expected", [(0, 622.2), (1, 539.8)])
def test_each_keyway_volume(cad, index, expected):
    inp, _, keyways = cad
    diff = volume(build_shaft(inp.fatigue.steps)) - volume(build_shaft(inp.fatigue.steps, keyways=(keyways[index],)))
    assert diff == pytest.approx(expected, rel=REL)


def test_fillet_volume(cad):
    # Halka: (r² − πr²/4) alanı; Pappus ile ağırlık merkezi yarıçapı R + r·(10 − 3π)/(12 − 3π)
    inp, *_ = cad
    small = {0.015: 12.5, 0.120: 15.0, 0.185: 12.5, 0.215: 11.0}
    expected = 0.0
    for f in inp.cad.fillets:
        r = f.radius * 1e3
        big_r = next(v for k, v in small.items() if math.isclose(k, f.x))
        centroid = big_r + r * (10 - 3 * math.pi) / (12 - 3 * math.pi)
        expected += 2 * math.pi * centroid * r * r * (1 - math.pi / 4)
    diff = volume(build_shaft(inp.fatigue.steps, inp.cad.fillets)) - volume(build_shaft(inp.fatigue.steps))
    assert diff == pytest.approx(expected, rel=REL)


def test_chamfer_volume(cad):
    inp, *_ = cad
    c = inp.cad.chamfer * 1e3
    expected = sum(math.pi * (r * r * c - c / 3 * (r * r + r * (r - c) + (r - c) ** 2)) for r in (12.5, 11.0))
    diff = volume(build_shaft(inp.fatigue.steps)) - volume(build_shaft(inp.fatigue.steps, chamfer=inp.cad.chamfer))
    assert diff == pytest.approx(expected, rel=REL)


def test_full_model_and_step_roundtrip(cad, tmp_path):
    inp, sres, _ = cad
    path = tmp_path / "Türkçe ğşı" / "mil.step"
    model = create_step_model(inp, sres, path)
    assert model.volume * 1e9 == pytest.approx(191_154.0, rel=REL)
    assert model.mass == pytest.approx(1.5006, rel=REL)

    copy = tmp_path / "mil.step"
    copy.write_bytes(path.read_bytes())
    shape = cq.importers.importStep(str(copy))
    assert shape.solids().size() == 1
    solid = shape.solids().val()
    assert solid.isValid()
    assert solid.Volume() == pytest.approx(model.volume * 1e9, rel=1e-6)
    bb = solid.BoundingBox()
    assert (bb.xmin, bb.xmax) == pytest.approx((-10, 290), abs=0.01)
    assert (bb.ymin, bb.ymax, bb.zmin, bb.zmax) == pytest.approx((-17.5, 17.5, -17.5, 17.5), abs=0.01)
    assert "SI_UNIT(.MILLI.,.METRE.)" in path.read_text(encoding="utf-8", errors="replace").replace(" ", "")


def test_keyway_position_and_depth(cad):
    inp, _, keyways = cad
    shaft = build_shaft(inp.fatigue.steps, keyways=keyways).val()
    inside = lambda x, y, z: shaft.isInside(cq.Vector(x, y, z), 1e-6)  # noqa: E731
    # Dişli yuvası: x 89…111, taban z = 15 − 4 = 11, yalnız +Z tarafında
    assert not inside(100, 0, 11.05) and inside(100, 0, 10.95)
    assert inside(100, 0, -14.9)
    assert not inside(89.1, 0, 14) and inside(88.9, 0, 14)
    assert inside(89.1, 3.9, 14)            # form A: köşe yuvarlak
    # Kaplin yuvası: taban z = 11 − 3,5 = 7,5
    assert not inside(260, 0, 7.55) and inside(260, 0, 7.45)


def test_form_b_keyway_has_square_ends(cad):
    inp, _, keyways = cad
    k = keyways[0]
    square = Keyway(k.x, k.width, k.length, k.depth, "B")
    shaft = build_shaft(inp.fatigue.steps, keyways=(square,)).val()
    assert not shaft.isInside(cq.Vector(89.1, 3.9, 13.5), 1e-6)
    r, b, t = 15.0, 8.0, 4.0
    area = r * r * math.asin(b / 2 / r) + b / 2 * math.sqrt(r * r - b * b / 4) - b * (r - t)
    diff = volume(build_shaft(inp.fatigue.steps)) - shaft.Volume()
    assert diff == pytest.approx(area * 22, rel=REL)


def test_without_keys_and_without_cad(tmp_path):
    inp = load_input(EXAMPLES / "kademeli.yaml")        # keys ve cad yok
    model = create_step_model(inp, None, tmp_path / "a.step")
    assert model.volume * 1e9 == pytest.approx(192_265.5, rel=REL)
    assert model.density == 7850
    assert "cad" not in stepped_data() and "cad" not in design_data()


def test_key_without_valid_length_has_no_keyway(tmp_path):
    data = cad_data()
    data["keys"][0]["p_hub_allow_mpa"] = 5
    inp, _, _, sres, _ = run(data)
    model = create_step_model(inp, sres, tmp_path / "a.step")
    assert len(model.warnings) == 1 and "Dişli federi" in model.warnings[0]

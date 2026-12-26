"""Yuvanın köşesi, pinyonun helis yönü, STEP hacim sınırı ve yarıda kalan çizimler."""
import math

import matplotlib.pyplot as plt
import numpy as np
import pytest

import gear_sizing.pipeline as gear_pipeline
import shaft_sizing.pipeline as shaft_pipeline
from gear_sizing import cad_model
from gear_sizing.cad_model import CadError, build_gear, create_gear_step, helix_twist
from gear_sizing.input_loader import parse_gear_input
from gear_sizing.pdf_report import create_gear_pdf
from gear_sizing.profile import bore_outline
from gear_sizing.report import print_gear_report, shaft_inputs
from shaft_sizing.input_loader import InputError, load_input
from tests.disli_ornekleri import EXAMPLES, case, changed, design, example

close = lambda value: pytest.approx(value, rel=1e-5)  # noqa: E731
CORNER = dict(module_mm=0.5, teeth=[95, 190], width_mm=10, power_kw=0.1, keyway=[True, False])
MESSAGE = ("pinyon gövdesi: feder yuvasının köşesi diş dibine ulaşıyor (23,14 mm ≥ 23,12 mm); deliği küçültün, modülü "
           "büyütün ya da pinyonu mille tek parça yapın")


def lines(data):
    out = []
    print_gear_report(design(data), out.append)
    return out


# ------------------------------------------------------------------ yuvanın köşesi

def test_keyway_corner_at_the_root():
    data = changed(example("duz"), bore_mm=[38.1, 0], **CORNER)
    d = design(data)
    r = d.result
    assert (r.rim[0], r.rim[0] / r.tooth_height) == (close(0.775), close(0.688889)) and r.df[0] / 2 == close(23.125)
    assert (r.y_b, r.s_f) == (close((2.40082, 1)), close((4.1278, 9.84104)))
    assert r.mass[0] is None and r.mass[1] == close(0.555782)
    assert d.status == "YETERSİZ" and r.failures == (MESSAGE,)
    report = lines(data)
    assert ("    yuvanın köşesi = √[(delik/2 + t2)² + (b/2)²] = √[(38,1/2 + 3,3)² + (12/2)²] = 23,1414 mm ≥ df/2 = 23,1250 mm"
            " → YETERSİZ") in report
    assert "    m = –: feder yuvasının köşesi diş dibine ulaşıyor" in report
    assert not any("gövde ince" in line for line in report)


def test_corner_just_inside_the_root():
    data = changed(example("duz"), bore_mm=[37.9, 0], **CORNER)
    d = design(data)
    assert (d.result.y_b, d.result.s_f) == (close((1.69389, 1)), close((5.8505, 9.84104)))
    assert d.status == "UYGUN" and d.result.mass == close((0.0474425, 0.555782))
    assert not any("yuvanın köşesi =" in line for line in lines(data))


def test_low_rim_keeps_its_own_reason():
    """sR/h ≤ 0,5 iken köşe de diş dibini aşsa gerekçe eskisidir."""
    r = design(changed(example("duz"), module_mm=2, teeth=[20, 40], bore_mm=[28.2, 0], keyway=[True, False])).result
    assert r.corner == (True, False) and r.mass[0] is None
    text = [f for f in r.failures if "gövde" in f]
    assert len(text) == 1 and "sR = 0,10 mm ≤ 0,5·h = 2,25 mm" in text[0] and "köşe" not in text[0]


def test_module_selection_skips_the_corner(monkeypatch):
    """Yalnız yuvanın köşesi yüzünden elenen modül seçilmez, raporda nedeni görünür."""
    monkeypatch.setattr("gear_sizing.design.MODULE_SERIES", (0.5, 0.55))
    data = changed(example("duz"), bore_mm=[38.1, 0], **{**CORNER, "module_mm": "auto"})
    d = design(data)
    assert [c.module for c in d.candidates] == [0.5, 0.55] and d.result is d.candidates[1]
    assert d.candidates[0].failures == (MESSAGE,)
    text = [line for line in lines(data) if "0,5 mm" in line and "köşe" in line]
    assert len(text) == 1, text
    monkeypatch.setattr("gear_sizing.design.MODULE_SERIES", (0.5,))         # hiçbiri yetmese de nedeni yazılır
    assert design(data).result is None and text[0] in lines(data) and "Serideki hiçbir modül yetmiyor." in lines(data)


def test_mass_with_a_small_rim():
    d = design(changed(example("duz"), bore_mm=[50, 0]))
    assert d.result.rim[0] == close(1.25) and d.status == "YETERSİZ" and d.result.mass == close((0.193107, 6.16938))


def test_keyway_outline_follows_the_bore():
    """İki köşe dışındaki bütün noktalar delik dairesindedir."""
    d = design(case("delikli"))
    for i, (bore, width, depth) in enumerate(((28, 8, 3.3), (42, 12, 3.3))):
        x, y = bore_outline(d.inp, d.result, i)
        x = x - (0, d.result.center_distance)[i]
        corner = np.hypot(x, y) > bore / 2 + 1e-9
        assert np.abs(np.hypot(x, y)[~corner] - bore / 2).max() < 1e-9 and (~corner).sum() > 20
        corners = {(round(a, 9), round(b, 9)) for a, b in zip(x[corner], y[corner])}
        assert corners == {(-width / 2, bore / 2 + depth), (width / 2, bore / 2 + depth)}


# ------------------------------------------------------------------ helis yönü

def test_pinion_hand_changes_only_the_direction():
    right, left = design(example("delikli")), design(changed(example("delikli"), pinion_hand="left"))
    assert right.inp.pinion_hand == "right" and left.inp.pinion_hand == "left" and left.result == right.result
    for i in (0, 1):
        assert helix_twist(left.inp, left.result, i) == -helix_twist(right.inp, right.result, i) != 0
    assert "β = 12° (pinyon sağ, çark sol)" in "\n".join(lines(example("delikli")))
    text = "\n".join(lines(changed(example("delikli"), pinion_hand="left")))
    assert "β = 12° (pinyon sol, çark sağ)" in text and "(pinyon sağ" not in text


def test_pinion_hand_does_nothing_on_a_spur_gear():
    assert lines(changed(example("duz"), pinion_hand="left")) == lines(example("duz"))
    assert not any(line.split()[:1] == ["hand"] for line in lines(example("duz")))


@pytest.mark.parametrize("value", ["sağ", True, 1, ["left"]])
def test_invalid_hand(value):
    with pytest.raises(InputError, match="gear_pair.pinion_hand"):
        parse_gear_input(changed(example("helis"), pinion_hand=value))


def test_hand_in_the_pdf(tmp_path):
    fitz = pytest.importorskip("fitz")
    for hand, text in (("right", "(pinyon sağ, çark sol)"), ("left", "(pinyon sol, çark sağ)")):
        path = tmp_path / f"{hand}.pdf"
        create_gear_pdf(design(changed(example("helis"), pinion_hand=hand)), (), path)
        with fitz.open(path) as pdf:
            assert text in " ".join(" ".join(page.get_text() for page in pdf).split())


def test_table_of_shaft_inputs():
    names = [row[0] for row in shaft_inputs(design(example("delikli")))]
    assert names == ["power_kw", "speed_rpm", "hand", "pitch_diameter_mm", "pressure_angle_deg", "helix_angle_deg"]
    assert [row[0] for row in shaft_inputs(design(example("duz")))] == [n for n in names if n != "hand"]


# ------------------------------------------------------------------ STEP

def deviation(data, i):
    pair = design(data)
    solid = build_gear(pair.inp, pair.result, i)
    return abs(solid.Volume() / (pair.result.area[i] * pair.result.width) - 1)


@pytest.mark.parametrize("fields, expected", [
    (dict(teeth=[14, 37], module_mm=1.5, width_mm=9.8, helix_angle_deg=11.3, profile_shift=[0.1, 0.14], bore_mm=[0, 29.6]),
     1.26e-4),
    (dict(teeth=[9, 19], module_mm=1.5, width_mm=25.8, helix_angle_deg=0.96, profile_shift=[0.5, 0]), 1.81e-4),
    (dict(teeth=[8, 18], module_mm=3, width_mm=60.8, helix_angle_deg=1.37, profile_shift=[0.51, 0]), 1.87e-4)])
def test_small_helical_pinions(fields, expected, tmp_path):
    """Burulan yüzey CAD çekirdeğinde yaklaşık kurulur: hacim 1e-4'ten çok sapar ama model doğrudur."""
    pytest.importorskip("cadquery")
    data = {"gear_pair": dict(power_kw=1, speed_rpm=900, quality=7, application_factor=1.25,
                              materials=["16MnCr5", "GG-25"], **fields)}
    assert deviation(data, 0) == pytest.approx(expected, abs=6e-7)
    pair = design(data)
    assert create_gear_step(pair.inp, pair.result, tmp_path / "a.step").path.is_file()


def test_left_hand_model(tmp_path):
    cq = pytest.importorskip("cadquery")
    pair = design(changed(example("delikli"), pinion_hand="left"))
    inp, r = pair.inp, pair.result
    model = create_gear_step(inp, r, tmp_path / "a.step")
    assert model.volumes == pytest.approx((45978.7, 1043048.1), rel=1e-4)
    pinion, wheel = sorted(cq.importers.importStep(str(model.path)).solids().vals(), key=lambda s: s.Volume())

    def inside(solid, radius, angle, center=0.0):
        return solid.isInside(cq.Vector(center + radius * math.cos(angle), radius * math.sin(angle), 17.5), 1e-6)
    turn = 17.5 * math.tan(math.radians(12)) / (r.d[0] / 2)
    tip, half = r.da[0] / 2 - 0.1, math.pi / 19
    assert inside(pinion, tip, -turn) and not inside(pinion, tip, -turn + half)
    gap, tip, half = math.pi + turn * 19 / 78, r.da[1] / 2 - 0.1, math.pi / 78
    assert not inside(wheel, tip, gap, 125) and inside(wheel, tip, gap + half, 125)


class FakeSolid:
    def __init__(self, valid, volume):
        self.valid, self.volume = valid, volume

    def isValid(self):  # noqa: N802
        return self.valid

    def Volume(self):  # noqa: N802
        return self.volume

    def Solids(self):  # noqa: N802
        return self.parts


@pytest.mark.parametrize("parts, ok", [([True], True), ([False], False), ([True, True], False), ([], False)])
def test_only_one_valid_solid_is_accepted(monkeypatch, parts, ok):
    """Tek ama geçersiz katı da, birden çok geçerli katı da reddedilir."""
    cq = pytest.importorskip("cadquery")
    pair = design(example("duz"))
    volume = pair.result.area[0] * pair.result.width
    solid = FakeSolid(True, volume)
    solid.parts = [FakeSolid(valid, volume) for valid in parts]
    monkeypatch.setattr(cq.Solid, "extrudeLinear", lambda *_, **__: solid)
    if ok:
        assert build_gear(pair.inp, pair.result, 0) is solid.parts[0]
    else:
        with pytest.raises(CadError, match=rf"tek ve geçerli bir katı değil \(pinyon, katı sayısı: {len(parts)}\)"):
            build_gear(pair.inp, pair.result, 0)


def test_volume_limit():
    assert cad_model.VOLUME_TOL == 5e-4


# ------------------------------------------------------------------ yarıda kalan çizim

@pytest.mark.parametrize("kind", ["mil", "dişli"])
def test_figures_are_closed_when_the_file_cannot_be_written(kind, tmp_path):
    kept = plt.figure()                      # başkasının açık şekli kapatılmaz
    blocked = tmp_path / "dosya"
    blocked.write_text("", encoding="utf-8")
    if kind == "mil":
        inp = load_input(EXAMPLES.parent / "tasarim_cad.yaml")
        with pytest.raises(OSError):
            shaft_pipeline.create_plots(shaft_pipeline.Analysis(inp), blocked, "ad")
    else:
        with pytest.raises(OSError):
            gear_pipeline.create_plots(design(example("duz")), blocked, "ad")
    assert plt.get_fignums() == [kept.number]
    plt.close(kept)
    if kind == "dişli":                      # kilit bırakılmıştır, sonraki çizim çalışır
        assert len(gear_pipeline.create_plots(design(example("duz")), tmp_path, "ad")) == 3
        assert not plt.get_fignums()

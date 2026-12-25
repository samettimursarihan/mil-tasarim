"""Dişli çiftinin STEP modeli: katılar, adlar, hacimler, yerler, helis yönleri (cadquery yoksa atlanır)."""
import math

import pytest

cq = pytest.importorskip("cadquery")

from gear_sizing import cad_model  # noqa: E402
from gear_sizing.cad_model import CadError, build_gear, check_volume, create_gear_step, helix_twist  # noqa: E402
from gear_sizing.step_worker import generate_gear_step  # noqa: E402
from tests.disli_ornekleri import case, changed, design, example  # noqa: E402

VOLUMES = {"duz": (83504.5, 785908.7), "helis": (226901.0, 2015247.7), "modul": (324464.9, 6153646.3),
           "delikli": (45978.7, 1043048.1)}


SHARP_TIP = 1.1275915973709587             # z = 14'te diş başının sivrildiği x


def solids_of(path):
    return cq.importers.importStep(str(path)).solids().vals()


def inside(solid, radius, angle, z, center=0.0):
    return solid.isInside(cq.Vector(center + radius * math.cos(angle), radius * math.sin(angle), z), 1e-6)


@pytest.fixture(scope="module")
def bored(tmp_path_factory):
    """delikli örneğinin modeli ve geri okunan katıları."""
    pair = design(case("delikli"))
    path = tmp_path_factory.mktemp("step") / "Türkçe ğşı" / "çift.step"
    model = create_gear_step(pair.inp, pair.result, path)
    copy = path.parent.parent / "cift.step"
    copy.write_bytes(path.read_bytes())
    return pair, model, copy, sorted(solids_of(copy), key=lambda s: s.Volume())


def test_two_valid_solids_with_names(bored):
    _, model, copy, solids = bored
    assert len(solids) == 2 and all(s.isValid() for s in solids)
    assert [s.Volume() for s in solids] == pytest.approx(model.volumes, rel=1e-6)
    assert model.volumes == pytest.approx(VOLUMES["delikli"], rel=1e-4)
    assert model.masses == pytest.approx((0.360933, 8.18793), rel=1e-4) and model.warnings == ()
    text = copy.read_text(encoding="utf-8", errors="replace")
    for name in ("disli_cifti", "pinyon", "cark"):
        assert f"PRODUCT('{name}'" in text
    assert "SI_UNIT(.MILLI.,.METRE.)" in text.replace(" ", "")


def test_places(bored):
    pinion, wheel = (s.BoundingBox() for s in bored[3])
    assert (pinion.xmin, pinion.xmax, pinion.zmin, pinion.zmax) == pytest.approx((-27.64, 27.64, 0, 35), abs=0.01)
    assert (wheel.xmin + wheel.xmax) / 2 == pytest.approx(125, abs=0.01)
    assert (wheel.xmax - wheel.xmin, wheel.zmin, wheel.zmax) == pytest.approx((204.651, 0, 35), abs=0.02)


def test_bore_is_a_cylinder_with_a_keyway(bored):
    for solid, radius, center, width, depth in zip(bored[3], (14, 21), (0, 125), (8, 12), (3.3, 3.3)):
        cylinders = [f for f in solid.Faces() if f.geomType() == "CYLINDER"]
        assert any(f._geomAdaptor().Cylinder().Radius() == pytest.approx(radius, abs=1e-6) for f in cylinders)
        for z in (0.1, 17, 34.9):        # yuva bütün genişlikte, yalnız +y'de
            point = lambda x, y: solid.isInside(cq.Vector(center + x, y, z), 1e-6)  # noqa: E731, B023
            assert not point(0, radius + depth - 0.05) and point(0, radius + depth + 0.05)
            assert not point(width / 2 - 0.05, radius + 1) and point(width / 2 + 0.05, radius + 1)
            assert point(0, -radius - 0.05) and not point(0, -radius + 0.05)


def test_helices_stay_in_mesh(bored):
    """Pinyon sağ helis: +z'ye giderken diş saat yönünün tersine döner; çark ters yönde, aynı çevre yolunu alır."""
    pair, _, _, (pinion, wheel) = bored
    inp, r = pair.inp, pair.result
    turn = 35 * math.tan(math.radians(12)) / (r.d[0] / 2)
    assert (helix_twist(inp, r, 0), helix_twist(inp, r, 1)) == pytest.approx((turn, -turn * 19 / 78))
    for part in (0.01, 0.5, 0.99):
        z, axis = 35 * part, turn * part
        tip, half = r.da[0] / 2 - 0.1, math.pi / 19
        assert inside(pinion, tip, axis, z) and not inside(pinion, tip, axis + half, z)
        gap = math.pi - axis * 19 / 78          # çarkın pinyona bakan boşluğu
        tip, half = r.da[1] / 2 - 0.1, math.pi / 78
        assert not inside(wheel, tip, gap, z, 125) and inside(wheel, tip, gap + half, z, 125)


@pytest.mark.parametrize("name", ["duz", "helis", "modul"])
def test_volumes(name, tmp_path):
    pair = design(case(name))
    model = create_gear_step(pair.inp, pair.result, tmp_path / "a.step")
    assert model.volumes == pytest.approx(VOLUMES[name], rel=1e-4)
    assert model.masses == pytest.approx(pair.result.mass, rel=1e-4) and model.warnings == ()


@pytest.mark.parametrize("name", ["D3", "D12", "D18"])
def test_undercut_and_other_tools(name):
    pair = design(case(name))
    for i in (0, 1):
        assert build_gear(pair.inp, pair.result, i).Volume() == pytest.approx(pair.result.area[i] * pair.result.width, rel=1e-4)


def test_interference_is_reported(tmp_path):
    pair = design(case("D9"))
    model = create_gear_step(pair.inp, pair.result, tmp_path / "a.step")
    assert model.warnings == ("Girişim var; modelde dişler birbirinin içine girer.",)


def test_wrong_volume_stops_the_model(monkeypatch, tmp_path):
    check_volume("pinyon", 1000.49, 1000)
    with pytest.raises(CadError, match=r"pinyon: 1000,6 mm³, beklenen 1000,0 mm³"):
        check_volume("pinyon", 1000.6, 1000)
    monkeypatch.setattr(cad_model, "net_area", lambda area, *_: area * 1.001)
    pair = design(case("duz"))
    with pytest.raises(CadError, match="hacmi beklenenden farklı"):
        create_gear_step(pair.inp, pair.result, tmp_path / "a.step")
    assert list(tmp_path.iterdir()) == []


def test_no_model_without_a_body(tmp_path):
    nothing, broken = design(case("D14")), design(case("G3"))
    with pytest.raises(CadError, match="hiçbir modül yetmediği"):
        create_gear_step(nothing.inp, nothing.result, tmp_path / "a.step")
    with pytest.raises(CadError, match="pinyon deliği ya da feder yuvası diş dibine ulaşıyor"):
        create_gear_step(broken.inp, broken.result, tmp_path / "a.step")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("gap", [1e-10, 1e-8, 1e-6, 1e-5, 1e-4])
def test_very_short_arcs(gap):
    """Takım ucu tam yuvarlağa, pinyonun başı sivriye çok yakın: dip ve baş yayları neredeyse yok."""
    pair = design(changed(example("duz"), tool={"tip_radius": 0.4719106158290616 - gap}, teeth=[14, 61],
                          profile_shift=[SHARP_TIP - gap, 0]))
    for i in (0, 1):
        build_gear(pair.inp, pair.result, i)


def test_keyway_corner_through_the_root(tmp_path):
    """sR > 0 olsa da yuvanın köşesi diş dibini aşabilir."""
    pair = design(changed(example("duz"), module_mm=2, teeth=[20, 40], bore_mm=[28.2, 0], keyway=[True, False]))
    assert pair.result.rim[0] == pytest.approx(0.1)
    with pytest.raises(CadError, match=r"pinyon deliği ya da feder yuvası diş dibine ulaşıyor \(yuvanın köşesinde\)"):
        create_gear_step(pair.inp, pair.result, tmp_path / "a.step")


def test_kernel_error_is_a_turkish_message(monkeypatch, tmp_path):
    def broken(*_):
        raise RuntimeError("StdFail_NotDone")
    monkeypatch.setattr(cad_model, "build_gear", broken)
    pair = design(case("duz"))
    with pytest.raises(CadError, match=r"CAD çekirdeği hata verdi \(RuntimeError\)"):
        create_gear_step(pair.inp, pair.result, tmp_path / "a.step")


def test_separate_process(tmp_path):
    data = changed(example("duz"), teeth=[14, 17], profile_shift=[0.3, 0.2], width_mm=10, bore_mm=[14, 0], keyway=[True, False])
    target = tmp_path / "ğş" / "cift.step"
    model = generate_gear_step(data, target)
    r = design(data).result
    assert model.path == target.resolve() and model.masses == pytest.approx(r.mass, rel=1e-4) and model.warnings == ()
    assert [p.name for p in target.parent.iterdir()] == ["cift.step"]

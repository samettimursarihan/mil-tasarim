import math
from pathlib import Path

import pytest
import yaml

from shaft_sizing.assembly import AxialSpan, DesignError, fits_in_step, overlaps
from shaft_sizing.bearings import select_bearing
from shaft_sizing.calculations import analyze_shaft
from shaft_sizing.fatigue import analyze_fatigue
from shaft_sizing.fatigue_report import print_fatigue_report
from shaft_sizing.input_loader import load_bearing_catalog, load_input, parse_input
from shaft_sizing.keys import KEY_TABLE, next_standard_length, select_key
from shaft_sizing.models import KeyInput, ShaftStep
from shaft_sizing.selection import analyze_selection
from shaft_sizing.selection_report import print_selection_report

REL = 1e-3  # %0,1
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
CATALOG = load_bearing_catalog(Path(__file__).resolve().parent.parent / "shaft_sizing" / "data" / "bearing_catalog.yaml")


def design_data():
    with (EXAMPLES / "tasarim.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def run(data):
    inp = parse_input(data, base_dir=EXAMPLES)
    res = analyze_shaft(inp)
    fres = analyze_fatigue(inp, res)
    return inp, res, fres, analyze_selection(inp, res, fres)


def bearing(sres, label):
    return next(b for b in sres.bearings if b.label == label)


def key(sres, location):
    return next(k for k in sres.keys if k.spec.location == location)


@pytest.fixture(scope="module")
def design():
    inp = load_input(EXAMPLES / "tasarim.yaml")
    res = analyze_shaft(inp)
    fres = analyze_fatigue(inp, res)
    return inp, res, fres, analyze_selection(inp, res, fres)


# ------------------------------------------------------------------ beklenen değerler

def test_bearings_reference(design):
    *_, sres = design
    for label in ("A", "B"):
        b = bearing(sres, label)
        assert b.life_mrev == pytest.approx(1200, rel=REL)
        assert b.c_required == pytest.approx(5399, rel=REL)
        assert b.selected.name == "6005"
        assert b.life_hours == pytest.approx(214_100, rel=REL)
        assert b.s0 == pytest.approx(12.89, rel=REL)
        assert b.status == "UYGUN"


def test_bearings_long_life_selects_6205():
    data = design_data()
    data["bearings_design"]["life_hours"] = 300_000
    *_, sres = run(data)
    for label in ("A", "B"):
        b = bearing(sres, label)
        assert b.selected.name == "6205"
        assert b.life_hours == pytest.approx(411_900, rel=REL)


def test_gear_key(design):
    *_, sres = design
    k = key(sres, "gear")
    assert (k.size.b * 1e3, k.size.h * 1e3) == pytest.approx((8, 7))
    assert k.l_required * 1e3 == pytest.approx(12.06, rel=REL)
    assert k.length * 1e3 == pytest.approx(22)
    assert k.status == "UYGUN"


def test_coupling_key(design):
    *_, sres = design
    k = key(sres, "coupling")
    assert (k.size.b * 1e3, k.size.h * 1e3) == pytest.approx((6, 6))
    assert k.l_required * 1e3 == pytest.approx(19.38, rel=REL)
    assert k.length * 1e3 == pytest.approx(28)
    assert k.status == "UYGUN"


@pytest.mark.parametrize("size", KEY_TABLE, ids=lambda s: f"{s.b * 1e3:g}x{s.h * 1e3:g}")
def test_key_table_groove_depths(size):
    """DIN 6885-1: yuva derinliklerinin toplamı feder yüksekliğinden 0,3 mm fazladır."""
    assert (size.t1 + size.t2) * 1e3 == pytest.approx(size.h * 1e3 + 0.3, abs=1e-9)


def test_key_40_mm_shaft_200_nm():
    spec = KeyInput("Feder", "gear", hub_width=0.090, form="A", p_shaft_allow=100e6, p_hub_allow=60e6, tau_allow=80e6)
    k = select_key(spec, 0.060, 200.0, (ShaftStep(0.0, 0.120, 0.040),))
    assert (k.size.b * 1e3, k.size.h * 1e3, k.size.t2 * 1e3) == pytest.approx((12, 8, 3.3))
    assert k.length * 1e3 == pytest.approx(63)
    assert k.status == "UYGUN"


def test_catalog_6008_static_load():
    spec = next(b for b in CATALOG if b.name == "6008")
    assert (spec.dynamic_load, spec.static_load) == pytest.approx((17800, 11000))


def test_actual_key_stresses_within_allowables(design):
    *_, sres = design
    for k in sres.keys:
        assert k.p_shaft <= k.spec.p_shaft_allow
        assert k.p_hub <= k.spec.p_hub_allow
        assert k.tau <= k.spec.tau_allow


def test_section_x260(design):
    *_, fres, _ = design
    sec = next(s for s in fres.sections if math.isclose(s.section.x, 0.26, abs_tol=1e-12))
    assert sec.section.beta_k == pytest.approx(1.6)
    assert sec.governing.moment == 0.0
    assert math.isinf(sec.governing.stress.safety_fatigue)
    assert sec.governing.stress.safety_yield == pytest.approx(7.458, rel=REL)


# ------------------------------------------------------------------ montaj ve çakışma

def test_mounting_directions_and_overall(design):
    *_, sres = design
    assert sres.mount_side("Yatak A") == "sol"
    assert sres.mount_side("Dişli") == "sol"
    assert sres.mount_side("Yatak B") == "sağ"
    assert sres.mount_side("Kaplin") == "sağ"
    assert sres.collisions == ()
    assert sres.coverage_warnings == ()
    assert sres.overall_status == "UYGUN"


def test_last_step_30_bearing_b_cannot_be_mounted():
    data = design_data()
    data["fatigue"]["steps"][4]["diameter_mm"] = 30
    inp, _, _, sres = run(data)
    m = next(m for m in sres.mounting if m.label == "Yatak B")
    assert m.side is None
    assert m.status == "YETERSİZ"
    assert sres.overall_status.startswith("YETERSİZ")
    lines = []
    print_selection_report(inp, sres, out=lines.append)
    assert any("Yatak B" in ln and "monte edilemez" in ln for ln in lines)


def test_gear_hub_collides_with_bearing():
    # Dişli x = 20 mm, göbek 0…40 mm; A yatağı rulmanı −6…6 mm → çakışma
    data = design_data()
    data["gear"]["x_mm"] = 20
    data["fatigue"]["steps"][0]["end_mm"] = 50
    data["fatigue"]["steps"][1]["start_mm"] = 50
    inp, _, _, sres = run(data)
    assert len(sres.collisions) == 1
    a, b = sres.collisions[0]
    assert {a.label, b.label} == {"Yatak A rulmanı (6005)", "Dişli göbeği"}
    assert sres.overall_status.startswith("YETERSİZ")
    lines = []
    print_selection_report(inp, sres, out=lines.append)
    assert any("ÇAKIŞMA: Yatak A rulmanı (6005) ile Dişli göbeği" in ln for ln in lines)


def test_hub_touching_step_boundary_fits(design):
    # Dişli göbeği 80…120 mm, kademe 15…120 mm: sınıra tam değiyor → sığar
    *_, sres = design
    k = key(sres, "gear")
    assert k.hub_end == pytest.approx(0.120)
    assert k.seat.end == pytest.approx(0.120)
    assert k.status == "UYGUN"


def test_fit_and_overlap_tolerance():
    step = ShaftStep(0.015, 0.120, 0.030)
    assert fits_in_step(step, 0.080, 0.120)
    assert fits_in_step(step, 0.080, 0.120 + 0.5e-9)
    assert not fits_in_step(step, 0.080, 0.120 + 2e-9)
    assert not overlaps(AxialSpan("a", 0.0, 0.010), AxialSpan("b", 0.010, 0.020))          # uç uca
    assert not overlaps(AxialSpan("a", 0.0, 0.010 + 0.5e-9), AxialSpan("b", 0.010, 0.020))
    assert overlaps(AxialSpan("a", 0.0, 0.010 + 2e-9), AxialSpan("b", 0.010, 0.020))


# ------------------------------------------------------------------ YETERSİZ durumları

def test_bearing_does_not_fit_step():
    # A yatağının kademesi 8 mm genişliğe indirildi: en dar rulman 12 mm → sığmaz
    data = design_data()
    data["fatigue"]["steps"][0].update({"start_mm": -4, "end_mm": 4})
    data["fatigue"]["steps"][1]["start_mm"] = 4
    *_, sres = run(data)
    b = bearing(sres, "A")
    assert b.selected is None
    assert b.status == "YETERSİZ"
    assert "kademeye sığan rulman yok" in b.reasons[0]
    assert sres.overall_status.startswith("YETERSİZ")


def test_bearing_capacity_insufficient():
    data = design_data()
    data["bearings_design"]["life_hours"] = 1e7
    *_, sres = run(data)
    b = bearing(sres, "A")
    assert b.selected is None
    assert "C yetersiz" in b.reasons[0]


def test_key_longer_than_hub():
    data = design_data()
    data["keys"][0]["hub_width_mm"] = 20     # L = 22 mm ≥ 20 mm
    *_, sres = run(data)
    k = key(sres, "gear")
    assert k.status == "YETERSİZ"
    assert "göbek genişliğinden" in k.reasons[0]


def test_key_exceeds_lmax():
    data = design_data()
    data["keys"][0]["p_hub_allow_mpa"] = 5
    *_, sres = run(data)
    k = key(sres, "gear")
    assert k.length is None
    assert k.status == "YETERSİZ"
    assert "Lmax" in k.reasons[0]


def test_bearing_unloaded():
    b = select_bearing("A", 0.0, 0.0, (ShaftStep(-0.01, 0.015, 0.025),), CATALOG, 1000, 20000)
    assert b.unloaded
    assert b.c_required == 0.0
    assert b.selected.name == "6005"
    assert math.isinf(b.life_hours) and math.isinf(b.s0)
    assert b.status == "UYGUN"


def test_bearing_static_safety_below_one():
    """6005'in C'si yeter ama s0'ı yetmez: s0'ı yeten en küçük rulman, o da yoksa C0'ı en büyük olan."""
    for force, name, s0, status in ((7000.0, "6205", 1.1143, "UYGUN"), (12000.0, "6305", 0.9667, "YETERSİZ")):
        b = select_bearing("A", 0.0, force, (ShaftStep(-0.01, 0.015, 0.025),), CATALOG, 1000, 1)
        assert b.selected.name == name
        assert b.s0 == pytest.approx(s0, rel=REL)
        assert b.status == status


# ------------------------------------------------------------------ hatalar

def test_bore_not_in_catalog():
    data = design_data()
    data["fatigue"]["steps"][0]["diameter_mm"] = 22
    with pytest.raises(DesignError, match=r"Ø22 mm için katalogda rulman yok.*20, 25, 30, 35, 40"):
        run(data)


@pytest.mark.parametrize("step_index, diameter", [(4, 10), (1, 55)])
def test_key_diameter_outside_table(step_index, diameter):
    data = design_data()
    data["fatigue"]["steps"][step_index]["diameter_mm"] = diameter
    with pytest.raises(DesignError, match="feder tablosunun dışında"):
        run(data)


def test_hub_does_not_fit_step():
    data = design_data()
    data["keys"][0]["hub_width_mm"] = 60    # 70…130 mm, kademe 120'de bitiyor
    with pytest.raises(DesignError, match="göbek .* sığmıyor"):
        run(data)


def test_bearing_on_step_boundary():
    data = design_data()
    data["fatigue"]["steps"][3]["end_mm"] = 200
    data["fatigue"]["steps"].insert(4, {"start_mm": 200, "end_mm": 215, "diameter_mm": 25})
    with pytest.raises(DesignError, match="tam kademe geçişinde"):
        run(data)


# ------------------------------------------------------------------ kapsam ve rapor

def test_key_location_missing_from_sections():
    data = design_data()
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != 260]
    *_, sres = run(data)
    assert any("Kaplin federi yeri (x = 260,0 mm)" in w for w in sres.coverage_warnings)
    assert sres.overall_status == "UYGUN (eksik kesit var)"


def test_report_contents(design):
    inp, _, fres, sres = design
    lines = []
    print_fatigue_report(inp, fres, out=lines.append, final=False)
    print_selection_report(inp, sres, out=lines.append)
    text = "\n".join(lines)
    assert "2. AŞAMA SONUCU: UYGUN" in text
    assert "Parça listesi" in text
    assert "sol uçtan takılır" in text and "sağ uçtan takılır" in text
    assert "Çakışma yok." in text
    assert "GENEL SONUÇ (TÜM AŞAMALAR): UYGUN" in text


def test_part_that_goes_on_from_both_ends():
    data = design_data()
    for step in data["fatigue"]["steps"]:
        step["diameter_mm"] = 30
    inp, *_, sres = run(data)
    lines = []
    print_selection_report(inp, sres, out=lines.append)
    mounting = [line for line in lines if line.endswith("takılır")]
    assert len(mounting) == 4 and all(line.endswith("sol uygun, sağ uygun → iki uçtan takılır") for line in mounting)


def test_next_standard_length():
    assert next_standard_length(0.02006) == pytest.approx(0.022)
    assert next_standard_length(0.022) == pytest.approx(0.022)
    assert next_standard_length(0.161) is None


def test_16_mm_shaft_uses_56_mm_key():
    """5×5 federde DIN 6885-1'e göre Lmax = 56 mm."""
    spec = KeyInput("Feder", "gear", hub_width=0.070, form="B", p_shaft_allow=100e6, p_hub_allow=80e6, tau_allow=60e6)
    k = select_key(spec, 0.050, 79.0, (ShaftStep(0.0, 0.100, 0.016),))
    assert k.l_hub * 1e3 == pytest.approx(53.668, rel=REL)
    assert k.length * 1e3 == pytest.approx(56) and k.status == "UYGUN"


def test_messages_do_not_round_diameter_or_hub():
    data = design_data()
    data["fatigue"]["steps"][0]["diameter_mm"] = 36.5
    with pytest.raises(DesignError, match="kademe çapı Ø36,5 mm için katalogda rulman yok"):
        run(data)
    data = design_data()
    data["fatigue"]["steps"][1]["diameter_mm"] = 36.5
    data["keys"][0]["hub_width_mm"] = 60
    with pytest.raises(DesignError, match=r"göbek .* oturduğu kademeye \(15,0–120,0 mm, Ø36,5\) sığmıyor"):
        run(data)
    data = design_data()
    data["keys"][0]["hub_width_mm"] = 21.5     # L = 22 mm
    *_, sres = run(data)
    assert key(sres, "gear").reasons == ("feder boyu L = 22 mm göbek genişliğinden (21,5 mm) kısa değil",)

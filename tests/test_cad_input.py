import copy

import pytest
import yaml

from shaft_sizing.assembly import AxialSpan
from shaft_sizing.cad_checks import KIND_NOTE, KIND_WARNING, check_cad, collect_notices, seat_notices
from shaft_sizing.calculations import analyze_shaft
from shaft_sizing.fatigue import analyze_fatigue
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import FilletInput
from shaft_sizing.selection import analyze_selection
from tests.test_calculations import REFERENCE
from tests.test_selection import EXAMPLES

HUB_WARNING = ("Dişli göbeği x=120 mm'deki r=1,5 mm yuvarlatmaya biniyor; "
               "göbek deliğindeki pah 1,5 mm'den büyük olmalı.")


def cad_data():
    with (EXAMPLES / "tasarim_cad.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def run(data):
    inp = parse_input(data, base_dir=EXAMPLES)
    res = analyze_shaft(inp)
    fres = analyze_fatigue(inp, res)
    sres = analyze_selection(inp, res, fres)
    cad = check_cad(inp.fatigue.steps, inp.cad, sres)
    return inp, res, fres, sres, cad


def test_hub_warning_once_and_overall_ok():
    _, _, fres, sres, cad = run(cad_data())
    notices = collect_notices(fres, sres, cad)
    assert [n.text for n in notices if n.kind == KIND_WARNING] == [HUB_WARNING]
    assert sres.overall_status == "UYGUN"
    assert not any("rulman" in n.text for n in notices)


def test_ratio_note_for_each_fillet():
    *_, cad = run(cad_data())
    notes = [n.text for n in cad.notices if n.kind == KIND_NOTE]
    assert len(notes) == 4
    assert all("βk≈1,5 tablo değeri r/d=0,1 içindir, αk/ηk ile kontrol et" in t for t in notes)
    assert all(f.in_range for f in cad.fillets)     # r = d/20 sınırı aralıkta sayılır


def test_no_hub_warning_when_not_touching_shoulder():
    data = cad_data()
    data["keys"][0]["hub_width_mm"] = 36            # göbek 82…118 mm
    *_, cad = run(data)
    assert not any(n.kind == KIND_WARNING for n in cad.notices)


def test_hub_ending_inside_fillet_region_warns():
    data = cad_data()
    data["keys"][0]["hub_width_mm"] = 38            # göbek 81…119 mm, yuvarlatma 118,5…120 mm
    *_, cad = run(data)
    assert [n.text for n in cad.notices if n.kind == KIND_WARNING] == [HUB_WARNING]
    data["keys"][0]["hub_width_mm"] = 37            # 118,5 mm: bölgeye yalnızca ucuyla değer
    *_, cad = run(data)
    assert not any(n.kind == KIND_WARNING for n in cad.notices)


def test_fillet_region_right_of_shoulder():
    inp = parse_input(cad_data())
    fillets = (FilletInput(0.215, 0.0012),)         # Ø25 → Ø22; bölge 215…216,2 mm
    def count(start, end):
        return len(seat_notices(inp.fatigue.steps, fillets, (AxialSpan("Kaplin göbeği", start, end),)))
    assert count(0.216, 0.25) == 1 and count(0.2162, 0.25) == 0 and count(0.19, 0.215) == 0


def test_bearing_touching_shoulder_warns():
    inp = parse_input(cad_data())
    fillets = (FilletInput(0.015, 0.00125),)
    text = [n.text for n in seat_notices(inp.fatigue.steps, fillets,
                                         (AxialSpan("Yatak A rulmanı (6005)", 0.003, 0.015),))]
    assert len(text) == 1 and "rulman köşe yarıçapı r=1,25 mm'den büyük olmalı" in text[0]
    # Büyük çap tarafında omuza değen eleman yuvarlatmaya binmez
    assert seat_notices(inp.fatigue.steps, fillets, (AxialSpan("Dişli göbeği", 0.015, 0.055),)) == []


def test_radius_outside_recommended_range_warns():
    data = cad_data()
    data["cad"]["fillets"][0]["r_mm"] = 1.0         # d/20 = 1,25
    *_, cad = run(data)
    assert any(n.kind == KIND_WARNING and "x=15 mm'deki r=1 mm" in n.text and "aralığının" in n.text
               for n in cad.notices)
    data["cad"]["fillets"] = [{"x_mm": 185, "r_mm": 2.6}]   # d/10 = 2,5
    *_, cad = run(data)
    assert any("önerilen d/20–d/10" in n.text for n in cad.notices)
    assert not any(n.kind == KIND_NOTE for n in cad.notices)


@pytest.mark.parametrize("radius", [2.5, 4])
def test_radius_too_large(radius):
    data = cad_data()
    data["cad"]["fillets"][0]["r_mm"] = radius
    with pytest.raises(InputError, match="yarıçap farkından .* küçük olmalı"):
        parse_input(data)


def test_fillet_without_transition():
    data = cad_data()
    data["cad"]["fillets"][0]["x_mm"] = 50
    with pytest.raises(InputError, match="x = 50 mm'de kademe geçişi yok.*15, 120, 185, 215"):
        parse_input(data)


def test_duplicate_fillet():
    data = cad_data()
    data["cad"]["fillets"].append({"x_mm": 15, "r_mm": 1.3})
    with pytest.raises(InputError, match="birden fazla yuvarlatma"):
        parse_input(data)


@pytest.mark.parametrize("field, value, message", [
    ("chamfer_mm", -1, "negatif olamaz"),
    ("chamfer_mm", 11, "yarıçapından .* küçük olmalı"),
    ("density_kg_m3", 0, "Yoğunluk"),
    ("renk", "mavi", "Bilinmeyen alan"),
])
def test_invalid_cad_fields(field, value, message):
    data = cad_data()
    data["cad"][field] = value
    with pytest.raises(InputError, match=message):
        parse_input(data)


def test_chamfer_and_fillet_must_fit_step():
    data = cad_data()
    data["fatigue"]["steps"][0].update({"start_mm": -2, "end_mm": 1})
    data["fatigue"]["steps"][1]["start_mm"] = 1
    data["cad"].update({"fillets": [{"x_mm": 1, "r_mm": 2}], "chamfer_mm": 1})
    with pytest.raises(InputError, match="yuvarlatma ve pah sığmıyor"):
        parse_input(data)


def test_fillet_requires_steps_but_report_does_not():
    data = copy.deepcopy(REFERENCE)
    data["cad"] = {"report": {"project": "Deneme"}}
    assert parse_input(data).cad.density == 7850
    data["cad"]["chamfer_mm"] = 1
    with pytest.raises(InputError, match="'fatigue.steps' .* gerekli"):
        parse_input(data)


def test_sources_must_be_text_list():
    data = cad_data()
    data["cad"]["report"]["sources"] = "tek metin"
    with pytest.raises(InputError, match="cad.report.sources"):
        parse_input(data)

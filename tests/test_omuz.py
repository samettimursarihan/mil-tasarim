"""Eksenel kuvvetin dayandığı yüzeyler: hangi yüz, omuz var mı, boşluk ne kadar.

Beklenen sonuçlar programdan bağımsız çıkarılmıştır. Kuvvet N, uzunluk mm.
"""
import copy

import pytest

from shaft_sizing.assembly import axial_support, next_diameter
from shaft_sizing.models import ShaftStep
from tests.test_rapor_grafik import report
from tests.test_yukler import analyze, close, design, run, with_ratio

SOL, SAG = -1, 1
KEY_NOTE = "Feder eksenel kuvvet taşımaz; eksenel kuvvet omuz, burç ya da segmanla karşılanmalı."
OLD_FIXING = "Rulmanların eksenel tespiti kontrol edilmez."
NEW_FIXING = "Omuz kontrolü yalnız kademe çaplarına bakar; omuz yüksekliği, segman ve somun hesaplanmaz."

ARA_MIL = [("1. dişli", 279.09, SOL, SOL, 30, None, None), ("2. dişli", 744.25, SAG, SAG, 30, None, None),
           ("A yatağı", 465.15, SAG, SOL, None, None, None)]
ARA_MIL_SOL = [("1. dişli", 279.09, SAG, SAG, 42, 85, 2.5), ("2. dişli", 744.25, SOL, SOL, 42, 110, 5),
               ("A yatağı", 465.15, SOL, SAG, 35, 15, 7)]
HELIS = [("Dişli", 347.57, SAG, SAG, 35, 120, 0), ("A yatağı", 347.57, SAG, SOL, None, None, None)]


def with_axial(name, ratio=1, locating=None, hand=None):
    data = with_ratio(design(name), ratio)
    if locating:
        data["bearings"]["locating"] = locating
    if hand:
        for e in data["elements"]:
            e["hand"] = hand
    return data


def rows(a):
    """(eleman, kuvvet, yön, yüz, o yandaki çap, omzun yeri, boşluk)."""
    def mm(value):
        return None if value is None else round(value * 1e3, 9)
    return [(s.label, close(s.force), s.direction, s.side, mm(s.neighbour), mm(s.boundary) if s.has_shoulder else None,
             mm(s.gap)) for s in a.sres.supports]


@pytest.mark.parametrize("options, expected, missing", [
    (("ara_mil",), ARA_MIL, "1. dişlinin solunda, 2. dişlinin sağında, A yatağının solunda"),
    (("ara_mil", 0), ARA_MIL, "1. dişlinin solunda, 2. dişlinin sağında, A yatağının solunda"),
    (("ara_mil", 1, None, "left"), ARA_MIL_SOL, None),
    (("ara_mil", -1), sorted(ARA_MIL + ARA_MIL_SOL, key=lambda r: r[0]),
     "1. dişlinin solunda, 2. dişlinin sağında, A yatağının solunda"),
    (("ara_mil", 1, "B"), [*ARA_MIL[:2], ("B yatağı", 465.15, SAG, SOL, 35, 170, 20.5)],
     "1. dişlinin solunda, 2. dişlinin sağında"),
    (("helis",), HELIS, "A yatağının solunda"),
    (("helis", 1, "B"), [HELIS[0], ("B yatağı", 347.57, SAG, SOL, 35, 185, 9)], None),
    (("helis", -1), [HELIS[0], ("Dişli", 347.57, SOL, SOL, 25, None, None), HELIS[1],
                     ("A yatağı", 347.57, SOL, SAG, 30, 15, 9)], "dişlinin solunda, A yatağının solunda"),
])
def test_supports(options, expected, missing):
    a = analyze(with_axial(*options))
    assert rows(a) == expected
    notes = [n for n in a.notices() if "omuz yok" in n.text]
    if missing is None:
        assert notes == [] and a.sres.shoulder_note is None
    else:
        assert [(n.kind, n.text) for n in notes] == [
            ("NOT", f"Eksenel kuvvet için omuz yok: {missing}. Burç, segman ya da somun gerekir.")]
    assert KEY_NOTE in [n.text for n in a.notices()]              # federle ilgili not kalır
    assert a.overall == "UYGUN"                                   # kontrol karara girmez


@pytest.mark.parametrize("name", ["kasnak_disli", "tasarim", "tasarim_cad", "tasarim_rijitlik"])
def test_no_section_without_axial_force(name):
    a = run(name)
    assert a.sres.supports == () and not any("omuz" in n.text for n in a.notices())
    if a.stiff is not None:
        text = report(a)
        assert "dayandığı yüzeyler" not in text and "5. Parça listesi" in text and "omuz" not in text


def test_largest_force_of_each_direction():
    """Ters yöndeki kuvvet kendi yük durumunun kuvvetidir; r = 0'da satır çıkmaz."""
    a = run("ara_mil", -0.4)
    found = {(s.label, s.direction): (s.force, s.ratio) for s in a.sres.supports}
    for (label, force, direction, *_), (_, _, back, *_) in zip(ARA_MIL, ARA_MIL_SOL):
        assert found[label, direction] == (close(force), 1) and found[label, back] == (close(0.4 * force), -0.4)
    data = with_axial("ara_mil", -0.4)
    data["extra_loads"] = [{"name": "İtme", "x_mm": 100, "fa_n": -600}]      # ΣFx: −134,85; −786,06; −600
    a = analyze(data)
    bearing = [s for s in a.sres.supports if s.label == "A yatağı"]
    assert [(s.direction, s.force, s.ratio) for s in bearing] == [(SOL, close(600 + 0.4 * 465.15), -0.4)]


def test_only_gears_and_the_locating_bearing_have_rows():
    """Kasnak, kaplin ve ek kuvvet için satır yok; karşılıklı kuvvetler birbirini götürürse yatakta da yok."""
    data = design("kasnak_disli")
    data["extra_loads"].append({"name": "İtme", "x_mm": 50, "fa_n": 300})
    assert [(s.label, s.force) for s in analyze(data).sres.supports] == [("A yatağı", 300)]
    data = design("ara_mil")
    data["elements"][1] |= {"pitch_diameter_mm": 200, "hand": "right"}
    a = analyze(data)
    assert [s.label for s in a.sres.supports] == ["1. dişli", "2. dişli"]
    assert "yatağının" not in (a.sres.shoulder_note or "")


def test_gap_needs_a_known_width():
    """Göbek ya da rulman genişliği bilinmiyorsa omuz yazılır, boşluk yazılmaz."""
    data = with_axial("ara_mil", hand="left")
    data.pop("keys")
    a = analyze(data)
    assert [s.gap for s in a.sres.supports] == [None, None, close(0.007)] and all(s.has_shoulder for s in a.sres.supports)
    data = with_axial("ara_mil", hand="left")
    data.pop("bearings_design")
    data["keys"] = data["keys"][:1]
    a = analyze(data)
    assert [s.gap for s in a.sres.supports] == [close(0.0025), None, None]
    text = report(a)
    assert "A yatağı, Ø30: 465,15 N sola → sağ yüz, omuz x = 15 mm, Ø35\n" in text
    assert "1. dişli, Ø35: 279,09 N sağa → sağ yüz, omuz x = 85 mm, Ø42, boşluk 2,5 mm\n" in text


def one_seat():
    """İki sol helis dişli ve iki yatak: dişliler aynı Ø35 kademesinde, omuz ikisinin de sağında."""
    data = with_axial("ara_mil", hand="left")
    data["fatigue"]["steps"] = [{"start_mm": a, "end_mm": b, "diameter_mm": d}
                                for a, b, d in ((-12, 15, 30), (15, 168, 35), (168, 180, 42), (180, 212, 30))]
    data["fatigue"]["sections"] = data["fatigue"]["sections"][:1]
    return data


def test_part_between_the_face_and_the_shoulder():
    """Omuzdan önce aynı kademede başka parça varsa yazılır: boşluğa tek burç konamaz."""
    a = analyze(one_seat())
    assert [s.between for s in a.sres.supports] == [("2. dişli",), (), ()]
    text = report(a)
    assert "1. dişli, Ø35: 279,09 N sağa → sağ yüz, omuz x = 168 mm, Ø42, boşluk 85,5 mm; arada 2. dişli var\n" in text
    assert text.count("arada ") == 1
    data = one_seat()
    data.pop("keys")                                             # göbek genişliği bilinmese de yazılır
    assert "omuz x = 168 mm, Ø42; arada 2. dişli var\n" in report(analyze(data))


def test_nearest_part_is_written_first():
    steps = tuple(ShaftStep(*s) for s in ((0.0, 0.3, 0.03), (0.3, 0.4, 0.04)))
    parts = (("uzak", 0.25), ("kendisi", 0.1), ("yakın", 0.2), ("omuzdan sonra", 0.35), ("öbür yanda", 0.05))
    found = axial_support(steps, 0.1, "Dişli", "dişlinin", 100.0, 1.0, 1, 1, 0.02, parts)
    assert found.between == ("yakın", "uzak") and found.gap == close(0.19)
    assert axial_support(steps, 0.1, "Dişli", "dişlinin", 100.0, 1.0, -1, -1, 0.02, parts).between == ()   # mil ucu


@pytest.mark.parametrize("name, options", [("ara_mil", {}), ("ara_mil", {"hand": "left"}), ("ara_mil", {"ratio": -1}),
                                           ("ara_mil", {"locating": "B"}), ("helis", {"ratio": -1}), ("helis", {"locating": "B"})])
def test_nothing_between_in_the_examples(name, options):
    assert all(s.between == () for s in analyze(with_axial(name, **options)).sres.supports)


def test_steps_of_equal_diameter_are_skipped():
    steps = tuple(ShaftStep(*s) for s in ((0.0, 0.1, 0.03), (0.1, 0.2, 0.03), (0.2, 0.3, 0.04), (0.3, 0.4, 0.04)))
    assert next_diameter(steps, 0, 1) == next_diameter(steps, 1, 1) == (0.2, 0.04)
    assert next_diameter(steps, 1, -1) == (0.0, None) and next_diameter(steps, 0, -1) == (0.0, None)
    assert next_diameter(steps, 3, -1) == (0.2, 0.03) and next_diameter(steps, 2, 1) == (0.4, None)
    data = with_axial("ara_mil", hand="left")
    split = copy.deepcopy(data)
    split["fatigue"]["steps"][1:2] = [{"start_mm": 15, "end_mm": 84, "diameter_mm": 35},
                                      {"start_mm": 84, "end_mm": 85, "diameter_mm": 35}]
    assert rows(analyze(split)) == rows(analyze(data))


def test_report():
    text = report(run("ara_mil", -1))
    part = text[text.index("5. Eksenel kuvvetin dayandığı yüzeyler"):text.index("6. Parça listesi")]
    assert text.index("4. Çakışma kontrolü") < text.index(part)
    lines = part.splitlines()
    assert lines[2:10] == [
        "Boşluk varsa araya burç konur ya da kademe sınırı kaydırılır.",
        "1. dişli, Ø35: 279,09 N sola → sol yüz, omuz yok (yandaki kademe Ø30)",
        "1. dişli, Ø35: 279,09 N sağa (r = −1) → sağ yüz, omuz x = 85 mm, Ø42, boşluk 2,5 mm",
        "2. dişli, Ø35: 744,25 N sağa → sağ yüz, omuz yok (yandaki kademe Ø30)",
        "2. dişli, Ø35: 744,25 N sola (r = −1) → sol yüz, omuz x = 110 mm, Ø42, boşluk 5 mm",
        "A yatağı, Ø30: 465,15 N sağa → sol yüz, omuz yok (mil ucu)",
        "A yatağı, Ø30: 465,15 N sola (r = −1) → sağ yüz, omuz x = 15 mm, Ø35, boşluk 7 mm",
        "Not: Eksenel kuvvet için omuz yok: 1. dişlinin solunda, 2. dişlinin sağında, A yatağının solunda. Burç, segman "
        "ya da somun gerekir."]
    assert "Ø35, boşluk 0 mm" in report(run("helis"))


def test_pdf_assumption(tmp_path):
    pytest.importorskip("reportlab")
    fitz = pytest.importorskip("pymupdf")
    from shaft_sizing.pipeline import write_pdf
    for name, present, absent in (("ara_mil", NEW_FIXING, OLD_FIXING), ("kasnak_disli", OLD_FIXING, NEW_FIXING)):
        with fitz.open(write_pdf(run(name), [], tmp_path / f"{name}.pdf")) as doc:
            text = " ".join(" ".join(p.get_text() for p in doc).split())
        assert present in text and absent not in text
        assert ("5. Eksenel kuvvetin dayandığı yüzeyler" in text) == (name == "ara_mil")

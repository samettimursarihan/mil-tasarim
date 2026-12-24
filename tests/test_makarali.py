"""Serbest yatakta silindirik makaralı rulman (NU), s0'lı seçim kuralı ve uyarılar.

Beklenen değerler programdan bağımsız hesaplanmıştır; bağıl tolerans %0,1. Kuvvet N, ömür saat.
"""
import math

import matplotlib.pyplot as plt
import pytest
import yaml
from matplotlib.patches import Rectangle

from shaft_sizing.assembly import DesignError
from shaft_sizing.bearings import (
    BEARING_KIND_NAMES,
    actual_life_hours,
    life_million_revs,
    required_dynamic_load,
    select_bearing,
)
from shaft_sizing.fatigue_plotting import build_profile_figure
from shaft_sizing.form_data import form_from_data, form_to_data
from shaft_sizing.input_loader import DEFAULT_CATALOG, InputError, load_bearing_catalog, load_catalog, parse_input
from shaft_sizing.models import ShaftStep
from tests.test_eleman_girdisi import assert_round_trip
from tests.test_rapor_grafik import report
from tests.test_yukler import EXAMPLES, NEW_EXAMPLES, OLD_EXAMPLES, analyze, close, design, other_values, run, with_ratio

BALLS, ROLLERS = load_catalog(DEFAULT_CATALOG)
LOW_LOAD, SLOPE = "Makaralar kayabilir", "eğimi aşıyor"
SEAT = (ShaftStep(-0.05, 0.05, 0.025),)


def with_roller(name, ratio=1, locating=None):
    data = with_ratio(design(name), ratio)
    data["bearings_design"]["free_bearing"] = "roller"
    if locating:
        data["bearings"]["locating"] = locating
    return data


def warnings_of(a, fragment):
    return [n for n in a.notices() if fragment in n.text]


# ------------------------------------------------------------------ katalog

def test_catalog_lists():
    """Yük sayıları SKF kataloğundan; bilyalı liste olduğu gibi kalır."""
    listed = [(b.name, *(round(v * 1e3, 6) for v in (b.bore, b.outer, b.width)), b.dynamic_load / 1e3,
               b.static_load / 1e3) for b in ROLLERS]
    assert listed == [
        ("NU 204", 20, 47, 14, 28.5, 22), ("NU 304", 20, 52, 15, 35.5, 26), ("NU 205", 25, 52, 15, 32.5, 27),
        ("NU 305", 25, 62, 17, 46.5, 36.5), ("NU 206", 30, 62, 16, 44, 36.5), ("NU 306", 30, 72, 19, 58.5, 48),
        ("NU 207", 35, 72, 17, 56, 48), ("NU 307", 35, 80, 21, 75, 63), ("NU 208", 40, 80, 18, 62, 53),
        ("NU 308", 40, 90, 23, 93, 78)]
    assert {b.kind for b in ROLLERS} == {"roller"} and all(b.f0 is None for b in ROLLERS)
    assert load_bearing_catalog(DEFAULT_CATALOG) == BALLS and {b.kind for b in BALLS} == {"ball"}
    assert len(BALLS) == 15


# ------------------------------------------------------------------ beklenen değerler

@pytest.mark.parametrize("name, ratio, locating, label, p, c_required, selected, life, s0, warned", [
    ("ara_mil", 1, None, "B", 3030.59, 19315.2, "NU 206", 311081, 12.044, False),
    ("ara_mil", 0, None, "B", 3030.59, 19315.2, "NU 206", 311081, 12.044, False),
    ("ara_mil", -1, None, "B", 3030.59, 19315.2, "NU 206", 311081, 12.044, False),
    ("ara_mil", 1, "B", "A", 1982.95, 12638.2, "NU 206", 1279153, 18.407, False),
    ("kasnak_disli", 1, None, "B", 264.06, 2188.4, "NU 205", 161015075, 102.251, True),
    ("kasnak_disli", 0, None, "B", 359.49, 2979.4, "NU 205", 57572605, 75.106, True),
    ("kasnak_disli", -1, None, "B", 907.77, 7523.3, "NU 205", 2625881, 29.743, False),
    ("helis", 1, None, "B", 549.42, 4609.6, "NU 205", 13441380, 49.143, True),
    ("helis", 1, "B", "A", 487.43, 4089.4, "NU 205", 20033665, 55.393, True),
    ("tasarim_rijitlik", 1, None, "B", 508.11, 4262.9, "NU 205", 17442473, 53.138, True),
])
def test_roller_in_the_free_bearing(name, ratio, locating, label, p, c_required, selected, life, s0, warned):
    data = with_roller(name, ratio, locating)
    a = analyze(data)
    free = next(b for b in a.sres.bearings if b.label == label)
    fixed = next(b for b in a.sres.bearings if b.label != label)
    assert (free.kind, fixed.kind, a.inp.free_bearing) == ("roller", "ball", label)
    assert {c.spec for c in free.candidates} <= set(ROLLERS) and {c.spec for c in fixed.candidates} <= set(BALLS)
    assert (free.chosen.dynamic.p, free.chosen.static.p0, free.c_required, free.life_hours, free.s0) == close(
        (p, p, c_required, life, s0))
    assert (free.selected.name, free.status) == (selected, "UYGUN")
    assert len(warnings_of(a, LOW_LOAD)) == warned
    if warned:
        notice = warnings_of(a, LOW_LOAD)[0]
        assert notice.kind == "UYARI" and "0,02·C = 650 N" in notice.text and f"Yatak {label}" in notice.text
        assert "bilyalı rulman daha uygun" in notice.text

    # Sabit yatağın sonucu, kuvvetler, yorulma, federler, rijitlik ve karar bilyalıdakiyle aynı
    del data["bearings_design"]["free_bearing"]
    ball = analyze(data)
    assert fixed == next(b for b in ball.sres.bearings if b.label != label)
    assert other_values(a) == other_values(ball) and a.overall == ball.overall
    assert a.res.reaction_a == ball.res.reaction_a and a.res.reaction_b == ball.res.reaction_b
    assert a.sres.mounting == ball.sres.mounting and a.fres.sections == ball.fres.sections


@pytest.mark.parametrize("name", [*OLD_EXAMPLES[2:], *NEW_EXAMPLES])
def test_ball_is_the_default(name):
    data = design(name)
    data["bearings_design"]["free_bearing"] = "ball"
    a, base = analyze(data), run(name)
    assert a.sres == base.sres and a.notices() == base.notices()
    assert a.inp.basic == base.inp.basic


@pytest.mark.parametrize("locating", ["A", "B"])
def test_swapped_bearings_keep_the_roller_position(locating):
    """Yataklar yer değiştirince makaralı rulman konumuyla taşınır."""
    data = with_roller("ara_mil")
    data["bearings"] = {"a_mm": 200, "b_mm": 0, "locating": locating}
    a = analyze(data)
    free = next(b for b in a.sres.bearings if b.kind == "roller")
    assert free.x * 1e3 == pytest.approx(0 if locating == "A" else 200)


def test_life_exponent():
    assert required_dynamic_load(1000, 1024, 10 / 3) == close(8000) and required_dynamic_load(1000, 1000) == close(10000)
    assert actual_life_hours(8000, 1000, 1e6 / 60, 10 / 3) == close(1024)      # 8^(10/3) = 1024
    assert life_million_revs(10, 5000) == close(3)


# ------------------------------------------------------------------ s0'lı seçim kuralı

@pytest.mark.parametrize("p, c_required, name, s0, status", [
    (19000, 26417, "NU 305", 1.9211, "UYGUN"), (25000, 34760, "NU 305", 1.46, "YETERSİZ")])
def test_static_safety_of_rollers(p, c_required, name, s0, status):
    """10 d/dk, 5000 saat: NU 205'in C'si yeter ama s0 = 27000/19000 < 1,5."""
    b = select_bearing("B", 0.0, p, SEAT, ROLLERS, 10, 5000)
    assert (b.life_mrev, b.c_required, b.s0) == close((3, c_required, s0))
    assert (b.selected.name, b.status) == (name, status)
    small = b.candidates[0]
    assert small.spec.name == "NU 205" and small.s0 == close(27000 / p) and not small.static_ok
    assert small.strong_enough == (p == 19000)


def test_largest_static_capacity_when_none_is_enough():
    """C'si yetenlerin hiçbirinin s0'ı yetmiyorsa C0'ı en büyük olan; sığmayan ya da C'si yetmeyen seçilmez."""
    b = select_bearing("A", 0.0, 12000.0, SEAT, BALLS, 1000, 1)
    assert [c.spec.name for c in b.candidates if c.strong_enough and c.fits] == ["6005", "6205", "6305"]
    assert b.selected.name == "6305" and b.reasons == ("statik emniyet s0 = 0,97 < 1",)
    narrow = select_bearing("A", 0.0, 12000.0, (ShaftStep(-0.008, 0.008, 0.025),), BALLS, 1000, 1)
    assert narrow.selected.name == "6205" and narrow.s0 == close(7800 / 12000)
    weak = select_bearing("A", 0.0, 24000.0, SEAT, BALLS, 1000, 20)      # hiçbirinin C'si yetmiyor
    assert weak.selected is None and "C yetersiz" in weak.reasons[0]


def test_static_reason_never_shows_equal_values():
    b = select_bearing("B", 0.0, 36500 / 1.4996, SEAT, ROLLERS[3:4], 10, 100)
    assert b.reasons == ("statik emniyet s0 = 1,4996 < 1,5",)


def test_static_note_in_the_candidate_line():
    data = with_roller("tasarim_rijitlik")
    assert "s0 yetmez" not in report(analyze(data))
    data["speed_rpm"], data["power_kw"], data["bearings_design"]["life_hours"] = 5, 1, 100
    a = analyze(data)
    text = report(a)
    a_bearing, b_bearing = a.sres.bearings
    assert a_bearing.candidates[0].strong_enough and not a_bearing.candidates[0].static_ok
    assert "6005 25×47×12 mm, C = 11,90 kN, C0 = 6,55 kN → sığar, C yeter, s0 yetmez" in text
    assert text.count("s0 yetmez") == sum(not c.static_ok for b in a.sres.bearings for c in b.candidates)


# ------------------------------------------------------------------ uyarılar

def test_low_load_uses_the_largest_radial_load():
    assert select_bearing("B", 0.0, 0.0, SEAT, ROLLERS, 1000, 1000).warnings          # yüksüz yatak
    assert select_bearing("B", 0.0, 649.9, SEAT, ROLLERS, 1000, 1000).warnings
    assert not select_bearing("B", 0.0, 650.0, SEAT, ROLLERS, 1000, 1000).warnings
    assert not select_bearing("B", 0.0, 0.0, SEAT, BALLS, 1000, 1000).warnings


@pytest.mark.parametrize("e_gpa, g_gpa, slope, warned", [(210, 81, 7.1683, 0), (105, 40.5, 14.337, 1)])
def test_slope_warning(e_gpa, g_gpa, slope, warned):
    data = with_roller("ara_mil")
    data["stiffness"] |= {"e_gpa": e_gpa, "g_gpa": g_gpa}
    a = analyze(data)
    assert a.stiff.slope_b * 1e4 == close(slope)
    found = warnings_of(a, SLOPE)
    assert len(found) == warned
    if warned:
        assert found[0].kind == "UYARI" and "Yatak B: eğim 1,434·10⁻³ rad" in found[0].text and "4′" in found[0].text
        assert SLOPE in report(a)
    data["bearings"]["locating"] = "B"               # şimdi A serbest; oradaki eğim ayrı
    assert len(warnings_of(analyze(data), SLOPE)) == (abs(a.stiff.slope_a) > 4 / 60 * math.pi / 180)
    del data["bearings_design"]["free_bearing"]
    assert not warnings_of(analyze(data), SLOPE)     # yalnız makaralı yatakta


def test_no_slope_warning_without_stiffness():
    data = with_roller("ara_mil")
    data.pop("stiffness")
    a = analyze(data)
    assert a.stiff is None and not warnings_of(a, SLOPE)


# ------------------------------------------------------------------ hatalar

@pytest.mark.parametrize("value", ["bilyalı", "NU", 1, True, None])
def test_unknown_kind(value):
    data = design("ara_mil")
    data["bearings_design"]["free_bearing"] = value
    with pytest.raises(InputError, match=r"Serbest yatağın rulmanı \('bearings_design.free_bearing'\) ball ya da roller"):
        parse_input(data)


def custom_catalog(tmp_path, change):
    catalog = yaml.safe_load(DEFAULT_CATALOG.read_text(encoding="utf-8"))
    change(catalog)
    path = tmp_path / "katalog.yaml"
    path.write_text(yaml.safe_dump(catalog, allow_unicode=True), encoding="utf-8")
    return str(path)


def test_custom_catalog_without_rollers(tmp_path):
    for change in (lambda c: c.pop("roller_bearings"), lambda c: c.update(roller_bearings=[])):
        data = design("ara_mil")
        data["bearings_design"]["catalog"] = custom_catalog(tmp_path, change)
        assert analyze(data).sres.bearings[1].selected.name == "6306"          # liste isteğe bağlı
        data["bearings_design"]["free_bearing"] = "roller"
        with pytest.raises(InputError, match="'roller_bearings' listesi yok"):
            parse_input(data)


@pytest.mark.parametrize("change, message", [
    (lambda c: c["roller_bearings"][0].update(name="6204"), "Katalogda 6204 rulmanı birden fazla kez var"),
    (lambda c: c["roller_bearings"][0].update(f0=14), r"Bilinmeyen alan\(lar\): 'katalog roller_bearings\[1\].f0'"),
    (lambda c: c["roller_bearings"][1].update(D_mm=20), "NU 304 rulmanında dış çap iç çaptan büyük"),
    (lambda c: c.update(roller_bearings={"name": "NU 204"}), "'roller_bearings' bir liste olmalı"),
])
def test_bad_roller_list(tmp_path, change, message):
    path = custom_catalog(tmp_path, change)
    with pytest.raises(InputError, match=message):
        load_catalog(path)


def test_bore_without_roller_bearing():
    data = with_roller("ara_mil")
    data["fatigue"]["steps"][-1]["diameter_mm"] = 28
    with pytest.raises(DesignError, match="Yatak B: kademe çapı Ø28 mm için katalogda silindirik makaralı rulman yok.*"
                                          "20, 25, 30, 35, 40 mm"):
        analyze(data)


# ------------------------------------------------------------------ dosya, rapor, çizim

@pytest.mark.parametrize("name", ["tasarim_rijitlik", "ara_mil"])
def test_form_round_trip(name):
    data = with_roller(name)
    form = assert_round_trip(data)
    assert form["free_bearing"] == "Silindirik makaralı (NU)"
    assert form_to_data(form)["bearings_design"] == {"life_hours": 20000, "free_bearing": "roller"}
    saved = form_to_data({**form, "free_bearing": "Bilyalı"})
    assert saved["bearings_design"] == {"life_hours": 20000}                  # bilyalı dosyaya yazılmaz
    data["bearings_design"]["free_bearing"] = "nu"
    with pytest.raises(InputError, match="free_bearing"):
        form_from_data(data)


@pytest.mark.parametrize("name, locating, free", [("ara_mil", None, "B"), ("ara_mil", "B", "A"),
                                                  ("tasarim_rijitlik", None, "B")])
def test_report(name, locating, free):
    a = analyze(with_roller(name, locating=locating))
    text, b = report(a), next(b for b in a.sres.bearings if b.label == free)
    fixed = "A" if free == "B" else "B"
    for part in (f"Sabit yatak {fixed}: sabit bilyalı. Serbest yatak {free}: silindirik makaralı (NU)",
                 "En küçük s0: bilyalıda 1, makaralıda 1,5.", "C_gerekli = F·L^(3/10)", "Lh = (C/F)^(10/3)·10⁶/(60n)",
                 f"Seçilen: {b.selected.name} (dış çapı en küçük uygun rulman)"):
        assert part in text, part
    assert "(1/3)" in text and ")³·10⁶" in text         # sabit yatak bilyalı kalır
    assert (LOW_LOAD in text) == bool(b.warnings)
    plain = report(run(name))
    assert BEARING_KIND_NAMES["roller"] not in plain and "10/3" not in plain and "NU 2" not in plain


def test_pdf(tmp_path):
    pytest.importorskip("reportlab")
    fitz = pytest.importorskip("pymupdf")
    from shaft_sizing.pipeline import write_pdf

    def text_of(a, name):
        with fitz.open(write_pdf(a, [], tmp_path / name)) as doc:
            return " ".join(" ".join(p.get_text() for p in doc).split())
    parts = ("sabit yatak A: sabit bilyalı; serbest yatak B: silindirik makaralı (NU)",
             "NU tipi rulman eksenel kuvvet taşımaz; mil uzayınca içinde kayar. Bu yüzden iki bileziği de eksenel yönde "
             "tutulmalıdır.", "Silindirik makaralı rulmanlar: SKF kataloğu", "NU 206")
    for name in ("ara_mil", "tasarim_rijitlik"):
        text = text_of(analyze(with_roller(name)), "makarali.pdf")
        assert all(part in text for part in parts[:3]) and (parts[3] in text) == (name == "ara_mil")
    plain = text_of(run("ara_mil"), "bilyali.pdf")
    assert not any(part in plain for part in parts)


def test_profile_draws_rollers_as_rectangles():
    a = analyze(with_roller("ara_mil"))
    _, ax = build_profile_figure(a.inp, a.fres, selection=a.sres, overall=a.overall)
    circles = [line.get_xdata()[0] for line in ax.lines if line.get_marker() == "o" and line.get_markersize() == 5]
    rollers = [p for p in ax.patches if isinstance(p, Rectangle) and p.get_zorder() == 3.6]
    assert circles == [0, 0]                                                # A bilyalı
    assert len(rollers) == 2 and all(p.get_x() + p.get_width() / 2 == pytest.approx(200) for p in rollers)
    ring_inner, ring_outer = 15, 31                                         # NU 206: Ø30, Ø62
    for p in rollers:
        middle = abs(p.get_y() + p.get_height() / 2)
        assert middle == pytest.approx((ring_inner + ring_outer) / 2) and p.get_height() < ring_outer - ring_inner
    assert "Yatak B\nNU 206" in [t.get_text() for t in ax.texts]
    plt.close("all")


def test_example_file_explains_the_option():
    text = (EXAMPLES / "ara_mil.yaml").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("bearings_design"))
    assert "free_bearing" in line.split("#")[1] and yaml.safe_load(text)["bearings_design"] == {"life_hours": 20000}

"""Kamalı mil: ISO 14 profil seçimi, yan yüzey basıncı, iç ve dış çapın yeri, uyarılar, STEP ve gösterim.

Beklenen değerler programdan bağımsız hesaplanmıştır; bağıl tolerans %0,1. Uzunluk mm, basınç MPa, sehim µm, eğim 10⁻⁴ rad.
"""
import copy
import math
import re

import matplotlib.pyplot as plt
import pytest

from shaft_sizing.assembly import DesignError
from shaft_sizing.elements import names_for_kinds
from shaft_sizing.fatigue_plotting import build_profile_figure, build_smith_figure
from shaft_sizing.fatigue_report import SPLINE_DIAMETER_NOTE, print_fatigue_report
from shaft_sizing.form_data import change_kinds, form_from_data, form_kinds, form_to_data
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import ShaftStep, SplineInput
from shaft_sizing.notch import KIND_SPLINE, strength_factors
from shaft_sizing.pipeline import write_pdf
from shaft_sizing.selection_report import failure_reasons, part_rows, print_parts_list, print_selection_report
from shaft_sizing.spline import SPLINE_TABLE, check_profile, select_spline
from shaft_sizing.stiffness_report import print_stiffness_report
from tests.test_centik import checked, lines_of, with_powers
from tests.test_duzeltmeler import crossing
from tests.test_eleman_girdisi import assert_round_trip
from tests.test_rapor_satirlari import check_lines, report_lines
from tests.test_selection import EXAMPLES
from tests.test_yukler import INF, SPLINE_DESIGNS, analyze, close, design, run, to_elements, with_ratio

MPA, UM = 1e6, 1e-6


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


def with_spline(name="kamali_mil", ratio=-1, **fields):
    data = with_ratio(design(name), ratio)
    data["splines"][0].update(fields)
    return data


def section(data, name):
    return next(s for s in data["fatigue"]["sections"] if s["name"] == name)


# ------------------------------------------------------------------ seçim tek başına

def select(outer, torque, b, centering, p_allow, step=(0.0, 0.4)):
    spec = SplineInput("Kamalar", 1, b / 1e3, p_allow * MPA, centering)
    return select_spline(spec, 0.2, torque, (ShaftStep(*step, outer / 1e3),))


@pytest.mark.parametrize("args, name, force, pressure, length", [
    ((42, 292.2, 55, "inner", 60), "8×36×42", 14985, 15.136, 13.875),
    ((14, 5, 15, "inner", 40), "6×11×14", 800, 7.9012, 2.9630),
    ((125, 5000, 100, "side", 30), "10×112×125", 84388, 14.425, 48.084),
    ((46, 600, 50, "inner", 40), "8×42×46", 27273, 45.455, 56.818),
])
def test_selection(args, name, force, pressure, length):
    s = select(*args)
    assert (s.profile.name, len(s.tried)) == (name, 1)
    assert (s.force, s.pressure / MPA, s.required_length * 1e3) == close((force, pressure, length))
    assert s.status == ("UYGUN" if pressure <= args[-1] else "YETERSİZ")
    assert s.reasons == (() if s.status == "UYGUN" else ("yan yüzey basıncı 45,45 > 40 MPa",))


@pytest.mark.parametrize("torque, tried, status", [
    (200, [("6×28×32", 37.037)], "UYGUN"),
    (300, [("6×28×32", 55.556), ("6×26×32", 38.314)], "UYGUN"),
    (350, [("6×28×32", None), ("6×26×32", 44.700)], "YETERSİZ"),
])
def test_two_profiles_of_32(torque, tried, status):
    """Önce hafif seri; yetmezse orta seri, o da yetmezse sonuç orta seriyledir."""
    s = select(32, torque, 40, "inner", 40)
    assert [c.profile.name for c in s.tried] == [name for name, _ in tried] and s.status == status
    for c, (_, pressure) in zip(s.tried, tried):
        assert pressure is None or c.pressure / MPA == close(pressure)
    assert s.chosen is s.tried[-1]
    assert s.reasons == (("yan yüzey basıncı 44,70 > 40 MPa",) if status == "YETERSİZ" else ())


def test_required_length_gives_the_allowed_pressure():
    """Göbek boyu l_ger olsaydı basınç tam p_em olurdu; sınırdaki basınç uygundur."""
    s = select(42, 292.2, 55, "side", 60)
    at_limit = check_profile(s.profile, 292.2, s.required_length, s.share, 60 * MPA)
    assert at_limit.pressure == pytest.approx(60 * MPA, rel=1e-12) and at_limit.status == "UYGUN"
    assert check_profile(s.profile, 292.2, s.required_length * 0.999, s.share, 60 * MPA).status == "YETERSİZ"


def test_table():
    assert len(SPLINE_TABLE) == 35 and len({p.outer for p in SPLINE_TABLE}) == 34
    assert [p.name for p in SPLINE_TABLE if p.outer == close(0.032)] == ["6×28×32", "6×26×32"]
    for p in SPLINE_TABLE:             # kamalar iç dairede birbirine değmez, yükseklik 1 mm'den azdır
        assert p.teeth in (6, 8, 10) and 0.0009 < p.height < 0.0066
        assert 2 * math.asin(p.width / p.inner) < 2 * math.pi / p.teeth


def test_method_document_has_the_same_table():
    """docs/yontem.md'deki profil tablosu programdakiyle aynı olmalı."""
    text = (EXAMPLES.parent / "docs" / "yontem.md").read_text(encoding="utf-8")
    shown = [(series, *(float(v.replace(",", ".")) for v in values))
             for series, cells in re.findall(r"^\| (hafif seri|orta seri) \|(.*)\|$", text, re.M)
             for values in re.findall(r"(\d+)×(\d+)×(\d+) \(([\d,]+)\)", cells)]
    assert shown == [(p.series, p.teeth, *(close(v * 1e3) for v in (p.inner, p.outer, p.width))) for p in SPLINE_TABLE]


@pytest.mark.parametrize("name, area", [("8×36×42", 1186.80), ("6×26×30", 603.49), ("10×112×125", 11026.6)])
def test_area(name, area):
    p, = (p for p in SPLINE_TABLE if p.name == name)
    assert p.area * 1e6 == close(area)
    n, half = 20000, p.width / 2       # aynı alan, sayısal integralle
    strip = sum(math.sqrt(p.outer**2 / 4 - t * t) - math.sqrt(p.inner**2 / 4 - t * t)
                for t in (-half + p.width * (i + 0.5) / n for i in range(n))) * p.width / n
    assert p.area == pytest.approx(math.pi * p.inner**2 / 4 + p.teeth * strip, rel=1e-8)


@pytest.mark.parametrize("rm, bending, torsion", [(400, 1.0313, 1.0695), (500, 1.0498, 1.1107), (600, 1.0735, 1.1632),
                                                  (800, 1.1388, 1.3084), (1000, 1.2349, 1.5220)])
def test_notch_factors(rm, bending, torsion):
    f = strength_factors(KIND_SPLINE, rm * MPA)
    assert (f.bending, f.axial, f.torsion) == pytest.approx((bending, bending, torsion), abs=6e-5)
    assert f.torsion == pytest.approx(math.exp(4.2e-7 * rm**2), rel=1e-12)


# ------------------------------------------------------------------ kesitler

STEP_1 = (17.764, 42.526, 14.063)
SECTIONS = {        # her kesitte S_yorulma, S_akma, gerekli çap
    ("kamali_mil", 1): [STEP_1, (6.8176, 7.1261, 24.124), (7.9215, 7.6789, 22.503), (INF, 5.2256, 21.781),
                        (INF, 5.2256, 21.781)],
    ("kamali_mil", 0): [STEP_1, (5.7003, 7.1261, 25.187), (5.7791, 7.6789, 24.419), (5.3732, 5.2256, 21.781),
                        (4.6200, 5.2256, 22.720)],
    ("kamali_mil", -1): [STEP_1, (4.1264, 7.1261, 27.850), (3.7534, 7.6789, 28.007), (2.7734, 5.2256, 26.742),
                         (2.3846, 5.2256, 28.198)],
}
CHANGED = {         # öbür tasarımlarda değişen kesitler: sıra → değerler; öbürleri ikinci addaki tasarımla aynıdır
    ("rijitlik-kamalı", "rijitlik-oto", 1): {1: (6.3222, 7.7703, 17.806), 2: (5.1802, 8.7788, 18.974)},
    ("rijitlik-kamalı", "rijitlik-oto", 0): {1: (5.8884, 7.7703, 18.042), 2: (4.8561, 8.7788, 19.239)},
    ("rijitlik-kamalı", "rijitlik-oto", -1): {1: (4.9255, 7.7703, 19.009), 2: (4.1083, 8.7788, 20.244)},
    ("ara_mil-kamalı", "ara_mil", 1): {3: (3.0274, 5.5739, 27.829), 4: (3.6964, 5.9267, 25.993)},
    ("ara_mil-kamalı", "ara_mil", 0): {3: (2.8650, 5.5739, 28.256), 4: (3.5479, 5.1190, 26.270)},
    ("ara_mil-kamalı", "ara_mil", -1): {3: (2.4766, 5.5488, 29.661), 4: (3.0470, 5.0027, 27.569)},
    ("iki-kamalı", "kamali_mil", 1): {3: (INF, 3.4017, 21.781), 4: (INF, 3.4017, 21.781)},
    ("iki-kamalı", "kamali_mil", 0): {3: (3.4233, 3.4017, 21.830), 4: (3.8530, 3.4017, 21.781)},
    ("iki-kamalı", "kamali_mil", -1): {3: (1.7981, 3.4017, 26.987), 4: (2.0238, 3.4017, 25.893)},
}
DIAMETERS = {"kamali_mil": (30, 36, 35, 30, 30), "rijitlik-kamalı": (25, 26, 26, 25, 22, 22),
             "ara_mil-kamalı": (30, 35, 35, 32, 32, 30), "iki-kamalı": (30, 36, 35, 26, 26),
             "bölünmüş": (30, 36, 36, 35, 30, 30)}


@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_sections(ratio):
    for s, values in zip(run("kamali_mil", ratio).fres.sections, SECTIONS["kamali_mil", ratio], strict=True):
        assert checked([s])[0] == close(values), s.section.name


@pytest.mark.parametrize("name, base, ratio", CHANGED)
def test_changed_sections(name, base, ratio):
    found, same = (checked(run(n, ratio).fres.sections) for n in (name, base))
    changed = CHANGED[name, base, ratio]
    for i, (got, old) in enumerate(zip(found, same, strict=True)):
        assert got == (close(changed[i]) if i in changed else close(old, 1e-12)), i


@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_split_step(ratio):
    """Kamaların bittiği kesit; öbür kesitler kamali_mil ile aynı."""
    whole, split = (checked(run(name, ratio).fres.sections) for name in ("kamali_mil", "bölünmüş"))
    assert split[1] == close((11.200, 18.371, 19.673))
    assert split[:1] + split[2:] == [close(v, 1e-12) for v in whole]


@pytest.mark.parametrize("name", DIAMETERS)
def test_section_diameters(name):
    """Kamalı kademede ve kenarında hesap çapı iç çaptır; raporda nereden geldiği yazar."""
    a = run(name)
    assert [s.diameter * 1e3 for s in a.fres.sections] == close(DIAMETERS[name])
    lines = [line.strip() for line in lines_of(print_fatigue_report, a.inp, a.fres) if line.startswith("  d = ")]
    for s, line in zip(a.fres.sections, lines, strict=True):
        spline = s.profile is not None
        assert spline == (s.diameter * 1e3 in (close(36), close(26), close(32)))
        assert ("kamalı kademe: iç çap" in line) == spline and ("küçük çap" in line) == s.on_step_boundary


@pytest.mark.parametrize("name, index, diameters, alpha, phi, beta", [
    ("rijitlik-kamalı", 2, (26, 35, 1.5), (1.9784, 2.1875, 1.5036), 0.1120, (1.6016, 1.7709, 1.2987)),
    ("iki-kamalı", 3, (26, 35, 1.6), None, None, (1.6176, 1.7863, 1.3092)),
])
def test_step_factors_at_a_splined_step(name, index, diameters, alpha, phi, beta):
    """Küçük çap kamaların iç çapı, büyük çap iki dış çapın büyüğü."""
    f = run(name).fres.sections[index].factors
    s = f.step
    assert (s.d * 1e3, s.big * 1e3, s.r * 1e3) == close(diameters)
    assert (f.bending, f.axial, f.torsion) == close(beta)
    if alpha is not None:
        assert (s.alpha_bending, s.alpha_axial, s.alpha_torsion, s.phi) == close((*alpha, phi), 5e-4)


def test_given_factor():
    """βk elle: çentiğin adı serbesttir, çap yine iç çaptır."""
    data = with_spline()
    section(data, "Dişli kamaları").update(notch="kama dibi", beta_k=1.5)
    a = analyze(data)
    assert checked(a.fres.sections)[1] == close((3.1091, 7.1261, 30.771))
    assert a.fres.sections[1].profile.name == "8×36×42" and not any("bağlanıyor" in n.text for n in a.notices())


# ------------------------------------------------------------------ seçim, rijitlik, karar

@pytest.mark.parametrize("name, index, element, profile, force, pressure, length, side", [
    ("kamali_mil", 0, "Dişli", "8×36×42", 10062, 13.976, 13.976, "iki uçtan"),
    ("rijitlik-kamalı", 0, "Dişli", "6×26×30", 3410.5, 7.8946, 10.526, "sol"),
    ("ara_mil-kamalı", 0, "2. dişli", "8×32×36", 7723.7, 12.873, 16.091, "sağ"),
    ("iki-kamalı", 1, "Kaplin", "6×26×30", 14016, 18.539, 32.444, "sağ"),
    ("bölünmüş", 0, "Dişli", "8×36×42", 10062, 13.976, 13.976, "sağ"),
])
@pytest.mark.parametrize("ratio", [1, -1])
def test_chosen_splines(name, index, element, profile, force, pressure, length, side, ratio):
    a = run(name, ratio)
    s = a.sres.splines[index]
    assert (s.element, s.profile.name, s.status, s.reasons) == (element, profile, "UYGUN", ())
    assert (s.force, s.pressure / MPA, s.required_length * 1e3) == close((force, pressure, length))
    assert s.x == a.inp.elements[s.spec.element_index].x and a.sres.mount_side(element) == side


@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_other_results(ratio):
    a = run("kamali_mil", ratio)
    assert a.res.torque == close(196.218) and a.res.min_diameter * 1e3 == close(23.570)
    for reaction in (a.res.reaction_a, a.res.reaction_b):
        assert (abs(reaction.ry), abs(reaction.rz)) == close((476.12, 1308.12))
    first, second = a.sres.bearings
    assert (first.selected.name, second.selected.name) == ("6006", "6007")
    assert (first.life_hours, first.s0, second.life_hours, second.s0) == close((22242, 5.962, 40130, 7.327))
    key, = a.sres.keys
    assert (key.size.b * 1e3, key.size.h * 1e3, key.length * 1e3) == close((8, 7, 63))
    r = a.stiff
    assert (abs(r.y_max.value) / UM, r.y_max.x) == close((38.105, 0.292))
    assert [abs(y.value) / UM for y in r.y_elements] == close([25.127, 22.415])
    assert (abs(r.slope_a) * 1e4, abs(r.slope_b) * 1e4) == close((3.7374, 3.7358))
    assert [c.speed for c in r.critical[:2]] == close([29743, 59585])


@pytest.mark.parametrize("name, deflection, slope, speed, twist, place", [
    ("kamali_mil", 38.105, 3.7374, 29743, (0.01973, 0.03046), "Ø30 kademesi"),
    ("rijitlik-kamalı", 33.777, 4.7584, 26069, (0.01336, 0.02563), "Ø22 kademesi"),
    ("ara_mil-kamalı", 48.832, None, 34441, None, "8×32×36 kademesi"),
    ("iki-kamalı", 38.105, None, 29266, (0.02611, 0.05400), "6×26×30 kademesi"),
    ("bölünmüş", 36.575, None, 30135, (0.01973, 0.03046), "Ø30 kademesi"),
])
def test_stiffness(name, deflection, slope, speed, twist, place):
    r = run(name).stiff
    assert abs(r.y_max.value) / UM == close(deflection) and r.critical[0].speed == close(speed)
    assert slope is None or abs(r.slope_a) * 1e4 == close(slope)
    assert twist is None or (r.twist_mean, r.twist_worst.rate) == close(twist)
    assert r.twist_worst.place == place and f"({place}); önerilen sınır" in r.twist_text


TORSION_KEY = "Burulma değişken: federin emniyet değerlerini"
TORSION_SPLINE = "Burulma değişken: kamalı milde izin verilen basıncı (p_em) değişken yüke göre girin."
AXIAL_SPLINE = "Kamalı mil eksenel kuvvet taşımaz; eksenel kuvvet omuz, burç ya da segmanla karşılanmalı."
NOTICES = {         # uyarılar; R = 1'de notlar; R = 0 ve −1'de notlar
    "kamali_mil": (["Burulma:"], [], [TORSION_KEY, TORSION_SPLINE]),
    "rijitlik-kamalı": (["Burulma:", "Dişli göbeği x=120 mm'deki r=1,5 mm yuvarlatmaya biniyor"], [],
                        [TORSION_KEY, TORSION_SPLINE]),
    "ara_mil-kamalı": (["Burulma:"], ["Feder eksenel kuvvet taşımaz", AXIAL_SPLINE, "Eksenel kuvvet için omuz yok:"],
                       [TORSION_KEY, "Feder eksenel kuvvet taşımaz", TORSION_SPLINE, AXIAL_SPLINE,
                        "Eksenel kuvvet için omuz yok:"]),
    "iki-kamalı": (["Burulma:"], [], [TORSION_SPLINE]),
    "bölünmüş": (["Burulma:"], [], [TORSION_KEY, TORSION_SPLINE]),
}


@pytest.mark.parametrize("name", NOTICES)
@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_notices_and_verdict(name, ratio):
    a = run(name, ratio)
    warnings, constant, variable = NOTICES[name]
    for kind, expected in (("UYARI", warnings), ("NOT", constant if ratio == 1 else variable)):
        texts = [n.text for n in a.notices() if n.kind == kind]
        assert len(texts) == len(expected) and all(t.startswith(e) for t, e in zip(texts, expected)), texts
    failed = [s.section.name for s in a.fres.sections if s.status != "UYGUN"]
    if (name, ratio) == ("iki-kamalı", -1):
        assert a.overall == "YETERSİZ" and failed == ["Kademe 3"]
    else:
        assert a.overall == "UYGUN" and failed == []
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert text.count(f"Not: {TORSION_SPLINE}") == (ratio != 1)          # iki kamalı mil olsa da bir kez


def test_too_much_pressure_fails_the_design():
    a = analyze(with_spline(p_allow_mpa=13.5))
    reason = "yan yüzey basıncı 13,98 > 13,5 MPa"
    s, = a.sres.splines
    assert (s.status, s.reasons, a.overall) == ("YETERSİZ", (reason,), "YETERSİZ")
    assert failure_reasons(a.fres, a.sres, a.stiff) == [f"Dişli kamaları: {reason}"]
    assert part_rows(a.sres)[-1] == ["Dişli", "Kamalı mil", "8×36×42", "p = 13,98 > 13,5 MPa, l_ger = 41,41 mm",
                                     "iki uçtan", "YETERSİZ"]
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert f"Sonuç: YETERSİZ ({reason})" in text and "= 41,41 mm > b = 40 mm" in text


# ------------------------------------------------------------------ iç çap ve dış çap

INNER = {"kamali_mil": 36, "rijitlik-kamalı": 26}


@pytest.mark.parametrize("ratio", [1, -1])
@pytest.mark.parametrize("name", INNER)
def test_same_as_a_plain_shaft_of_the_inner_diameter(name, ratio):
    """Kamalı kademesi iç çapta çizilmiş, kamasız ve βk'leri elle girilmiş aynı mil: dayanım ve rijitlik birebir aynı."""
    splined = with_ratio(design(name), ratio)
    del splined["cad"]
    for i, s in enumerate(splined["fatigue"]["sections"]):
        s.update(notch="elle", beta_k=1.5 + i / 10)
    plain = copy.deepcopy(splined)
    del plain["splines"]
    plain["fatigue"]["steps"][1]["diameter_mm"] = INNER[name]
    a, b = analyze(splined), analyze(plain)

    def values(x):
        r = x.stiff
        return [*((p.value, p.x) for p in (r.y_max, r.y_span, r.slope_max, *r.y_elements)), r.slope_a, r.slope_b,
                *(c.speed for c in r.critical), r.twist_mean, r.twist_worst.rate, r.twist_worst.diameter]
    assert values(a) == values(b)
    assert checked(a.fres.sections) == checked(b.fres.sections)
    assert [s.governing.stress.b0.value for s in a.fres.sections] == [s.governing.stress.b0.value for s in b.fres.sections]


def neighbour_step(data, index, diameter):
    """Kamalı kademenin sağındaki kademenin çapı; yuvarlatmalar yeni yarıçap farkına sığmaz, βk'ler elle verilir."""
    data["fatigue"]["steps"][index]["diameter_mm"] = diameter
    del data["cad"]
    for s in data["fatigue"]["sections"]:
        if s["notch"] == "kademe":
            s["beta_k"] = 1.5


def test_hub_passes_only_over_steps_up_to_the_inner_diameter():
    """Ø38 iç çaptan (36) büyük, dış çaptan (42) küçük: kamalı göbek geçemez. Ø36 geçilir."""
    for diameter, right in ((38, False), (36, True)):
        data = with_spline()
        neighbour_step(data, 2, diameter)
        del data["bearings_design"]
        gear = next(m for m in analyze(data).sres.mounting if m.label == "Dişli")
        assert (gear.from_left, gear.from_right, gear.bore) == (True, right, close(0.036))


def test_other_parts_pass_over_the_outer_diameter():
    """Ø40 deliği olan yatak, iç çapı 36 olan kamalı Ø42'nin üstünden geçemez."""
    data = with_spline()
    neighbour_step(data, 2, 40)
    a = analyze(data)
    bearing = next(m for m in a.sres.mounting if m.label == "Yatak B")
    assert (bearing.from_left, bearing.from_right, bearing.bore) == (False, True, None)
    assert a.sres.bearings[1].selected.bore == close(0.040)


def test_hub_that_cannot_be_mounted():
    data = with_spline("bölünmüş")
    neighbour_step(data, 3, 38)
    del data["bearings_design"]
    a = analyze(data)
    s, = a.sres.splines
    assert s.status == "UYGUN" and a.sres.part_status(s) == a.overall == "YETERSİZ"
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert "Takılacağı uç: monte edilemez" in text and "Seçim sonucu: UYGUN; montaj: YETERSİZ" in text
    assert part_rows(a.sres)[-1][-2:] == ["monte edilemez", "YETERSİZ"]


@pytest.mark.parametrize("steps, limits, profiles, sides, overall", [
    ((42, 42, 48), (40, 40), ("8×36×42", "8×36×42"), ["sol", "sol"], "UYGUN"),
    ((42, 42, 35), (40, 40), ("8×36×42", "8×36×42"), ["iki uçtan", "iki uçtan"], "UYGUN"),
    ((48, 42, 42), (40, 40), ("8×42×48", "8×36×42"), ["iki uçtan", None], "YETERSİZ"),  # sağdaki Ø42 kamasız
    ((40, 42, 48), (40, 40), ("8×36×40", "8×36×42"), ["sol", None], "YETERSİZ"),        # iç çap aynı, profil başka
    ((32, 32, 36), (40, 20), ("6×28×32", "6×26×32"), ["sol", None], "YETERSİZ"),        # dış çap aynı, profil başka
])
def test_hub_slides_over_splines_of_the_same_profile(steps, limits, profiles, sides, overall):
    """İki dişlisi de kamalı ara mil: kademeler Ø26, 1. dişli, 2. dişli, sağdaki omuz, Ø26. Kamalar aynı profille
    sürüyorsa iki kademenin sınırında (x = 100) kritik kesit istenmez."""
    data = design("ara_mil")
    del data["keys"], data["bearings_design"], data["stiffness"]
    edges = (-12, 15, 100, 165, 185, 212)
    data["fatigue"]["steps"] = [{"start_mm": a, "end_mm": b, "diameter_mm": d}
                                for a, b, d in zip(edges, edges[1:], (26, *steps, 26))]
    data["fatigue"]["sections"] = [{"name": f"Kesit {x}", "x_mm": x, "notch": "kademe", "beta_k": 1.5}
                                   for x in (15, 60, 100, 140, 165, 185) if x != 100 or profiles[0] != profiles[1]]
    data["splines"] = [{"name": f"{i}. dişli kamaları", "location": i, "hub_width_mm": 45, "p_allow_mpa": p}
                       for i, p in zip((1, 2), limits)]
    a = analyze(data)
    gears = [m for m in a.sres.mounting if m.label.endswith("dişli")]
    assert tuple(s.profile.name for s in a.sres.splines) == profiles
    assert [m.side for m in gears] == sides and a.overall == overall
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert "ancak o da aynı profille kamalıysa geçer." in text


def test_hub_width_enters_the_collision_check():
    """Kamalı kademede başka parça olamaz ve göbek kademeye sığar; çakışma listesinde yine de kendi genişliğiyle durur."""
    a = run("iki-kamalı")
    spans = [(s.label, s.start * 1e3, s.end * 1e3) for s in a.sres.spans if s.label.endswith("göbeği")]
    assert spans == [("Dişli göbeği", close(75), close(115)), ("Kaplin göbeği", close(215), close(285))]
    lines = [" ".join(line.split()) for line in lines_of(print_selection_report, a.inp, a.sres)]
    assert "Dişli göbeği 75,0 … 115,0 mm" in lines and "Çakışma yok." in lines


@pytest.mark.parametrize("ratio, lines", [
    (1, ["2. dişli, Ø36: 744,25 N sağa → sağ yüz, omuz yok (yandaki kademe Ø30)"]),
    (-1, ["2. dişli, Ø36: 744,25 N sağa → sağ yüz, omuz yok (yandaki kademe Ø30)",
          "2. dişli, Ø36: 744,25 N sola (r = −1) → sol yüz, omuz x = 110 mm, Ø42, boşluk 5 mm"]),
])
def test_shoulders(ratio, lines):
    """Eksenel kuvveti kamalar taşımaz: omuz dış çapla aranır, boşluk göbek genişliğiyle ölçülür."""
    a = run("ara_mil-kamalı", ratio)
    printed = [line.strip() for line in lines_of(print_selection_report, a.inp, a.sres)]
    assert [line for line in printed if line.startswith("2. dişli, Ø36:")] == lines
    assert a.sres.shoulder_note == run("ara_mil", ratio).sres.shoulder_note
    supports = [s for s in a.sres.supports if s.label == "2. dişli" and s.direction < 0]
    assert [(s.side, s.has_shoulder, s.boundary * 1e3, s.gap * 1e3, s.force) for s in supports] \
        == ([(-1, True, close(110), close(5), close(744.25))] if ratio == -1 else [])


# ------------------------------------------------------------------ kapsam ve uyuşmazlık

def missing(a):
    return [w for w in a.sres.coverage_warnings if "kritik kesitler listesinde yok" in w]


def without_section(data, x):
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != x]
    return data


def test_end_of_the_splines_is_wanted():
    a = analyze(without_section(with_spline("bölünmüş"), 60))
    assert missing(a) == ["Kamaların bittiği yer (x = 60,0 mm) kritik kesitler listesinde yok."]
    assert a.overall == "UYGUN (eksik kesit var)"
    assert [n.text for n in a.notices() if "listesinde yok" in n.text] == missing(a)
    assert missing(run("bölünmüş")) == [] and missing(run("kamali_mil")) == []


@pytest.mark.parametrize("name, x, start", [
    ("ara_mil-kamalı", 140, "1. aşamada bulunan kritik kesit"), ("iki-kamalı", 250, "Kaplin kamaları yeri (x = 250,0 mm)"),
])
def test_place_of_the_splines_is_wanted_once(name, x, start):
    """2. aşamanın istediği yer (kritik kesit, değişken burulmada eleman) ikinci kez yazılmaz."""
    warning, = missing(analyze(without_section(with_spline(name, 1), x)))
    assert warning.startswith(start) and f"x = {x},0" in warning
    warning, = missing(analyze(without_section(with_spline(name, -1), x)))
    assert "kamaları" not in warning


@pytest.mark.parametrize("notch, beta, warned", [
    ("feder yuvası", "auto", True), ("feder yuvası", 1.6, True), ("sıkı geçme", "auto", True), ("Sıkı Geçme", 1.6, True),
    ("kamalı mil", 1.6, False), ("kama dibi", 1.6, False),
])
def test_notch_and_connection_mismatch(notch, beta, warned):
    data = with_spline()
    section(data, "Dişli kamaları").update(notch=notch, beta_k=beta)
    found = [(n.kind, n.text) for n in analyze(data).notices() if "bağlanıyor" in n.text]
    assert len(found) == warned
    if warned:
        kind, text = found[0]
        assert kind == "UYARI" and "dişli mile kamalarla bağlanıyor" in text and notch.lower() in text.lower()


def test_splined_section_on_a_keyed_element():
    """Federli elemanda 'kamalı mil' çentiği: kesit kamalı kademede olmadığından girdi hatası; elle βk'de serbest."""
    data = with_spline()
    section(data, "Kaplin feder yuvası")["notch"] = "kamalı mil"
    with pytest.raises(InputError, match="kamalı bir kademede değil"):
        parse_input(data)
    section(data, "Kaplin feder yuvası")["beta_k"] = 1.6
    parse_input(data)


# ------------------------------------------------------------------ hatalar

def errors(*changes, name="kamali_mil", **fields):
    data = with_spline(name, **fields)
    for change in changes:
        change(data)
    return data


def on_gear(joint):
    def change(data):
        if joint == "keys":
            data["keys"][0]["location"] = 1
        else:
            data["press_fits"] = [{"name": "Geçme", "location": 1, "hub_width_mm": 40, "hub_outer_mm": 80, "friction": 0.12,
                                   "slip_safety": 2, "hub_yield_mpa": 335}]
    return change


def second_spline(data):
    data["splines"].append(copy.deepcopy(data["splines"][0]))


def only_stage1(data):
    for block in ("fatigue", "bearings_design", "keys", "cad", "stiffness"):
        del data[block]


@pytest.mark.parametrize("make, message", [
    (lambda: errors(on_gear("keys")), r"Dişli için hem feder \('keys'\) hem kamalı mil \('splines'\)"),
    (lambda: errors(on_gear("press_fits")), r"Dişli için hem sıkı geçme \('press_fits'\) hem kamalı mil \('splines'\)"),
    (lambda: errors(second_spline), r"Aynı yere \(1\) birden fazla kamalı mil"),
    (lambda: errors(hub_width_mm=0), r"Göbek genişliği .*splines\[?.?1.*sıfırdan büyük"),
    (lambda: errors(hub_width_mm=-40), "Göbek genişliği .* sıfırdan büyük"),
    (lambda: errors(p_allow_mpa=0), "p_em .* sıfırdan büyük"), (lambda: errors(p_allow_mpa=-1), "p_em .* sıfırdan büyük"),
    (lambda: errors(p_allow_mpa="çok"), "bir sayı olmalı"),
    (lambda: errors(centering="dıştan"), "Merkezleme"), (lambda: errors(centering=1), "Merkezleme"),
    (lambda: errors(lambda d: d["splines"][0].pop("p_allow_mpa")), r"Zorunlu alan eksik: 'splines\[1\].p_allow_mpa'"),
    (lambda: errors(lambda d: d["splines"][0].pop("hub_width_mm")), r"splines\[1\].hub_width_mm"),
    (lambda: errors(teeth=8), "Bilinmeyen alan"),
    (lambda: errors(lambda d: d.update(splines=[])), "en az bir kamalı mil"),
    (lambda: errors(lambda d: d.update(splines={"name": "x"})), "en az bir kamalı mil"),
    (lambda: errors(location=3), "'Dişli kamaları' kamalı milinin yeri .* 1 ya da 2"),
    (lambda: errors(location="gear"), "kamalı milinin yeri .* 1 ya da 2"),
    (lambda: errors(name="rijitlik-kamalı", location=1), "'gear' .dişli. ya da 'coupling'"),
    (lambda: errors(only_stage1), r"Kamalı mil \('splines'\) için 'fatigue.steps'"),
    (lambda: errors(lambda d: d["fatigue"]["sections"].append(
        {"name": "Uç", "x_mm": 170, "notch": "kamalı mil", "beta_k": "auto"})),
     r"'Uç' kesitinin çentiği kamalı mil ama x = 170 mm kamalı bir kademede değil. Kamalı kademeler: 15–140 mm"),
    (lambda: errors(lambda d: d.pop("splines")), "'Dişli kamaları' .* Kamalı kademeler: yok"),
])
def test_input_errors(make, message):
    with pytest.raises(InputError, match=message):
        parse_input(make())


@pytest.mark.parametrize("x", [15, 140])
def test_splined_section_at_the_edge_of_the_step(x):
    """Otomatik 'kamalı mil' kesiti kamalı kademenin kenarında da olabilir."""
    data = with_spline()
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != x] + \
        [{"name": "Kenar", "x_mm": x, "notch": "Kamalı Mil", "beta_k": "auto"}]
    s = analyze(data).fres.sections[-1]
    assert s.factors.kind == KIND_SPLINE and s.diameter * 1e3 == close({15: 30, 140: 35}[x])


def step_diameter(data, diameter):
    neighbour_step(data, 1, diameter)


@pytest.mark.parametrize("make, message", [
    (lambda: errors(lambda d: step_diameter(d, 35.5)),
     r"Dişli kamaları \(dişli\): kademe çapı Ø35,5 mm .*ISO 14.* yok. Geçerli dış çaplar \[mm\]: 14, 16, 20, 22, 25, 26, .*"
     r"120, 125\."),
    (lambda: errors(hub_width_mm=91), r"göbek \(49,5–140,5 mm\) oturduğu kademeye \(15,0–140,0 mm, Ø42\) sığmıyor"),
    (lambda: errors(lambda d: d["bearings"].update(b_mm=130)), "B yatağı .*Kamalı kademede başka parça olamaz; "
                                                               "kademeyi ikiye bölün."),
    (lambda: errors(lambda d: d["bearings"].update(a_mm=20)), "A yatağı .*Kamalı kademede başka parça olamaz"),
    (lambda: errors(lambda d: d["elements"][1].update(x_mm=30), lambda d: d.pop("keys"),
                    lambda d: section(d, "Kaplin feder yuvası").update(notch="özel", beta_k=1.5)),
     "kaplin .x = 30,0 mm. da var. Kamalı kademede başka parça olamaz"),
])
def test_design_errors(make, message):
    with pytest.raises(DesignError, match=message):
        analyze(make())


def test_unknown_outer_diameter():
    with pytest.raises(DesignError, match="Ø35 mm kamalı mil tablosunda"):
        select(35, 100, 40, "inner", 40)


def test_hub_that_just_fits():
    assert analyze(with_spline(hub_width_mm=90)).sres.splines[0].hub_end == close(0.140)


# ------------------------------------------------------------------ STEP

VOLUMES = {"kamali_mil": (289086.6, 2.2693), "rijitlik-kamalı": (180894.0, None), "iki-kamalı": (282274.1, None),
           "bölünmüş": (298025.6, None)}


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    """Tasarımın STEP dosyası: (hacim ve kütle, dosyadan okunan şekil)."""
    cq = pytest.importorskip("cadquery")
    from shaft_sizing.cad_model import create_step_model
    folder, made = tmp_path_factory.mktemp("step"), {}

    def make(name):
        if name not in made:
            a = run(name)
            path = folder / f"mil{len(made)}.step"
            made[name] = create_step_model(a.inp, a.sres, path), cq.importers.importStep(str(path))
        return made[name]
    return make


@pytest.mark.parametrize("name", VOLUMES)
def test_step_volume(name, model):
    """Tolerans 0,2 mm³: omuz yuvarlatmasının oluklarda kalan parçası bundan çok büyüktür."""
    volume, mass = VOLUMES[name]
    made, shape = model(name)
    assert made.volume * 1e9 == pytest.approx(volume, abs=0.2) and not made.warnings
    assert mass is None or made.mass == close(mass)
    solid, = shape.solids().vals()
    assert solid.isValid() and solid.Volume() == pytest.approx(made.volume * 1e9, rel=1e-6)


def test_step_bounding_box(model):
    box = model("kamali_mil")[1].val().BoundingBox()
    assert (box.xmin, box.xmax, box.ymin, box.ymax, box.zmin, box.zmax) == \
        pytest.approx((-10, 292, -21, 21, -21, 21), abs=0.01)


@pytest.mark.parametrize("name, x, teeth, inner, outer, width", [
    ("kamali_mil", 77, 8, 36, 42, 7), ("rijitlik-kamalı", 119.7, 6, 26, 30, 6), ("iki-kamalı", 250, 6, 26, 30, 6),
])
def test_teeth_and_gaps(name, x, teeth, inner, outer, width, model):
    """Bir kama +Z'de, kama araları iç çapa kadar boş; rijitlik-kamalı'da x = 119,7 omuz yuvarlatmasının içidir."""
    import cadquery as cq
    solid = model(name)[1].solids().val()

    def inside(radius, angle, side=0.0):
        """+Z'den ölçülen açıda, radyal doğrudan yana 'side' kadar kaymış nokta."""
        s, c = math.sin(math.radians(angle)), math.cos(math.radians(angle))
        return solid.isInside(cq.Vector(x, radius * s + side * c, radius * c - side * s), 1e-6)
    pitch = 360 / teeth
    for i in range(teeth):
        assert inside(outer / 2 - 0.1, i * pitch) and not inside(inner / 2 + 0.1, (i + 0.5) * pitch), i
        assert inside(inner / 2 - 0.1, (i + 0.5) * pitch)
        middle = (inner + outer) / 4
        assert all(inside(middle, i * pitch, side) for side in (0.49 * width, -0.49 * width))
        assert not any(inside(middle, i * pitch, side) for side in (0.51 * width, -0.51 * width))


def test_area_of_the_model(model):
    """Modelin kesiti profilin formülle bulunan alanıyla aynı; kademenin dışında kama yok."""
    import cadquery as cq
    shape = model("kamali_mil")[1]
    profile = run("kamali_mil").sres.splines[0].profile
    slice_ = shape.intersect(cq.Workplane("YZ", origin=(60, 0, 0)).circle(30).extrude(1))
    assert slice_.val().Volume() == pytest.approx(profile.area * 1e6, rel=1e-6)
    neighbour = shape.intersect(cq.Workplane("YZ", origin=(150, 0, 0)).circle(30).extrude(1))
    assert neighbour.val().Volume() == pytest.approx(math.pi * 35**2 / 4, rel=1e-6)


# ------------------------------------------------------------------ rapor, tablolar, grafik, PDF

@pytest.mark.parametrize("name, ratio", [(name, ratio) for name in SPLINE_DESIGNS for ratio in (1, 0, -1)])
def test_report_arithmetic(name, ratio):
    count, wrong = check_lines([with_powers(line) for line in report_lines(run(name, ratio))])
    assert wrong == [] and count >= 90, count


def splined_32(torque_kw=15):
    """Kamalı kademesi Ø32: iki profil denenir."""
    data = with_spline(p_allow_mpa=30)
    data["power_kw"] = torque_kw
    for step, diameter in zip(data["fatigue"]["steps"], (25, 32, 25, 25)):
        step["diameter_mm"] = diameter
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] == 95]
    del data["cad"], data["bearings_design"], data["keys"]
    return data


def test_both_tried_profiles_are_in_the_report():
    a = analyze(splined_32())
    s, = a.sres.splines
    lines = [line.strip() for line in lines_of(print_selection_report, a.inp, a.sres)]
    assert [line for line in lines if line.startswith("Profil (ISO 14")] == [
        "Profil (ISO 14, hafif seri): z×d×D = 6×28×32, kama genişliği B = 7 mm",
        "Profil (ISO 14, orta seri): z×d×D = 6×26×32, kama genişliği B = 6 mm"]
    assert "D = 32 mm'de iki profil var; 6×28×32 yetmedi, 6×26×32 denendi." in lines
    assert len([line for line in lines if line.startswith("p = Ft/(h·b·z·k)")]) == 2 and s.status == "UYGUN"
    count, wrong = check_lines(report_lines(a))
    assert wrong == [] and count >= 50
    assert a.fres.sections[0].diameter * 1e3 == close(26)            # seçilen profilin iç çapı
    single = analyze(splined_32(5))
    assert [c.profile.name for c in single.sres.splines[0].tried] == ["6×28×32"]
    assert single.fres.sections[0].diameter * 1e3 == close(28)
    assert not any("iki profil" in line for line in lines_of(print_selection_report, single.inp, single.sres))


def test_selection_report():
    a = run("kamali_mil", -1)
    lines = lines_of(print_selection_report, a.inp, a.sres)
    text = "\n".join(lines)
    assert "3. AŞAMA – RULMAN VE MİL-GÖBEK BAĞLANTISI SEÇİMİ" in lines and "2. Mil-göbek bağlantıları" in lines
    assert text.index("■ Kaplin federi") < text.index("■ Dişli kamaları – dişli, x = 95,0 mm, D = 42 mm, göbek 40 mm")
    for part in ("Merkezleme: içten; yükü taşıyan kamaların payı k = 0,75", "r_m = (d + D)/4 = (36 + 42)/4 = 19,5 mm",
                 "h = (D − d)/2 = (42 − 36)/2 = 3 mm", "Ft = T/r_m = 196,218/(19,5·10⁻³) = 10062,48 N",
                 "p = Ft/(h·b·z·k) = 10062,48/(3·40·8·0,75) = 13,98 MPa ≤ 40 MPa",
                 "l_ger = Ft/(h·z·k·p_em) = 10062,48/(3·8·0,75·40) = 13,98 mm ≤ b = 40 mm", "Takılacağı uç: iki uçtan",
                 "Ø42, iç çap 36: sol uygun, sağ uygun → iki uçtan takılır"):
        assert part in text, part
    side = run("rijitlik-kamalı")
    assert "Merkezleme: yandan; yükü taşıyan kamaların payı k = 0,9" in \
        "\n".join(lines_of(print_selection_report, side.inp, side.sres))


def test_order_of_the_connections():
    """Federler, sıkı geçmeler, kamalı miller."""
    data = with_spline("ara_mil-kamalı", 1)
    data["keys"] = []
    del data["keys"]
    data["press_fits"] = [{"name": "1. dişli geçmesi", "location": 1, "hub_width_mm": 45, "hub_outer_mm": 80,
                           "friction": 0.12, "slip_safety": 1.5, "hub_yield_mpa": 335}]
    section(data, "1. dişli feder yuvası").update(notch="sıkı geçme")
    a = analyze(data)
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert text.index("■ 1. dişli geçmesi") < text.index("■ 2. dişli kamaları")
    assert [row[1] for row in part_rows(a.sres)][2:] == ["Sıkı geçme", "Kamalı mil"]


def test_fatigue_and_stiffness_reports():
    a = run("iki-kamalı", -1)
    text = "\n".join(lines_of(print_fatigue_report, a.inp, a.fres))
    for part in ("15…140 mm Ø42 (8×36×42)", "208…292 mm Ø30 (6×26×30)", "d = 36,0 mm (kamalı kademe: iç çap)",
                 "d = 26,0 mm (kademe geçişi: küçük çap; kamalı kademe: iç çap)",
                 "βk_b = exp(4,2·10⁻⁷·Rm²) = exp(4,2·10⁻⁷·600,0²) = 1,163",
                 "βk_e = 1 + 0,45·(βk_b − 1) = 1 + 0,45·(1,163 − 1) = 1,073", SPLINE_DIAMETER_NOTE):
        assert part in text, part
    assert SPLINE_DIAMETER_NOTE == "Kamalı kademede d, kamaların iç çapıdır."
    keyed = run("ara_mil")
    assert SPLINE_DIAMETER_NOTE not in "\n".join(lines_of(print_fatigue_report, keyed.inp, keyed.fres))
    text = "\n".join(lines_of(print_stiffness_report, a.inp, a.stiff, a.overall))
    for part in ("Kamalı kademede d kamaların iç çapıdır; I, A ve kütle onunla hesaplanır.",
                 "15…140 mm, Ø42 (8×36×42), iç çap Ø36: I = 82448 mm⁴", "208…250 mm, Ø26 (6×26×30 kademesi, iç çap)",
                 "(6×26×30 kademesi)"):
        assert part in text, part


def test_parts_list():
    a = run("kamali_mil", -1)
    assert part_rows(a.sres) == [
        ["Yatak A", "6006", "30×55×13", "C = 13,80 kN, Lh = 22.242 saat, s0 = 5,96", "sol", "UYGUN"],
        ["Yatak B", "6007", "35×62×14", "C = 16,80 kN, Lh = 40.130 saat, s0 = 7,33", "sağ", "UYGUN"],
        ["Kaplin", "Feder A", "8×7×63", "p_mil = 59,5, p_göbek = 72,1, τ = 29,7 MPa", "sağ", "UYGUN"],
        ["Dişli", "Kamalı mil", "8×36×42", "p = 13,98 ≤ 40 MPa, l_ger = 13,98 mm", "iki uçtan", "UYGUN"]]
    header, *rows = lines_of(print_parts_list, a.sres)
    assert {row.index("UYGUN") for row in rows} == {header.index("Durum")}


def test_profile_figure():
    """Kademe dış çapla çizilir; iç çapta iki ince çizgi, göbeğin altında genişlik ve profil."""
    a = run("kamali_mil", -1)
    _, ax = build_profile_figure(a.inp, a.fres, a.sres, a.overall)
    assert "Dişli Ø150\ngöbek 40, 8×36×42" in [t.get_text() for t in ax.texts]
    assert ax.get_title(loc="left").startswith("Kademeli mil profili, rulmanlar ve mil-göbek bağlantıları")
    boxes = [(p.get_x(), p.get_y(), p.get_width(), p.get_height()) for p in ax.patches if hasattr(p, "get_width")]
    assert close((15, -21, 125, 42)) in boxes and close((75, -75, 40, 150)) in boxes
    thin = sorted(tuple(line.get_ydata()) for line in ax.lines if list(line.get_xdata()) == close([15, 140]))
    assert thin == [close((-18, -18)), close((18, 18))]
    keyed = run("ara_mil")
    _, ax = build_profile_figure(keyed.inp, keyed.fres, keyed.sres)
    assert not any(line.get_linewidth() == 0.7 for line in ax.lines)


@pytest.mark.parametrize("name", ["kamali_mil", "ara_mil-kamalı"])
@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_labels_of_the_profile_and_smith_figures(name, ratio):
    """Yazılar eksenin içinde kalır ve birbirine binmez."""
    a = run(name, ratio)
    fig, ax = build_profile_figure(a.inp, a.fres, a.sres, a.overall)
    fig.canvas.draw()
    frame = ax.get_window_extent()
    sections = [t for t in ax.texts if t.get_rotation() == 90]
    parts = [t for t in ax.texts if t.get_rotation() != 90 and not t.get_text().startswith("Ø")]
    assert len(sections) == len(a.fres.sections) and len(parts) == 4
    assert crossing(sections) == crossing(parts) == []
    for t in (*sections, *parts):
        box = t.get_window_extent()
        assert box.y1 <= frame.y1 + 0.5 and box.y0 >= frame.y0 - 0.5, t.get_text()
    fig, zoom = build_smith_figure(a.inp, a.fres)
    fig.canvas.draw()
    assert crossing(zoom.texts) == []
    assert all(s.section.name in " ".join(t.get_text() for t in zoom.texts) for s in a.fres.sections)


def pdf_rows(a, path):
    """PDF'in aynı satırda duran sözcükleri ve bütün metni."""
    fitz = pytest.importorskip("pymupdf")
    with fitz.open(write_pdf(a, [], path)) as doc:
        rows = set()
        for page in doc:
            lines = {}
            for x, _, _, bottom, word, *_ in page.get_text("words"):
                lines.setdefault(round(bottom), []).append((x, word))
            rows |= {" ".join(word for _, word in sorted(line)) for line in lines.values()}
        return rows, " ".join(" ".join(page.get_text() for page in doc).split())


@pytest.mark.parametrize("name, ratio", [*(("kamali_mil", r) for r in (1, 0, -1)),
                                         *(("ara_mil-kamalı", r) for r in (1, 0, -1)), ("rijitlik-kamalı", 1)])
def test_pdf(name, ratio, tmp_path):
    from shaft_sizing.fatigue_report import section_rows
    from shaft_sizing.stiffness_report import critical_rows
    a = run(name, ratio)
    rows, text = pdf_rows(a, tmp_path / "rapor.pdf")
    s, = a.sres.splines
    centering = {"inner": "içten", "side": "yandan"}[s.spec.centering]
    for row in ("Kamalı mil Yer Göbek [mm] Merkezleme p_em [MPa]",
                f"{s.spec.name} {s.element} {s.spec.hub_width * 1e3:g} {centering} {s.spec.p_allow / 1e6:g}",
                f"{s.seat.start * 1e3:g} {s.seat.end * 1e3:g} {s.seat.diameter * 1e3:g} ({s.profile.name})",
                *(" ".join(row) for row in (*part_rows(a.sres), *critical_rows(a.stiff))),
                *(" ".join(row) for row in section_rows(a.fres) if len(row[1]) < 16)):
        assert row in rows, row
    assert SPLINE_DIAMETER_NOTE in text
    assumptions, sources = text[text.index("F. Varsayımlar"):].split("G. Kaynaklar")
    for part in ("Kamalar, kamalı kademe boyunca açılır. Dayanım ve rijitlik kamaların iç çapıyla hesaplanır.",
                 "otomatik βk yalnız kama diplerini kapsar; göbeğin kenar etkisi ve kama çıkışı hesaba katılmaz"):
        assert part in assumptions, part
    assert "ISO 14" in sources and "V. Temiz, Mil-Göbek Bağlantıları" in sources
    assert "Kamalar, kamalı" not in pdf_rows(run("ara_mil"), tmp_path / "b.pdf")[1]


# ------------------------------------------------------------------ form

@pytest.mark.parametrize("name", SPLINE_DESIGNS)
@pytest.mark.parametrize("centering", ["dosyadaki", "side"])
def test_form_round_trip(name, centering):
    """Kamalı milli tasarım açıldığı biçimde ('gear'/'coupling' ya da 'elements') kaydedilir."""
    data = design(name)
    data.setdefault("cad", {"fillets": [{"x_mm": x, "r_mm": 1.5} for x in (15, 85, 110, 170)], "chamfer_mm": 1,
                            "density_kg_m3": 7850})
    if centering == "side":
        data["splines"][0]["centering"] = "side"
    form = assert_round_trip(data)
    loc = "gear" if data["splines"][0]["location"] in (1, "gear") else "coupling"
    assert form[f"{loc}_joint"] == "Kamalı mil"
    assert form[f"{loc}_spline_centering"] == ("Yandan" if "centering" in data["splines"][0] else "İçten")
    assert parse_input(form_to_data(form)) == parse_input(data)


def test_inner_centering_is_not_written():
    data = design("kamali_mil")
    data["splines"][0]["centering"] = "inner"
    assert form_to_data(form_from_data(data)) == design("kamali_mil")


def test_new_splines_from_the_form():
    """Federden kamalı mile: ad hazırdır, boş kalan zorunlu alan bildirilir; öbür bağlantının yazılanları durur."""
    form = form_from_data(design("ara_mil"))
    form["gear_joint"] = "Kamalı mil"
    with pytest.raises(InputError, match="1. dişli kamaları, göbek genişliği boş"):
        form_to_data(form)
    form["gear_spline_hub_width_mm"] = "45"
    with pytest.raises(InputError, match="1. dişli kamaları, p_em boş"):
        form_to_data(form)
    form["gear_spline_p_allow_mpa"] = "40,5"
    data = form_to_data(form)
    assert data["splines"] == [{"name": "1. dişli kamaları", "location": 1, "hub_width_mm": 45, "p_allow_mpa": 40.5}]
    assert [k["location"] for k in data["keys"]] == [2] and "press_fits" not in data
    form["gear_joint"] = "Feder"
    assert form_to_data(form) == form_to_data(form_from_data(design("ara_mil")))


def test_names_follow_the_element_kind():
    old = form_from_data(design("kamali_mil"))
    form = old | {"element1": "Kasnak"}
    new = change_kinds(old, form)
    assert names_for_kinds(form_kinds(new))[0] == "Kasnak"
    assert (new["gear_spline_name"], new["gear_key_name"], new["gear_press_name"]) == \
        ("Kasnak kamaları", "Kasnak federi", "Kasnak sıkı geçmesi")
    old["gear_spline_name"] = form["gear_spline_name"] = "Özel"
    assert change_kinds(old, form)["gear_spline_name"] == "Özel"


@pytest.mark.parametrize("change", [
    second_spline, on_gear("keys"), on_gear("press_fits"), lambda d: d["splines"][0].update(centering="dıştan"),
    lambda d: d["splines"][0].update(extra=1), lambda d: d["splines"][0].update(p_allow_mpa="az"),
    lambda d: d.update(splines={"name": "x"}),
])
def test_unusable_files_are_reported(change):
    data = design("kamali_mil")
    change(data)
    with pytest.raises(InputError):
        form_from_data(data)


def test_old_format_gives_the_same_spline():
    old, new = design("rijitlik-kamalı"), to_elements(design("rijitlik-kamalı"))
    assert new["splines"][0]["location"] == 1
    a, b = analyze(old).sres.splines[0], analyze(new).sres.splines[0]
    assert (a.profile, a.tried) == (b.profile, b.tried)

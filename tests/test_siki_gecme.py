"""Sıkı geçme: H7/r6 … H7/z6 seçimi, emniyetler, montaj, kapsam uyarıları, girdi hataları ve gösterim.

Beklenen değerler programdan bağımsız hesaplanmıştır; bağıl tolerans %0,1. Uzunluk mm, basınç MPa, sıkılık µm.
"""
import copy
import math
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pytest

from shaft_sizing.assembly import DesignError
from shaft_sizing.elements import names_for_kinds
from shaft_sizing.fatigue import section_cases
from shaft_sizing.fatigue_plotting import build_profile_figure
from shaft_sizing.form_data import change_kinds, form_from_data, form_kinds, form_to_data
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import PressFitInput, ShaftStep
from shaft_sizing.pipeline import write_pdf
from shaft_sizing.press_fit import FIT_TABLE, FITS, ShaftMaterial, compliance, hub_growth, select_press_fit, shaft_growth
from shaft_sizing.selection_report import failure_reasons, part_rows, print_parts_list, print_selection_report
from tests.test_centik import checked, lines_of, with_powers
from tests.test_eleman_girdisi import assert_round_trip, changed
from tests.test_rapor_satirlari import check_lines, report_lines
from tests.test_yukler import INF, analyze, close, design, run, to_elements, with_ratio

UM, MPA, KN = 1e-6, 1e6, 1e3


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


def press(a):
    fit, = a.sres.press_fits
    return fit


def with_press(name="siki_gecme", ratio=0, **fields):
    data = with_ratio(design(name), ratio)
    data["press_fits"][0].update(fields)
    return data


# ------------------------------------------------------------------ kesitler

SECTIONS = {
    ("siki_gecme", 1): [(11.535, 25.403, 16.322), (7.4006, 18.121, 26.425), (3.8033, 12.633, 33.412),
                        (4.7608, 6.3570, 26.349), (INF, 4.6855, 22.588), (INF, 4.6855, 22.588)],
    ("siki_gecme", 0): [(10.834, 25.403, 16.509), (7.2465, 18.121, 26.543), (3.7533, 12.633, 33.535),
                        (4.0671, 6.3570, 27.462), (4.7999, 4.6855, 22.588), (4.1270, 4.6855, 23.595)],
    ("siki_gecme", -1): [(10.213, 25.403, 16.697), (7.0987, 18.121, 26.660), (3.1821, 9.1339, 35.602),
                         (2.8775, 6.1456, 30.757), (2.4868, 4.6855, 27.785), (2.1382, 4.6855, 29.302)],
    ("ara_mil-sıkı", 1): [(12.534, 28.200, 15.853), (3.5030, 8.4452, 28.910), (3.1013, 7.8967, 30.118),
                          (4.1048, 7.8383, 27.425), (3.6432, 7.2846, 28.533), (2.0659, 7.7548, 34.597),
                          (4.1031, 9.7670, 23.325)],
    ("ara_mil-sıkı", 0): [(12.150, 28.200, 15.939), (3.3490, 8.4452, 29.231), (2.9971, 7.8967, 30.377),
                          (3.8996, 7.8383, 27.742), (3.5024, 7.2846, 28.786), (2.0659, 7.7548, 34.597),
                          (4.1031, 9.7670, 23.325)],
    ("ara_mil-sıkı", -1): [(11.713, 28.017, 16.062), (2.9971, 8.4452, 30.289), (2.7402, 7.8967, 31.272),
                           (3.4415, 7.8383, 28.843), (3.1466, 7.2518, 29.774), (1.9210, 6.5386, 35.510),
                           (4.1031, 9.7670, 23.325)],
}
PRESSED_100 = {1: (5.0257, 11.937, 21.955), 0: (4.9026, 11.937, 22.032), -1: (4.5228, 11.937, 22.549)}


@pytest.mark.parametrize("name, ratio", SECTIONS)
def test_sections(name, ratio):
    for section, values in zip(run(name, ratio).fres.sections, SECTIONS[name, ratio], strict=True):
        assert checked([section])[0] == close(values), section.section.name


@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_old_format_sections(ratio):
    """x = 100 kesitinin çentiği sıkı geçme; öbür kesitler federli tasarımla aynı."""
    keyed, pressed = (checked(run(name, ratio).fres.sections) for name in ("rijitlik-oto", "rijitlik-sıkı"))
    assert pressed[1] == close(PRESSED_100[ratio])
    assert pressed[:1] + pressed[2:] == keyed[:1] + keyed[2:]


# ------------------------------------------------------------------ geçmeler

CANDIDATES = [       # geçme, U_min, U_maks, p_min, S_kayma, p_maks, S_göbek, S_mil, t [°C], F_pres [kN]
    ("H7/r6", 9, 50, 0, 0, 76.101, 2.0824, 3.2645, 202.5, 60.25),
    ("H7/s6", 18, 59, 10.145, 0.76738, 94.632, 1.6746, 2.7652, 220.4, 74.92),
    ("H7/t6", 29, 70, 32.794, 2.4805, 117.28, 1.3512, 2.3297, 242.2, 92.85),
    ("H7/u6", 45, 86, 65.738, 4.9724, 150.22, 1.0549, 1.8954, 274.0, 118.93),
    ("H7/x6", 72, 113, 121.33, 9.1774, 205.82, 0.76998, 1.4419, 327.5, 162.94),
    ("H7/z6", 111, 152, 201.63, 15.251, 286.12, 0.55388, 1.0715, 404.9, 226.51)]
REVERSED_SHAFT = [3.1847, 2.7185, 2.3033, 1.8825, 1.4372, 1.0702]


@pytest.mark.parametrize("ratio", [1, 0, -1])
def test_candidates(ratio):
    p = press(run("siki_gecme", ratio))
    assert (p.fit, p.status, p.reasons, p.element, p.x) == ("H7/t6", "UYGUN", (), "Dişli", 0.09)
    for c, expected, reversed_shaft in zip(p.candidates, CANDIDATES, REVERSED_SHAFT, strict=True):
        name, u_min, u_max, p_min, slip, p_max, hub, shaft, temperature, force = expected
        assert c.name == name and (c.u_min / UM, c.u_max / UM) == close((u_min, u_max))
        assert (c.p_min / MPA, c.slip_safety, c.p_max / MPA, c.hub_safety, c.temperature, c.press_force / KN) == \
            close((p_min, slip, p_max, hub, temperature, force)), name
        assert c.shaft_safety == close(reversed_shaft if ratio == -1 else shaft), name
        assert c.shaft_load.case.ratio == (-1 if ratio == -1 else 1)


@pytest.mark.parametrize("name, force, k, loss, spin, p, z, u, fit, chosen", [
    ("siki_gecme", 10466.6, 1.15636e-5, 13.04, 0.03273, 26.441, 12.842, 25.915, "H7/t6",
     (2.4805, 1.3512, 2.3297, 242.2)),
    ("ara_mil-sıkı", 7508.2, None, 13.04, None, 18.968, None, 20.862, "H7/t6", (1.9101, 1.2575, 2.1116, 255.7)),
    ("rijitlik-sıkı", 3183.1, None, 13.04, None, 14.072, None, 18.410, "H7/t6", (2.5932, 1.3353, 2.3111, 253.3)),
])
def test_required_and_chosen(name, force, k, loss, spin, p, z, u, fit, chosen):
    f = press(run(name))
    for value, expected in ((f.force, force), (f.compliance * MPA, k), (f.roughness_loss / UM, loss),
                            (f.rotation_loss / UM, spin), (f.p_required / MPA, p), (f.z_required / UM, z),
                            (f.u_required / UM, u)):
        assert expected is None or value == close(expected)
    c = f.chosen
    assert f.fit == fit and f.status == "UYGUN"
    assert (c.slip_safety, c.hub_safety, c.shaft_safety, c.temperature) == close(chosen)


def test_neighbours_of_the_chosen_fit():
    fits = {c.name: c for c in press(run("ara_mil-sıkı")).candidates}
    assert (fits["H7/t6"].u_min / UM, fits["H7/t6"].u_max / UM) == close((23, 64))
    assert fits["H7/s6"].slip_safety == close(0.95092) and fits["H7/u6"].hub_safety == close(1.0178)
    assert (press(run("rijitlik-sıkı")).chosen.u_min / UM, press(run("rijitlik-sıkı")).chosen.u_max / UM) == close((20, 54))
    weak = press(analyze(with_press("rijitlik-sıkı", 1, hub_yield_mpa=295)))
    assert weak.fit == "H7/t6" and weak.chosen.hub_safety == close(1.1759)
    assert weak.status == "YETERSİZ" and weak.reasons == ("göbek akma emniyeti 1,18 < 1,2",)


@pytest.mark.parametrize("fit, reasons, hot", [
    ("H7/s6", ["kaymaya karşı emniyet 0,77 < 2"], "NOT"), ("H7/t6", [], "NOT"),
    ("H7/u6", ["göbek akma emniyeti 1,05 < 1,2"], "NOT"),
    ("H7/z6", ["göbek akma emniyeti 0,55 < 1,2", "mil akma emniyeti 1,07 < 1,2"], "UYARI"),
])
def test_given_fit(fit, reasons, hot):
    a = analyze(with_press(fit=fit))
    p = press(a)
    assert p.fit == fit and list(p.reasons) == reasons
    assert p.status == a.overall == ("YETERSİZ" if reasons else "UYGUN")
    assert failure_reasons(a.fres, a.sres, a.stiff) == ([f"Dişli sıkı geçmesi: {'; '.join(reasons)}"] if reasons else [])
    kind, = (n.kind for n in a.notices() if "DIN 7190" in n.text)
    assert kind == hot


# ------------------------------------------------------------------ öbür sonuçlar

@pytest.mark.parametrize("ratio, d_min, life_b, s0_b, deflection, slope", [
    (1, 24.8653, 53180, 8.230, 33.465, 3.1871), (0, 24.8653, 53180, 8.230, 33.465, 3.1871),
    (-1, 25.3148, 37642, 7.334, 35.539, 3.3847),
])
def test_other_results(ratio, d_min, life_b, s0_b, deflection, slope):
    a = run("siki_gecme", ratio)
    assert a.res.torque == close(218.838) and a.res.cases[0].axial_reaction == close(977.29)
    assert (a.res.reaction_a.ry, a.res.reaction_a.rz) == close((1012.93, 1823.65)) or \
        tuple(map(abs, (a.res.reaction_a.ry, a.res.reaction_a.rz))) == close((1012.93, 1823.65))
    assert tuple(map(abs, (a.res.reaction_b.ry, a.res.reaction_b.rz))) == close((361.41, 1823.65))
    assert a.res.min_diameter * 1e3 == close(d_min)
    first, second = a.sres.bearings
    assert [b.selected.name for b in (first, second)] == ["6306", "6207"]
    assert (first.life_hours, first.s0, second.life_hours, second.s0) == close((20874, 7.670, life_b, s0_b))
    key, = a.sres.keys
    assert (key.size.b * 1e3, key.size.h * 1e3, key.length * 1e3) == close((8, 7, 70))
    r = a.stiff
    assert abs(r.y_max.value) / UM == close(deflection) and r.y_max.x == close(0.285)
    assert abs(r.slope_max.value) * 1e4 == close(slope) and r.critical[0].speed == close(33010)
    assert a.overall == "UYGUN"


@pytest.mark.parametrize("ratio, notes", [
    (1, ["ısıtılır"]), (0, ["Burulma değişken", "ısıtılır"]),
    (-1, ["Burulma değişken", "Eksenel kuvvet için omuz yok: A yatağının solunda.", "ısıtılır"]),
])
def test_notices(ratio, notes):
    found = run("siki_gecme", ratio).notices()
    warning, = (n.text for n in found if n.kind == "UYARI")
    assert warning.startswith("Burulma:")
    texts = [n.text for n in found if n.kind == "NOT"]
    assert len(texts) == len(notes) and all(part in text for part, text in zip(notes, texts))


@pytest.mark.parametrize("ratio, carried, supports", [
    (0, ["Dişli: 977,29 N sola → sıkı geçme taşır, kayma hesabına katıldı."],
     ["A yatağı, Ø30: 977,29 N sola → sağ yüz, omuz x = 15 mm, Ø50, boşluk 5,5 mm"]),
    (-1, ["Dişli: 977,29 N sola → sıkı geçme taşır, kayma hesabına katıldı.",
          "Dişli: 977,29 N sağa (r = −1) → sıkı geçme taşır, kayma hesabına katıldı."],
     ["A yatağı, Ø30: 977,29 N sola → sağ yüz, omuz x = 15 mm, Ø50, boşluk 5,5 mm",
      "A yatağı, Ø30: 977,29 N sağa (r = −1) → sol yüz, omuz yok (mil ucu)"]),
])
def test_axial_force_is_carried_by_the_fit(ratio, carried, supports):
    a = run("siki_gecme", ratio)
    lines = [line.strip() for line in lines_of(print_selection_report, a.inp, a.sres)]
    start = lines.index("5. Eksenel kuvvetin dayandığı yüzeyler")
    assert lines[start + 3:start + 3 + len(carried + supports)] == carried + supports
    assert {s.label for s in a.sres.supports} == {"A yatağı"}


@pytest.mark.parametrize("ratio, overall, failed", [(1, "UYGUN", []), (0, "UYGUN", []),
                                                    (-1, "YETERSİZ", ["2. dişli feder yuvası"])])
def test_intermediate_shaft(ratio, overall, failed):
    a = run("ara_mil-sıkı", ratio)
    assert a.overall == overall and [s.section.name for s in a.fres.sections if s.status != "UYGUN"] == failed
    assert not any("listesinde yok" in n.text for n in a.notices())
    assert {s.label for s in a.sres.supports} == {"2. dişli", "A yatağı"}
    assert "1. dişlinin" not in (a.sres.shoulder_note or "")


def test_carried_force_is_reported_without_a_bearing_reaction():
    """Ek kuvvet dişlinin eksenel kuvvetini dengeliyorsa da sıkı geçme satırı yazılır."""
    data = with_press(ratio=1)
    fa = run("siki_gecme").res.forces[0].fx
    data["extra_loads"] = [{"name": "Denge", "x_mm": 150, "fa_n": -fa}]
    a = analyze(data)
    assert a.sres.supports == () and len(a.sres.carried) == 1
    lines = lines_of(print_selection_report, a.inp, a.sres)
    assert "5. Eksenel kuvvetin dayandığı yüzeyler" in lines and "6. Parça listesi" in lines


# ------------------------------------------------------------------ seçim fonksiyonu tek başına

def select(d, b, outer, torque, friction, k, hub_yield, axial=0, speed=0, rz=(6.3, 10), fit=None, e=210, nu=0.3,
           density=7850, expansion=12, shaft=None, **kwargs):
    spec = PressFitInput("Geçme", 1, b / 1e3, outer / 1e3, friction, k, hub_yield * MPA, fit, 1.2, rz[0] * UM, rz[1] * UM,
                         e * 1e9, nu, density, expansion * UM)
    return select_press_fit(spec, 0.2, torque, axial, (ShaftStep(0.0, 0.4, d / 1e3),),
                            shaft or ShaftMaterial(335 * MPA), speed * math.pi / 30, **kwargs)


@pytest.mark.parametrize("args, options, fit, values, temperature", [
    ((110, 110, 180, 500, 0.12, 1.5, 335), {"rz": (4, 6.3)}, "H7/r6", (3.2290, 2.9231, 8.2665), 160.9),
    ((75, 60, 125, 119.366, 0.13, 2, 335), {}, "H7/s6", (8.2565, 2.0822, 5.7556), 190),
    ((42, 50, 120, 218.838, 0.12, 3, 500), {"axial": 977.29}, "H7/u6", (5.3032, 1.5787, 2.0930), None),
    ((40, 40, 90, 300, 0.12, 2.5, 700), {}, "H7/x6", (3.5543, 1.8439, 1.9170), None),
    ((22, 30, 45, 30, 0.12, 2, 450), {}, "H7/u6", (2.3062, 1.3165, 2.2519), None),
    ((50, 75, 110, 500, 0.1, 1.5, 220), {"e": 110, "nu": 0.26, "density": 7200, "expansion": 10}, "H7/u6",
     (1.9286, 1.3388, 4.4820), 292),
    ((40, 40, 200, 60, 0.12, 2, 600), {}, "H7/s6", (2.5131, 2.8706, 2.8924), None),
    ((40, 40, 200, 60, 0.12, 2, 600), {"speed": 12000}, "H7/x6", (11.390, 1.5903, 1.6024), None),
])
def test_selection(args, options, fit, values, temperature):
    p = select(*args, **options)
    c = p.chosen
    assert (p.fit, p.status) == (fit, "UYGUN") and (c.slip_safety, c.hub_safety, c.shaft_safety) == close(values)
    assert temperature is None or c.temperature == close(temperature)
    if "speed" in options:
        assert p.rotation_loss / UM == close(19.480)
    assert ("H7/t6" in [c.name for c in p.candidates]) == (args[0] > 24)


def test_selection_ignores_strength():
    p = select(42, 50, 60, 218.838, 0.12, 2, 335, axial=977.29)
    assert (p.fit, p.status) == ("H7/u6", "YETERSİZ") and p.chosen.hub_safety == close(1.0203)
    assert p.reasons == ("göbek akma emniyeti 1,02 < 1,2",)


def test_no_fit_is_enough():
    p = select(30, 20, 60, 400, 0.1, 2, 900)
    assert p.fit is None and p.chosen is None and p.status == "YETERSİZ"
    assert p.candidates[-1].slip_safety == close(1.0012)
    assert p.reasons == ("hiçbir geçme kaymaya yetmiyor (en sıkısı H7/z6: S = 1,00 < 2)",)
    assert p.heat_note is None and p.heat_warning is None


@pytest.mark.parametrize("d, it7, it6, lower", [
    (14, 18, 11, (23, 28, None, 33, 40, 50)), (18, 18, 11, (23, 28, None, 33, 45, 60)),
    (24, 21, 13, (28, 35, None, 41, 54, 73)), (30, 21, 13, (28, 35, 41, 48, 64, 88)),
    (30.5, 25, 16, (34, 43, 48, 60, 80, 112)), (40, 25, 16, (34, 43, 48, 60, 80, 112)),
    (50, 25, 16, (34, 43, 54, 70, 97, 136)), (65, 30, 19, (41, 53, 66, 87, 122, 172)),
    (80, 30, 19, (43, 59, 75, 102, 146, 210)), (100, 35, 22, (51, 71, 91, 124, 178, 258)),
    (120, 35, 22, (54, 79, 104, 144, 210, 310)),
])
def test_iso_286_limits(d, it7, it6, lower):
    """Aralığın üst sınırı aralığa girer; U_min = ei − IT7, U_maks = ei + IT6."""
    p = select(d, 20, 180, 10, 0.12, 2, 335)
    expected = [(name, ei - it7, ei + it6) for name, ei in zip(FITS, lower) if ei is not None]
    assert [(c.name, round(c.u_min / UM, 6), round(c.u_max / UM, 6)) for c in p.candidates] == expected


def test_limits_change_right_above_the_boundary():
    for d, limits in ((30, (20, 54)), (30.5, (23, 64))):
        fit = next(c for c in select(d, 20, 60, 10, 0.12, 2, 335).candidates if c.name == "H7/t6")
        assert (fit.u_min / UM, fit.u_max / UM) == close(limits)


@pytest.mark.parametrize("make, message", [
    (lambda: select(10, 10, 60, 5, 0.12, 2, 335), "Ø10 mm geçme tablosunun dışında .10 < d ≤ 120 mm"),
    (lambda: select(120.5, 100, 200, 5, 0.12, 2, 335), "Ø120,5 mm geçme tablosunun dışında"),
    (lambda: select(40, 40, 40, 5, 0.12, 2, 335), "göbek dış çapı .40 mm. .* büyük olmalı"),
    (lambda: select(24, 30, 60, 5, 0.12, 2, 335, fit="H7/t6"), "H7/t6 geçmesi Ø24 mm'de yok"),
])
def test_design_errors(make, message):
    with pytest.raises(DesignError, match=message):
        make()


def test_hub_must_fit_in_its_step():
    with pytest.raises(DesignError, match=r"göbek \(60,0–120,0 mm\) oturduğu kademeye \(62,0–118,0 mm, Ø42\) sığmıyor"):
        analyze(with_press(hub_width_mm=60))
    analyze(with_press(hub_width_mm=56))            # tam sığar


# ------------------------------------------------------------------ formüllerin denetimi

def radial_displacement(inner, outer, e, nu, density, omega, pressure):
    """Düzlem gerilmeli dönen diskin genel çözümü: u = A·r + B/r − (1 − ν²)·ρ·ω²·r³/(8E).

    pressure, temas yüzünde (dolu milde dış, halkada iç yüz). Temas yüzündeki u döner.
    """
    c = e / (1 - nu**2)

    def particular(r):
        return -(1 - nu**2) * density * omega**2 * r**3 / (8 * e)

    def stress_row(r):       # σ_r = c·(u' + ν·u/r)
        load = c * (3 + nu) * particular(r) / r
        return [c * (1 + nu), -c * (1 - nu) / r**2], load
    if inner == 0:           # B = 0; dış yüzde σ_r = −p
        (a_factor, _), load = stress_row(outer)
        return (-pressure - load) / a_factor * outer + particular(outer)
    rows = [stress_row(inner), stress_row(outer)]
    a, b = np.linalg.solve([row for row, _ in rows], [-pressure - rows[0][1], -rows[1][1]])
    return a * inner + b / inner + particular(inner)


@pytest.mark.parametrize("d, outer, hub, shaft", [
    (42, 100, (210e9, 0.3, 7850), (210e9, 7850)), (50, 110, (110e9, 0.26, 7200), (210e9, 7850)),
    (60, 75, (70e9, 0.33, 2700), (190e9, 7700)),
])
@pytest.mark.parametrize("pressure, speed", [(100e6, 0), (0, 3000), (80e6, 12000)])
def test_pressure_from_elasticity(d, outer, hub, shaft, pressure, speed):
    """Göbeğin iç yüzü ile milin yüzeyi arasındaki fark çapta p·d·K + ΔU_ω kadardır."""
    omega, a, c = speed * math.pi / 30, d / 2e3, outer / 2e3
    e, nu, density = hub
    gap = 2 * (radial_displacement(a, c, e, nu, density, omega, pressure)
               - radial_displacement(0, a, shaft[0], 0.3, shaft[1], omega, pressure))
    spin = 2 * (hub_growth(density, omega, a, c, e, nu) - shaft_growth(shaft[1], omega, a, shaft[0]))
    assert pressure * d / 1e3 * compliance(d / outer, e, nu, shaft[0]) + spin == pytest.approx(gap, rel=1e-9)
    p = select(d, 40, outer, 100, 0.12, 2, 335, e=e / 1e9, nu=nu, density=density, speed=speed,
               shaft=ShaftMaterial(335 * MPA, *shaft))
    assert p.rotation_loss == pytest.approx(spin, rel=1e-9) and p.compliance == \
        pytest.approx(compliance(d / outer, e, nu, shaft[0]), rel=1e-12)


def test_hub_stress_from_the_lame_solution():
    """Göbeğin iç yüzünde σ_r = −p, σ_t = p·(1 + Q²)/(1 − Q²); von Mises gerilmesi."""
    for c in press(run("siki_gecme")).candidates:
        radial, hoop = -c.p_max, c.p_max * (1 + 0.42**2) / (1 - 0.42**2)
        mises = math.sqrt(radial**2 - radial * hoop + hoop**2)
        assert c.hub_stress == pytest.approx(mises, rel=1e-12)


@pytest.mark.parametrize("name, ratio", [("siki_gecme", 0), ("siki_gecme", -1), ("ara_mil-sıkı", 1), ("ara_mil-sıkı", -1),
                                         ("rijitlik-sıkı", 0)])
def test_shaft_stress_is_the_worst_under_the_hub(name, ratio):
    """S_mil, göbeğin kenarları ve ortasındaki (x⁻, x⁺) bütün yük durumlarının en elverişsizi; ayrı hesapla."""
    from tests.test_yukler import inner
    a = run(name, ratio)
    p = press(a)
    d, b, x = p.diameter, p.spec.hub_width * 1e3, p.x * 1e3
    for c in p.candidates:
        stresses = []
        for case in range(len(a.res.cases)):
            for at in (x - b / 2, x, x + b / 2):
                for side in (-1, 1):
                    my, mz, n, t = inner(a, at, side, case)
                    bending = 32 * math.hypot(my, mz) / (math.pi * d**3) + 4 * abs(n) / (math.pi * d**2)
                    stresses.append(math.sqrt((bending + c.p_max)**2 + 3 * (16 * t / (math.pi * d**3))**2))
        assert c.shaft_stress == pytest.approx(max(stresses), rel=1e-9)
    if name == "ara_mil-sıkı":
        assert p.chosen.shaft_load.place == "göbeğin sağ kenarı"


def test_shaft_material_comes_from_the_stiffness_block():
    data = with_press(ratio=1)
    data["stiffness"] |= {"e_gpa": 200, "g_gpa": 77}
    data["cad"]["density_kg_m3"] = 7700
    p = press(analyze(data))
    assert (p.shaft.e_modulus, p.shaft.density) == close((200e9, 7700))
    assert p.compliance == close(compliance(0.42, 210e9, 0.3, 200e9), 1e-12)
    data = with_press(ratio=1)
    del data["stiffness"]
    data["cad"]["density_kg_m3"] = 7700
    p = press(analyze(data))
    assert (p.shaft.e_modulus, p.shaft.density) == (210e9, 7850)


def test_interference_lost_completely():
    """Pürüz kaybı U_maks'tan büyükse basınç 0, emniyetler sonsuzdur; rapor da yazılır."""
    data = with_press(rz_shaft_um=40, rz_hub_um=40, fit="H7/r6")
    a = analyze(data)
    c = press(a).chosen
    assert (c.z_max, c.p_max, c.p_min, c.slip_safety, c.press_force) == (0, 0, 0, 0, 0) and c.hub_safety == INF
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert "p_maks = 0 → göbekte ve milde geçmeden gelen gerilme yok." in text and "max(0; 50 − 64,00)" in text


# ------------------------------------------------------------------ sıcaklık

@pytest.mark.parametrize("expansion, kind", [(15, None), (12, "NOT"), (8.1, "NOT"), (8.0, "UYARI")])
def test_temperature_limits(expansion, kind):
    """200 °C'ye kadar not yok; 350 °C'ye kadar not, üstünde onun yerine uyarı."""
    a = analyze(with_press(hub_expansion_um_m_k=expansion))
    t = press(a).chosen.temperature
    assert (t > 350, t > 200) == {None: (False, False), "NOT": (False, True), "UYARI": (True, True)}[kind]
    found = [n for n in a.notices() if "DIN 7190" in n.text]
    assert [n.kind for n in found] == ([kind] if kind else [])
    if kind == "NOT":
        assert f"{t:.0f} °C'ye" in found[0].text and "350, ıslah çeliği 300" in found[0].text
    if kind == "UYARI":
        assert "Presle takın, mili de soğutun ya da daha gevşek geçme seçin." in found[0].text
    shown = [line.strip() for line in lines_of(print_selection_report, a.inp, a.sres) if "DIN 7190" in line]
    assert shown == [f"{'Not' if n.kind == 'NOT' else n.kind}: {n.text}" for n in found]      # terminalde de yazılır


# ------------------------------------------------------------------ kapsam ve uyuşmazlık uyarıları

def without_section(data, x):
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["x_mm"] != x]
    return data


def missing(a):
    return [w for w in a.sres.coverage_warnings if "kritik kesitler listesinde yok" in w]


@pytest.mark.parametrize("name, ratio, x, start", [
    ("ara_mil-sıkı", 1, 82.5, "1. dişli sıkı geçmesi, göbeğin sağ kenarı (x = 82,5 mm)"),
    ("ara_mil-sıkı", -1, 82.5, "1. dişli sıkı geçmesi, göbeğin sağ kenarı (x = 82,5 mm)"),
    ("ara_mil-sıkı", 1, 60, "1. dişli sıkı geçmesi yeri (x = 60,0 mm)"),
])
def test_coverage(name, ratio, x, start):
    a = analyze(without_section(with_press(name, ratio), x))
    warning, = missing(a)
    assert warning.startswith(start) and a.overall.endswith("(eksik kesit var)")
    assert [n.text for n in a.notices() if n.kind == "UYARI" and "listesinde yok" in n.text] == [warning]


@pytest.mark.parametrize("ratio", [1, -1])
def test_one_coverage_warning_per_position(ratio):
    """2. aşamanın istediği yer (M_max, değişken burulmada eleman) ikinci kez yazılmaz."""
    a = analyze(without_section(with_press("siki_gecme", ratio), 90))
    warning, = missing(a)
    assert "x = 90,0" in warning and "sıkı geçmesi" not in warning
    assert missing(run("siki_gecme", ratio)) == []


def test_edge_needs_the_largest_moment_of_all_cases():
    """Kenardaki ve ortadaki moment, yük durumlarının en büyüğüyle karşılaştırılır."""
    p = press(run("ara_mil-sıkı"))
    edge, = p.edges_above_middle
    assert edge.x == close(0.0825) and edge.place == "göbeğin sağ kenarı"
    assert press(run("siki_gecme", -1)).edges_above_middle == ()


@pytest.mark.parametrize("ratio, places", [(0, [0.065]), (1, []), (-1, [])])
def test_edge_moment_from_the_unloaded_case(ratio, places):
    """Ek kuvvet sol kenardaki momenti yalnız torksuz durumda ortadakinin üstüne çıkarır; tam torka bakmak yetmez."""
    data = with_press(ratio=ratio)
    data["extra_loads"] = [{"name": "Ek kuvvet", "x_mm": 40, "fz_n": 5500}]
    a = analyze(data)
    p = press(a)
    assert [edge.x for edge in p.edges_above_middle] == close(places)
    wanted = [w for w in a.sres.coverage_warnings if "göbeğin" in w]
    assert wanted == ["Dişli sıkı geçmesi, göbeğin sol kenarı (x = 65,0 mm) kritik kesitler listesinde yok; eğilme momenti "
                      "orada göbeğin ortasındakinden büyük."] * len(places)
    if places:
        def largest(x):
            return max((case.moment, -case.ratio) for _, cases in section_cases(a.inp, a.res, x) for case in cases)
        assert largest(0.065) == close((140.56, 0)) and largest(0.09) == close((110.00, 0))


@pytest.mark.parametrize("name, index, notch, beta, text", [
    ("siki_gecme", 2, "feder yuvası", "auto", "Dişli sıkı geçmesi: çentik türü feder yuvası, ama dişli mile sıkı geçmeyle"),
    ("siki_gecme", 2, "Feder Yuvası", 1.6, "Dişli sıkı geçmesi: çentik türü feder yuvası, ama dişli mile sıkı geçmeyle"),
    ("siki_gecme", 2, "sıkı geçme", 1.6, None), ("siki_gecme", 2, "özel", 1.6, None),
    ("siki_gecme", 5, "sıkı geçme", "auto", "Kaplin feder yuvası: çentik türü sıkı geçme, ama kaplin mile federle"),
    ("siki_gecme", 5, "sıkı geçme", 1.6, None),          # federli elemanda serbest metne bakılmaz
])
def test_notch_and_connection_mismatch(name, index, notch, beta, text):
    data = with_press(name)
    data["fatigue"]["sections"][index] |= {"notch": notch, "beta_k": beta}
    found = [n for n in analyze(data).notices() if "bağlanıyor" in n.text]
    assert [(n.kind, n.text.startswith(text)) for n in found] == ([("UYARI", True)] if text else [])


# ------------------------------------------------------------------ montaj ve çakışma

def test_hub_width_enters_the_collision_check():
    data = with_press(ratio=1)
    data["bearings"]["b_mm"] = 130                       # göbek 65–115 mm; rulman 6207 121,5'te başlar
    assert analyze(data).sres.collisions == ()
    data["fatigue"]["steps"][2:4] = [{"start_mm": 62, "end_mm": 198, "diameter_mm": 42}]
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["name"] != "Kademe 3"]
    data["cad"]["fillets"] = [f for f in data["cad"]["fillets"] if f["x_mm"] != 118]
    data["bearings"]["b_mm"] = 120
    data["bearings_design"] = {"life_hours": 1}
    data["fatigue"]["steps"][2]["diameter_mm"] = 40
    a = analyze(data)
    pair, = a.sres.collisions
    assert "Dişli göbeği" in {s.label for s in pair} and a.overall.startswith("YETERSİZ")
    assert next(s for s in a.sres.spans if s.label == "Dişli göbeği").start == close(0.065)


def test_hub_that_cannot_be_mounted():
    data = with_press(ratio=1)
    data["fatigue"]["steps"][3]["diameter_mm"] = 45      # sağdaki kademe de göbekten kalın
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["name"] not in ("Kademe 3", "Kademe 4")]
    data["cad"]["fillets"] = []
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if not s["name"].startswith("Kademe")]
    del data["bearings_design"]
    a = analyze(data)
    p = press(a)
    assert p.status == "UYGUN" and a.sres.part_status(p) == "YETERSİZ" and a.overall.startswith("YETERSİZ")
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    assert "Takılacağı uç: monte edilemez" in text and "Seçim sonucu: UYGUN; montaj: YETERSİZ" in text


# ------------------------------------------------------------------ girdi

def errors(name="siki_gecme", *extra, **fields):
    data = with_press(name, 0, **fields)
    for change in extra:
        change(data)
    return data


def second_fit(data):
    data["press_fits"].append(copy.deepcopy(data["press_fits"][0]))


def both(data):
    data["keys"][0]["location"] = 1


@pytest.mark.parametrize("make, message", [
    (lambda: errors("siki_gecme", second_fit), r"Aynı yere \(1\) birden fazla sıkı geçme"),
    (lambda: errors("siki_gecme", both), r"Dişli için hem feder \('keys'\) hem sıkı geçme \('press_fits'\)"),
    (lambda: errors(hub_outer_mm=120), r"Göbek dış çapı \('press_fits\[1\].hub_outer_mm', 120 mm\) dişlinin taksimat çapından"),
    (lambda: errors(friction=0), "Sürtünme katsayısı μ .* 0 ile 1 arasında"),
    (lambda: errors(friction=1), "0 ile 1 arasında"), (lambda: errors(friction=-0.1), "0 ile 1 arasında"),
    (lambda: errors(slip_safety=0.9), "Kaymaya karşı emniyet k .* en az 1"),
    (lambda: errors(yield_safety=0.99), "Akma emniyeti .* en az 1"),
    (lambda: errors(hub_poisson=0.51), "0 ile 0,5 arasında"), (lambda: errors(hub_poisson=-0.1), "0 ile 0,5 arasında"),
    (lambda: errors(rz_shaft_um=-1), "Milin pürüzlülüğü Rz .* negatif olamaz"),
    (lambda: errors(rz_hub_um=-1), "Göbeğin pürüzlülüğü Rz .* negatif olamaz"),
    (lambda: errors(fit="H7/p6"), r"Bilinmeyen geçme \('press_fits\[1\].fit'\): 'H7/p6'.*auto, H7/r6"),
    (lambda: errors(fit=6), "Bilinmeyen geçme"), (lambda: errors(fit=["H7/r6"]), "Bilinmeyen geçme"),
    (lambda: errors(hub_width_mm=0), "Göbek genişliği .* sıfırdan büyük"),
    (lambda: errors(hub_yield_mpa=0), "Göbek akma sınırı .* sıfırdan büyük"),
    (lambda: errors(hub_e_gpa=0), "sıfırdan büyük"), (lambda: errors(hub_density_kg_m3=-1), "sıfırdan büyük"),
    (lambda: errors(hub_expansion_um_m_k=0), "sıfırdan büyük"),
    (lambda: errors(friction="az"), r"press_fits\[1\].friction' bir sayı olmalı"),
    (lambda: errors(location="gear"), "'Dişli sıkı geçmesi' sıkı geçmesinin yeri .* 1 ya da 2"),
    (lambda: errors("rijitlik-sıkı", location=1), "sıkı geçmesinin yeri 'gear' .dişli. ya da 'coupling'"),
    (lambda: errors("rijitlik-sıkı", hub_outer_mm=100), "dişlinin taksimat çapından"),
    (lambda: errors("siki_gecme", lambda d: d["press_fits"][0].pop("friction")), r"Zorunlu alan eksik: 'press_fits\[1\].friction'"),
    (lambda: errors(d_mm=40), "Bilinmeyen alan"),
    (lambda: errors("siki_gecme", lambda d: d.update(press_fits=[])), "en az bir sıkı geçme"),
    (lambda: errors("siki_gecme", lambda d: d.pop("fatigue"), lambda d: d.pop("keys"), lambda d: d.pop("bearings_design"),
                    lambda d: d.pop("cad"), lambda d: d.pop("stiffness")), r"Sıkı geçme \('press_fits'\) için 'fatigue.steps'"),
])
def test_input_errors(make, message):
    with pytest.raises(InputError, match=message):
        parse_input(make())


def test_pulley_diameter_limits_the_hub():
    data = design("kasnak_disli")
    data["keys"] = [k for k in data["keys"] if k["location"] != 1]
    data["press_fits"] = [{"name": "Kasnak", "location": 1, "hub_width_mm": 30, "hub_outer_mm": 160, "friction": 0.12,
                           "slip_safety": 1.5, "hub_yield_mpa": 335}]
    with pytest.raises(InputError, match=r"kasnağın çapından \(160 mm\) küçük"):
        parse_input(data)
    data["press_fits"][0]["hub_outer_mm"] = 159.9
    assert parse_input(data).press_fits[0].hub_outer == close(0.1599)


def test_coupling_can_be_pressed():
    """Kaplinde çap sınırı ve eksenel kuvvet yoktur: F = 2T/d."""
    data = with_press(ratio=1)
    data["keys"], fit = [], data["press_fits"][0]
    del data["keys"]
    data["press_fits"].append(fit | {"name": "Kaplin sıkı geçmesi", "location": 2, "hub_width_mm": 75, "hub_outer_mm": 500})
    a = analyze(data)
    gear, coupling = a.sres.press_fits
    assert coupling.axial == 0 and coupling.force == close(2 * 218.838 / 0.030)
    assert gear.axial == close(977.29) and [c.label for c in a.sres.carried] == ["Dişli"]


def test_defaults():
    spec = parse_input(design("siki_gecme")).press_fits[0]
    assert (spec.fit, spec.yield_safety, spec.rz_shaft, spec.rz_hub, spec.hub_e, spec.hub_poisson, spec.hub_density,
            spec.hub_expansion) == (None, 1.2, 6.3e-6, 10e-6, 210e9, 0.3, 7850, 12e-6)
    assert parse_input(errors(fit="Auto")).press_fits[0].fit is None


# ------------------------------------------------------------------ rapor, tablolar, grafik, PDF

PRESS_CASES = [*(("siki_gecme", r) for r in (1, 0, -1)), *(("ara_mil-sıkı", r) for r in (1, 0, -1)), ("rijitlik-sıkı", 0)]


@pytest.mark.parametrize("name, ratio", PRESS_CASES)
def test_report_arithmetic(name, ratio):
    count, wrong = check_lines([with_powers(line) for line in report_lines(run(name, ratio))])
    assert wrong == [] and count >= 130, count


@pytest.mark.parametrize("options", [{"fit": "H7/r6"}, {"fit": "H7/z6"}, {"hub_e_gpa": 110, "hub_poisson": 0.26,
                                     "hub_density_kg_m3": 7200, "hub_expansion_um_m_k": 10, "hub_yield_mpa": 220,
                                     "rz_shaft_um": 4, "rz_hub_um": 6.3, "yield_safety": 1.5, "slip_safety": 1.25}])
def test_report_arithmetic_with_other_values(options):
    a = analyze(with_press(ratio=-1, **options))
    count, wrong = check_lines([with_powers(line) for line in report_lines(a)])
    assert wrong == [] and count >= 130


def test_report_text():
    a = run("siki_gecme", 0)
    lines = lines_of(print_selection_report, a.inp, a.sres)
    text = "\n".join(lines)
    assert "3. AŞAMA – RULMAN VE MİL-GÖBEK BAĞLANTISI SEÇİMİ" in lines
    for title in ("1. Rulmanlar", "2. Mil-göbek bağlantıları", "3. Montaj kontrolü", "4. Çakışma kontrolü",
                  "5. Eksenel kuvvetin dayandığı yüzeyler", "6. Parça listesi"):
        assert any(line.startswith(title) for line in lines), title
    assert text.index("■ Kaplin federi") < text.index("■ Dişli sıkı geçmesi")
    for part in ("√((2·218,838/0,0420)² + 977,29²) = 10466,59 N", "1,1564·10⁻⁵ 1/MPa", "= 13,04 µm", "= 0,0327 µm",
                 "= 26,441 MPa", "= 25,915 µm", "Seçilen: H7/t6 (S_kayma ≥ k olan en gevşek geçme)",
                 "U_min = ei − IT7 = 54 − 25 = 29 µm, U_maks = ei + IT6 = 54 + 16 = 70 µm", "= 242,2 °C", "= 92,85 kN",
                 "göbeğin ortası, x = 90,0 mm, tam torkta", "Takılacağı uç: sağ"):
        assert part in text, part
    table = [line.split() for line in lines if line.startswith("    H7/")]
    assert [row[0] for row in table] == list(FITS)
    assert table[3] == ["H7/u6", "45…86", "65,74", "4,972", "150,22", "1,055", "1,895", "274", "118,93", "göbek"]
    assert [" ".join(row[9:]) for row in table] == ["kayma", "kayma", "–", "göbek", "göbek", "göbek, mil"]
    keyed = "\n".join(lines_of(print_selection_report, *(lambda b: (b.inp, b.sres))(run("ara_mil"))))
    assert "RULMAN VE FEDER SEÇİMİ" in keyed and "2. Federler" in keyed


def test_no_fit_in_the_report_and_parts():
    a = analyze(with_press(ratio=1, slip_safety=50))
    text = "\n".join(lines_of(print_selection_report, a.inp, a.sres))
    reason = "hiçbir geçme kaymaya yetmiyor (en sıkısı H7/z6: S = 15,25 < 50)"
    assert f"Seçim yok → YETERSİZ: {reason}" in text
    assert part_rows(a.sres)[-1] == ["Dişli", "Sıkı geçme", "–", reason, "sağ", "YETERSİZ"]
    assert failure_reasons(a.fres, a.sres, a.stiff) == [f"Dişli sıkı geçmesi: {reason}"]
    _, ax = build_profile_figure(a.inp, a.fres, a.sres, a.overall)
    assert "Dişli Ø120\ngöbek 50" in [t.get_text() for t in ax.texts]


def test_parts_list():
    a = run("siki_gecme", 0)
    assert part_rows(a.sres) == [
        ["Yatak A", "6306", "30×72×19", "C = 29,60 kN, Lh = 20.874 saat, s0 = 7,67", "sol", "UYGUN"],
        ["Yatak B", "6207", "35×72×17", "C = 27,00 kN, Lh = 53.180 saat, s0 = 8,23", "sağ", "UYGUN"],
        ["Kaplin", "Feder A", "8×7×70", "p_mil = 58,8, p_göbek = 71,3, τ = 29,4 MPa", "sağ", "UYGUN"],
        ["Dişli", "Sıkı geçme", "H7/t6", "S_kayma = 2,48, S_göbek = 1,35, S_mil = 2,33", "sağ", "UYGUN"]]
    header, *rows = lines_of(print_parts_list, a.sres)
    assert "S_kayma=2,48, S_göbek=1,35, S_mil=2,33" in rows[-1]
    assert {row.index("UYGUN") for row in rows} == {header.index("Durum")}


def test_profile():
    a = run("siki_gecme", 0)
    _, ax = build_profile_figure(a.inp, a.fres, a.sres, a.overall)
    labels = [t.get_text() for t in ax.texts]
    assert "Dişli Ø120\ngöbek 50, H7/t6" in labels and "Kaplin\ngöbek 75, feder 8×7×70" in labels
    assert ax.get_title(loc="left").startswith("Kademeli mil profili, rulmanlar ve mil-göbek bağlantıları")
    hubs = [(p.get_x(), p.get_width()) for p in ax.patches if p.get_height() == close(120)]
    assert hubs == [close((65, 50))]
    assert "rulmanlar ve federler" in build_profile_figure(*(lambda b: (b.inp, b.fres, b.sres))(run("ara_mil")))[1] \
        .get_title(loc="left")


@pytest.mark.parametrize("name", ["siki_gecme", "ara_mil-sıkı"])
def test_pdf_tables_and_texts(name, tmp_path):
    """Girdi ve sonuç tablolarının hücreleri aynı satırda; varsayımlar ve kaynaklar."""
    fitz = pytest.importorskip("pymupdf")
    a = run(name, 0) if name == "siki_gecme" else run(name)
    with fitz.open(write_pdf(a, [], tmp_path / "rapor.pdf")) as doc:
        rows = set()
        for page in doc:
            lines = {}
            for x, _, _, bottom, word, *_ in page.get_text("words"):
                lines.setdefault(round(bottom), []).append((x, word))
            rows |= {" ".join(word for _, word in sorted(line)) for line in lines.values()}
        text = " ".join(" ".join(page.get_text() for page in doc).split())
    spec = a.inp.press_fits[0]
    for row in (f"Büyüklük {spec.name}", f"Göbek genişliği b {spec.hub_width * 1e3:g} mm", "Sürtünme katsayısı μ 0,12",
                "Göbek akma sınırı 335 MPa", "Geçme otomatik", "İstenen akma emniyeti 1,2", "Rz mil / göbek 6,3 / 10 µm",
                "Göbek E / ν 210 GPa / 0,3", "Göbek yoğunluğu 7850 kg/m³", "Göbek ısıl genleşmesi 12 µm/(m·K)",
                " ".join(part_rows(a.sres)[-1])):
        assert row in rows, row
    assumptions, sources = text[text.index("F. Varsayımlar"):].split("G. Kaynaklar")
    for part in ("mil dolu, göbek verilen dış çapta (D_G) düz halkadır; gerilmeler elastiktir",
                 "devrilme momentinin sıkı geçmedeki yüzey basıncına etkisi hesaba katılmaz", "aynı sıcaklıktadır",
                 "sıkı geçme dışındaki geçme toleransları incelenmez", "Feder tam torku iletir"):
        assert part in assumptions, part
    assert "b0, b1, feder ve rulman tabloları kullanıcı tarafından sağlandı." in sources       # βk'ler otomatik
    assert "V. Temiz, Mil-Göbek Bağlantıları" in sources and "ISO 286" in sources and "DIN 743-2" in sources


def test_method_document_has_the_same_table():
    """docs/yontem.md'deki ISO 286 tablosu programdakiyle aynı olmalı."""
    text = (Path(__file__).resolve().parent.parent / "docs" / "yontem.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+)–(\d+) \|((?: (?:\d+|–) \|){8})$", text, re.M)
    shown = [(int(low), int(high), *(None if c.strip() == "–" else int(c) for c in cells.strip("|").split("|")))
             for low, high, cells in rows]
    mm, um = (lambda v: round(v * 1e3)), (lambda v: None if v is None else round(v * 1e6))
    assert shown == [(mm(z.d_low), mm(z.d_high), um(z.it7), um(z.it6), *map(um, z.lower)) for z in FIT_TABLE]


# ------------------------------------------------------------------ form

OPTIONS = {"fit": "H7/u6", "yield_safety": 1.3, "rz_shaft_um": 4, "rz_hub_um": 6.3, "hub_e_gpa": 110,
           "hub_poisson": 0.26, "hub_density_kg_m3": 7200, "hub_expansion_um_m_k": 10.5}


@pytest.mark.parametrize("name", ["siki_gecme", "ara_mil-sıkı", "rijitlik-sıkı"])
@pytest.mark.parametrize("options", [{}, OPTIONS], ids=["varsayılan", "hepsi değişik"])
def test_form_round_trip(name, options):
    data = design(name)
    data["press_fits"][0].update(options)
    if name == "ara_mil-sıkı":
        data["cad"] |= {"chamfer_mm": 1, "density_kg_m3": 7850}
    form = assert_round_trip(data)
    assert (form["gear_joint"], form["coupling_joint"]) == ("Sıkı geçme", "Feder")
    assert parse_input(form_to_data(form)) == parse_input(data)


def test_default_options_are_not_written():
    data = design("siki_gecme")
    data["press_fits"][0] |= {"fit": "auto", "yield_safety": 1.2, "rz_shaft_um": 6.3, "rz_hub_um": 10, "hub_e_gpa": 210,
                              "hub_poisson": 0.3, "hub_density_kg_m3": 7850, "hub_expansion_um_m_k": 12}
    assert form_to_data(form_from_data(data)) == design("siki_gecme")


def test_new_press_fit_from_the_form():
    """Federden sıkı geçmeye: sürtünme ve emniyetin ilk değerleri hazırdır; boş kalan zorunlu alan bildirilir."""
    form = form_from_data(design("ara_mil"))
    form["gear_joint"] = "Sıkı geçme"
    with pytest.raises(InputError, match="1. dişli sıkı geçmesi, göbek genişliği boş"):
        form_to_data(form)
    form |= {"gear_press_hub_width_mm": "45", "gear_press_hub_outer_mm": "80", "gear_press_hub_yield_mpa": "335"}
    data = form_to_data(form)
    assert data["press_fits"] == [{"name": "1. dişli sıkı geçmesi", "location": 1, "hub_width_mm": 45, "hub_outer_mm": 80,
                                   "friction": 0.12, "slip_safety": 2, "hub_yield_mpa": 335}]
    assert [k["location"] for k in data["keys"]] == [2]
    form["gear_joint"] = "Yok"
    assert "press_fits" not in form_to_data(form) and len(form_to_data(form)["keys"]) == 1


def test_names_follow_the_element_kind():
    old = form_from_data(design("siki_gecme"))
    form = old | {"element1": "Kasnak"}
    new = change_kinds(old, form)
    assert names_for_kinds(form_kinds(new))[0] == "Kasnak"
    assert (new["gear_press_name"], new["gear_key_name"]) == ("Kasnak sıkı geçmesi", "Kasnak federi")
    old["gear_press_name"] = form["gear_press_name"] = "Özel"
    assert change_kinds(old, form)["gear_press_name"] == "Özel"


@pytest.mark.parametrize("change", [
    lambda d: d["press_fits"].append(d["press_fits"][0]), lambda d: d["keys"][0].update(location=1),
    lambda d: d["press_fits"][0].update(fit="H7/k6"), lambda d: d["press_fits"][0].update(extra=1),
    lambda d: d["press_fits"][0].update(friction="az"), lambda d: d.update(press_fits={"name": "x"}),
])
def test_unusable_files_are_reported(change):
    data = design("siki_gecme")
    change(data)
    with pytest.raises(InputError):
        form_from_data(data)

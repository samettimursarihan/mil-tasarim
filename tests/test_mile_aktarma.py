"""Dişli hesabının sonucunun mil formuna yazılması: değerler, alanlar, etki-tepki."""
import copy
import random

import pytest
import yaml

from gear_sizing.transfer import DRIVES, power_slot, preview_text, shaft_values, transfer_text
from shaft_sizing import form_data as fd
from shaft_sizing.calculations import build_loads, torque_from_power
from shaft_sizing.input_loader import parse_input
from shaft_sizing.pipeline import Analysis
from tests.disli_ornekleri import EXAMPLES, case, changed, design, example
from tests.test_disli_tutarlilik import collect, random_gear

VALUES = {
    ("duz", 0): (15, 1460, 60, 20, 0, None, 0.6555), ("duz", 1): (15, 478.6885, 183, 20, 0, None, 6.169),
    ("helis", 0): (22, 960, 78.961, 20.5145, 15.051, "right", 1.781),
    ("helis", 1): (22, 314.4828, 241.039, 20.5145, 15.051, "left", 15.82),
    ("modul", 0): (15.2891, 730, 72, 20, 0, None, 2.547), ("modul", 1): (15.2891, 162.2222, 324, 20, 0, None, 48.31),
    ("delikli", 0): (11, 1440, 48.9691, 21.2188, 12.0978, "right", 0.3609),
    ("delikli", 1): (11, 350.7692, 201.0309, 21.2188, 12.0978, "left", 8.188),
    ("D4", 0): (18.8496, 1200, 63.7778, 21.839, 0, None, 1.039), ("D4", 1): (18.8496, 420, 182.2222, 21.839, 0, None, 8.025),
    ("G3", 0): (15, 1460, 60, 20, 0, None, None),
}
NAMES = ("power_kw", "speed_rpm", "pitch_diameter_mm", "pressure_angle_deg", "helix_angle_deg", "hand", "mass_kg")


def shaft_form(name="tasarim_cad"):
    return fd.form_from_data(yaml.safe_load((EXAMPLES.parent / f"{name}.yaml").read_text(encoding="utf-8")))


def values_of(name, i):
    return shaft_values(design(case(name)), i)


@pytest.mark.parametrize("name, i", VALUES)
def test_shaft_values(name, i):
    assert values_of(name, i) == dict(zip(NAMES, VALUES[name, i]))


def test_left_hand_values():
    d = design(changed(example("delikli"), pinion_hand="left"))
    assert [shaft_values(d, i) for i in (0, 1)] == [values_of("delikli", 0) | {"hand": "left"},
                                                    values_of("delikli", 1) | {"hand": "right"}]


# ------------------------------------------------------------------ mil formu

WRITTEN = [{"element1", "gear_key_name", "gear_press_name", "gear_spline_name", "pitch_diameter_mm", "pressure_angle_deg",
            "helix_angle_deg", "hand"},
           {"element2", "coupling_key_name", "coupling_press_name", "coupling_spline_name", "pitch_diameter_mm_2",
            "pressure_angle_deg_2", "helix_angle_deg_2", "hand_2"}]


@pytest.mark.parametrize("source", ["tasarim_cad", "tasarim_rijitlik", "ara_mil", "kasnak_disli", "siki_gecme", "kamali_mil"])
@pytest.mark.parametrize("slot", [0, 1])
@pytest.mark.parametrize("i", [0, 1])
def test_place_gear(source, slot, i):
    form = shaft_form(source)
    before, values = copy.deepcopy(form), values_of("delikli", i)
    new = fd.place_gear(form, slot, values, DRIVES[i])
    assert form == before
    assert new[f"element{slot + 1}"] == "Dişli" and (new["power_kw"], new["speed_rpm"]) == (11, values["speed_rpm"])
    assert [new[fd.element_field(slot, n)] for n in NAMES[2:5]] == [values[n] for n in NAMES[2:5]]
    assert new[fd.element_field(slot, "hand")] == ("Sağ", "Sol")[i] and new[fd.MASS_SLOTS[slot]] == values["mass_kg"]
    assert new["power_input"] == f"{(slot if i else 1 - slot) + 1}. eleman"          # çark verir, pinyon alır
    allowed = WRITTEN[slot] | {"power_kw", "speed_rpm", "power_input", fd.MASS_SLOTS[slot]}
    other = {f for f in WRITTEN[1 - slot] if f.endswith("_name")}            # iki dişlide adlara "1." ve "2." eklenir
    assert {f for f in new if new[f] != form[f]} <= allowed | other and set(new) == set(form)


def test_untouched_when_there_is_no_value():
    form = shaft_form() | {"hand": "Sol", "gear_mass_kg": "3,5"}
    new = fd.place_gear(form, 0, values_of("G3", 0), False)
    assert new["hand"] == "Sol" and new[fd.MASS_SLOTS[0]] == form[fd.MASS_SLOTS[0]] and new["helix_angle_deg"] == 0


def test_tables_are_copied():
    form = shaft_form()
    new = fd.place_gear(form, 1, values_of("delikli", 1), True)
    new["steps"][0]["diameter_mm"] = 99
    assert form["steps"][0]["diameter_mm"] != 99


@pytest.mark.parametrize("name", ["duz", "helis", "modul", "delikli", "D4", "D10", "D15"])
@pytest.mark.parametrize("i", [0, 1])
def test_shaft_program_finds_the_same_forces(name, i):
    d = design(case(name))
    a = Analysis(parse_input(fd.form_to_data(fd.place_gear(shaft_form(), i, shaft_values(d, i), DRIVES[i]))))
    f = a.res.element_forces[i]
    assert (f.tangential, f.radial) == pytest.approx((d.result.ft_w, d.result.fr), rel=1e-5)
    assert f.axial == pytest.approx(d.result.fa, rel=1e-5, abs=1e-6)
    if name == "delikli":
        assert (f.tangential, f.radial, f.axial) == pytest.approx((2979.27, 1182.98, 638.582), rel=1e-5)


def test_action_and_reaction():
    """Pinyon bir mile, çark başka bir mile aktarılır: millerin dönüşü ters, kavrama yerleri karşılıklıdır; iki dişliye
    gelen kuvvetler birbirini götürür. Güç girişini ve helis yönünü de sınar."""
    rng = random.Random(3)
    base = shaft_form()

    def make(rng):
        return random_gear(rng, pinion_hand=rng.choice(["right", "left"]))
    helical = 0
    for inp, r in collect(make, 30, seed=5):
        d = type("Design", (), {"inp": inp, "result": r})
        turn, angle = rng.randint(0, 1), rng.randint(0, 179)
        total, largest = [0.0] * 3, 0.0
        for i in (0, 1):
            slot = rng.randint(0, 1)
            form = fd.place_gear(base, slot, shaft_values(d, i), DRIVES[i])
            form |= {"rotation": tuple(fd.ROTATION_CHOICES)[(turn + i) % 2],
                     fd.element_field(slot, "mesh_angle_deg"): float(angle + 180 * i)}
            shaft = parse_input(fd.form_to_data(form))
            forces, _ = build_loads(shaft, torque_from_power(shaft.power, shaft.omega))
            force = next(f for f in forces if f.x == shaft.elements[slot].x)
            parts = (force.fy, force.fz, force.fx)
            total = [a + b for a, b in zip(total, parts)]
            largest = max(largest, *map(abs, parts))
        helical += r.fa > 0
        assert max(map(abs, total)) <= 1e-5 * largest
    assert 10 < helical < 30


# ------------------------------------------------------------------ metinler

def test_text_after_the_transfer():
    values = values_of("delikli", 1)
    text = transfer_text(shaft_form(), values, 1, 1)
    assert text == ("Çark 2. elemana yazıldı: yuvarlanma dairesi çapı 201,0309 mm, kavrama açısı 21,2188°, helis açısı 12,0978° "
                    "(Sol), kütle 8,188 kg; güç girişi 2. eleman. Milin gücü 5 → 11 kW, devri 1000 → 350,7692 d/dk oldu. "
                    "Elemanın yeri, kavrama yeri, dönüş yönü ve bağlantısı değişmedi, denetleyin. KA aktarılmaz; mil hesabı "
                    "anma torkuyla yapılır.")
    assert "Milin gücü 11 kW, devri 350,7692 d/dk oldu" in transfer_text(shaft_form() | {"power_kw": "8o", "speed_rpm": ""},
                                                                         values, 1, 1)
    assert "Milin gücü 11 kW, devri 2 → 350,7692" in transfer_text(shaft_form() | {"power_kw": "11,0", "speed_rpm": "2"},
                                                                   values, 1, 1)


def test_text_of_a_spur_gear_without_mass():
    values = values_of("G3", 0)
    text = transfer_text(shaft_form(), values, 0, 0)
    assert "Pinyon 1. elemana yazıldı" in text and "helis açısı 0°;" in text and "güç girişi 2. eleman" in text
    assert "kütle alanı değişmedi" in text and "kg" not in text
    assert "Kütle hesaplanamadığı için yazılmaz" in preview_text(values, 0, 0)


def test_preview_tells_the_same_power_input():
    for i in (0, 1):
        for slot in (0, 1):
            form = fd.place_gear(shaft_form(), slot, values_of("duz", i), DRIVES[i])
            name = form["power_input"]
            assert name == f"{power_slot(i, slot) + 1}. eleman"
            assert f"güç girişi {name}" in preview_text(values_of("duz", i), i, slot)


def test_countershaft():
    """Birinci kademenin çarkı, ardından ikinci kademenin pinyonu: gücü çark verir."""
    form = fd.place_gear(shaft_form(), 0, values_of("delikli", 1), True)
    new = fd.place_gear(form, 1, values_of("duz", 0), False)
    assert new["power_input"] == "1. eleman" and (new["power_kw"], new["speed_rpm"]) == (15, 1460)
    text = transfer_text(form, values_of("duz", 0), 0, 1)
    assert "11 → 15 kW" in text and "350,7692 → 1460 d/dk" in text


# ------------------------------------------------------------------ mil hesabının sonucu

@pytest.mark.parametrize("i, slot, d_min, safety, bearings", [
    (None, None, 16.54, 6.295, ("6005", "6005")), (1, 1, 31.93, 0.542, (None, "6305")), (0, 0, 22.95, 1.940, (None, "6305"))])
def test_result_of_the_shaft(i, slot, d_min, safety, bearings):
    form = shaft_form()
    if i is not None:
        form = fd.place_gear(form, slot, values_of("delikli", i), DRIVES[i])
    a = Analysis(parse_input(fd.form_to_data(form)))
    assert round(a.res.min_diameter * 1e3, 2) == d_min and a.overall == ("UYGUN" if i is None else "YETERSİZ")
    assert min(s.governing.stress.safety_fatigue for s in a.fres.sections if not s.unloaded) == pytest.approx(safety, abs=5e-4)
    found = [b.selected.name if b.selected else None for b in a.sres.bearings]
    assert found == list(bearings)

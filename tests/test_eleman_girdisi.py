"""İki elemanlı tasarım dosyası: girdi hataları ve form → dosya → form."""
import copy
import itertools
import math

import pytest
import yaml

from shaft_sizing.elements import element_names
from shaft_sizing.form_data import (
    DEFAULT_KINDS,
    KIND_CHOICES,
    change_kinds,
    dump_yaml,
    form_from_data,
    form_to_data,
    number_text,
)
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.models import CouplingInput, GearInput, PulleyInput
from tests.test_yukler import NEW_EXAMPLES, OLD_EXAMPLES, design

GEAR = {"type": "gear", "x_mm": 60, "pitch_diameter_mm": 100, "pressure_angle_deg": 20}
PULLEY = {"type": "pulley", "x_mm": 60, "diameter_mm": 120, "force_factor": 2}
COUPLING = {"type": "coupling", "x_mm": 60}
REMOVE = object()


def changed(name, *changes):
    """changes: (yol, değer); yol 'elements.0.hand' gibi, REMOVE alanı siler."""
    data = design(name)
    for path, value in changes:
        *parents, last = (int(p) if p.isdigit() else p for p in path.split("."))
        target = data
        for p in parents:
            target = target[p]
        if value is REMOVE:
            del target[last]
        else:
            target[last] = value
    return data


# ------------------------------------------------------------------ okuma

def test_elements_are_read_in_si():
    inp = parse_input(design("ara_mil"))
    first, second = inp.elements
    assert first == GearInput(pytest.approx(0.06), pytest.approx(0.2), pytest.approx(math.radians(20)),
                              pytest.approx(math.radians(12)), "right", 0)
    assert second.mesh_angle == pytest.approx(math.pi) and inp.gear is first and inp.coupling is None
    assert (inp.rotation, inp.power_input, inp.locating, inp.basic) == (1, 1, "A", False)
    assert [k.element_index for k in inp.keys] == [0, 1] and inp.stiffness.masses == (7, 1.6)

    inp = parse_input(design("kasnak_disli"))
    assert inp.elements[0] == PulleyInput(pytest.approx(-0.065), pytest.approx(0.16), 2, pytest.approx(math.pi / 2))
    load = inp.extra_loads[0]
    assert (load.name, load.x, load.fy, load.fz, load.fa) == ("Kasnak ağırlığı", pytest.approx(-0.065), -40, 0, 0)
    assert inp.gear is inp.elements[1]


def test_optional_fields_in_the_old_format():
    """rotation, power_input, bearings.locating ve extra_loads eski biçimde de yazılabilir."""
    assert parse_input(design("tasarim_rijitlik")).basic
    data = changed("tasarim_rijitlik", ("rotation", "ccw"), ("power_input", 1), ("bearings.locating", "B"),
                   ("extra_loads", [{"x_mm": 50, "fa_n": 10}]))
    inp = parse_input(data)
    assert (inp.rotation, inp.power_input, inp.locating, inp.basic) == (-1, 1, "B", False)
    assert inp.extra_loads[0].name == "Ek kuvvet 1" and inp.elements[1] == CouplingInput(inp.coupling.x)
    for path, value in (("rotation", "cw"), ("power_input", 2), ("bearings.locating", "A"), ("extra_loads", [])):
        assert parse_input(changed("tasarim_rijitlik", (path, value))).basic     # varsayılanı yazmak düzeni değiştirmez


# ------------------------------------------------------------------ girdi hataları

@pytest.mark.parametrize("name, changes, fragments", [
    ("ara_mil", [("gear", {"x_mm": 1})], ["'elements' ile 'gear' birlikte kullanılamaz"]),
    ("ara_mil", [("coupling", {"x_mm": 1})], ["'elements' ile 'coupling' birlikte kullanılamaz"]),
    ("ara_mil", [("elements", [GEAR])], ["'elements' tam iki elemandan", "1 eleman"]),
    ("ara_mil", [("elements", [GEAR, COUPLING, PULLEY])], ["'elements' tam iki elemandan", "3 eleman"]),
    ("ara_mil", [("elements", {"type": "gear"})], ["'elements' tam iki elemandan"]),
    ("ara_mil", [("elements.0", "gear")], [r"'elements\[1\]' bir anahtar-değer listesi olmalı"]),
    ("ara_mil", [("elements.1.type", "sprocket")], [r"elements\[2\].type", "'sprocket'", r"pulley \(kasnak\)"]),
    ("ara_mil", [("elements.1.type", REMOVE)], [r"Zorunlu alan eksik: 'elements\[2\].type'"]),
    ("ara_mil", [("elements.0.helix", 12)], [r"Bilinmeyen alan\(lar\): 'elements\[1\].helix'"]),
    ("kasnak_disli", [("elements.0.mesh_angle_deg", 12)], [r"Bilinmeyen alan\(lar\): 'elements\[1\].mesh_angle_deg'"]),
    ("kasnak_disli", [("elements.0.force_factor", REMOVE)], [r"Zorunlu alan eksik: 'elements\[1\].force_factor'"]),
    ("kasnak_disli", [("elements.1.pitch_diameter_mm", REMOVE)],
     [r"Zorunlu alan eksik: 'elements\[2\].pitch_diameter_mm'"]),
    ("ara_mil", [("elements.0.helix_angle_deg", 46)], [r"Helis açısı \('elements\[1\].helix_angle_deg'\)", "0° ile 45°"]),
    ("ara_mil", [("elements.0.helix_angle_deg", -1)], [r"elements\[1\].helix_angle_deg", "0° ile 45°"]),
    ("ara_mil", [("elements.1.hand", REMOVE)], [r"Zorunlu alan eksik: 'elements\[2\].hand'", "helis yönü"]),
    ("ara_mil", [("elements.1.hand", "sağ")], [r"Helis yönü \('elements\[2\].hand'\) right ya da left"]),
    ("ara_mil", [("elements.0.pressure_angle_deg", 45)], [r"elements\[1\].pressure_angle_deg", "0° ile 45°"]),
    ("ara_mil", [("elements.0.pitch_diameter_mm", 0)], [r"elements\[1\].pitch_diameter_mm", "sıfırdan büyük"]),
    ("ara_mil", [("elements.0.x_mm", "orta")], [r"'elements\[1\].x_mm' bir sayı olmalı"]),
    ("kasnak_disli", [("elements.0.force_factor", 0.99)], [r"elements\[1\].force_factor", "en az 1"]),
    ("kasnak_disli", [("elements.0.diameter_mm", -5)], [r"Kasnak çapı \('elements\[1\].diameter_mm'\)"]),
    ("ara_mil", [("elements.1.x_mm", 60)], ["1. dişli ve 2. dişli aynı konumda olamaz", r"elements\[1\].x_mm", "60 mm"]),
    ("ara_mil", [("elements.1.x_mm", 200)], [r"2. dişli \('elements\[2\].x_mm'\), B yatağıyla aynı konumda"]),
    ("kasnak_disli", [("elements.0.x_mm", 0)], [r"Kasnak \('elements\[1\].x_mm'\), A yatağıyla aynı konumda"]),
    ("kasnak_disli", [("extra_loads.0.fy_n", 0)], [r"'extra_loads\[1\]'", "üç bileşeni de 0", "'fy_n', 'fz_n' ya da 'fa_n'"]),
    ("kasnak_disli", [("extra_loads.0.fy_n", REMOVE)], [r"'extra_loads\[1\]'", "üç bileşeni de 0"]),
    ("kasnak_disli", [("extra_loads.0.fx_n", 5)], [r"Bilinmeyen alan\(lar\): 'extra_loads\[1\].fx_n'"]),
    ("kasnak_disli", [("extra_loads.0.x_mm", REMOVE)], [r"Zorunlu alan eksik: 'extra_loads\[1\].x_mm'"]),
    ("kasnak_disli", [("extra_loads.0.fy_n", "ağır")], [r"'extra_loads\[1\].fy_n' bir sayı olmalı"]),
    ("kasnak_disli", [("extra_loads", {"x_mm": 1})], ["'extra_loads' bir liste olmalı"]),
    ("kasnak_disli", [("extra_loads.0.x_mm", 193)],
     ["Ek kuvvet 'Kasnak ağırlığı'", r"extra_loads\[1\].x_mm", "x = 193 mm", "kademelerinin dışında"]),
    ("ara_mil", [("elements", [{**COUPLING, "x_mm": 60}, {**COUPLING, "x_mm": 140}])],
     ["hiç kuvvet etkimiyor", "'elements'", "'extra_loads'"]),
    ("ara_mil", [("bearings.locating", "C")], [r"Sabit yatak \('bearings.locating'\) A ya da B", "'C'"]),
    ("ara_mil", [("bearings.locating", "a")], ["bearings.locating"]),
    ("tasarim_rijitlik", [("bearings.locating", 1)], ["bearings.locating"]),
    ("ara_mil", [("rotation", "sağ")], [r"'rotation'\) cw ya da ccw"]),
    ("ara_mil", [("power_input", 3)], [r"'power_input'\) 1 ya da 2"]),
    ("ara_mil", [("power_input", True)], [r"'power_input'\) 1 ya da 2"]),
    ("ara_mil", [("keys.0.location", "gear")], [r"'keys\[1\].location'", "1 ya da 2", "'gear'"]),
    ("ara_mil", [("keys.0.location", 3)], [r"'keys\[1\].location'", "1 ya da 2"]),
    ("ara_mil", [("keys.1.location", 1)], [r"Aynı yere \(1\)"]),
    ("tasarim_rijitlik", [("keys.0.location", 1)], [r"'keys\[1\].location'", "'gear'", "'coupling'"]),
    ("ara_mil", [("stiffness.gear_mass_kg", 2)], ["'stiffness.gear_mass_kg' bu biçimde kullanılamaz", "'masses_kg:"]),
    ("tasarim_rijitlik", [("stiffness.masses_kg", [1, 2])],
     ["'stiffness.masses_kg' bu biçimde kullanılamaz", "'gear_mass_kg'"]),
    ("ara_mil", [("stiffness.masses_kg", [1])], ["'stiffness.masses_kg' iki sayıdan"]),
    ("ara_mil", [("stiffness.masses_kg", [1, -2])], ["2. elemanın kütlesi", r"'stiffness.masses_kg\[2\]'", "negatif"]),
])
def test_input_errors(name, changes, fragments):
    data = changed(name, *changes)
    with pytest.raises(InputError) as error:
        parse_input(data)
    for fragment in fragments:
        error.match(fragment)


def test_limits_that_are_accepted():
    """Sınır değerler geçerlidir: β = 45°, k = 1; kaplin yatakla aynı yerde olabilir."""
    parse_input(changed("ara_mil", ("elements.0.helix_angle_deg", 45)))
    parse_input(changed("kasnak_disli", ("elements.0.force_factor", 1)))
    data = changed("tasarim_rijitlik", ("coupling.x_mm", 0))
    data.pop("keys")
    parse_input(data)


# ------------------------------------------------------------------ form → dosya → form

def as_typed(form):
    """Formdaki sayılar, alanlarda göründükleri metin olarak."""
    def text(value):
        return number_text(value) if isinstance(value, float) else value
    return {f: [{c: text(v) for c, v in row.items()} for row in value] if isinstance(value, list) else text(value)
            for f, value in form.items()}


def assert_round_trip(data):
    form = form_from_data(data)
    saved = yaml.safe_load(dump_yaml(form_to_data(as_typed(form))))
    assert saved == data
    assert form_from_data(saved) == form
    return form


@pytest.mark.parametrize("name", [*OLD_EXAMPLES, *NEW_EXAMPLES])
def test_examples_round_trip(name):
    data = design(name)
    assert ("elements" in form_to_data(form_from_data(data))) == (name in NEW_EXAMPLES)
    assert_round_trip(data)


ELEMENTS = {
    "gear": {"pitch_diameter_mm": 100, "pressure_angle_deg": 20, "helix_angle_deg": 15, "hand": "left",
             "mesh_angle_deg": 250},
    "pulley": {"diameter_mm": 120, "force_factor": 1.5, "pull_angle_deg": 30},
    "coupling": {},
}


@pytest.mark.parametrize("kinds", list(itertools.product(ELEMENTS, repeat=2)), ids="-".join)
def test_every_pair_of_types(kinds):
    data = design("ara_mil")
    data["elements"] = [{"type": k, "x_mm": x, **ELEMENTS[k]} for k, x in zip(kinds, (60, 140))]
    if kinds == ("coupling", "coupling"):
        data["extra_loads"] = [{"name": "Ağırlık", "x_mm": 100, "fy_n": -500}]
    inp = parse_input(data)
    assert tuple(e.kind for e in inp.elements) == kinds
    form = assert_round_trip(data)
    assert (KIND_CHOICES[form["element1"]], KIND_CHOICES[form["element2"]]) == kinds
    # Ekranda olmayan alanlara dokunulmaz, varsayılanında duran isteğe bağlı alan yazılmaz
    for item, kind in zip(data["elements"], kinds):
        for field in ("mesh_angle_deg", "pull_angle_deg", "helix_angle_deg", "hand"):
            item.pop(field, None)
    if kinds != DEFAULT_KINDS:
        assert_round_trip(data)
    names = element_names(inp)
    kind_names = {v: k for k, v in KIND_CHOICES.items()}
    if kinds[0] == kinds[1]:
        assert names == (f"1. {kind_names[kinds[0]].lower()}", f"2. {kind_names[kinds[0]].lower()}")
    else:
        assert names == tuple(kind_names[k] for k in kinds)


def test_basic_layout_is_saved_in_the_old_format():
    """'elements' ile yazılmış temel düzen eski biçimde kaydedilir; tek yeni seçenek bile yeni biçime geçirir."""
    old = design("tasarim_rijitlik")
    form = form_from_data(old)
    listed = design("helis")
    for field in ("helix_angle_deg", "hand"):
        listed["elements"][0].pop(field)
    assert form_to_data(form_from_data(listed)) == form_to_data(form) == old
    for field, value, path in (("rotation", "Saat yönünün tersi", ("rotation", "ccw")),
                               ("power_input", "1. eleman", ("power_input", 1)), ("locating", "B", None),
                               ("mesh_angle_deg", "90", None)):
        saved = form_to_data({**form, field: value})
        assert "gear" not in saved and [e["type"] for e in saved["elements"]] == ["gear", "coupling"]
        assert [k["location"] for k in saved["keys"]] == [1, 2] and "gear_mass_kg" not in saved["stiffness"]
        assert path is None or saved[path[0]] == path[1]
    assert form_to_data({**form, "locating": "B"})["bearings"]["locating"] == "B"


def test_extra_load_rows():
    form = form_from_data(design("kasnak_disli"))
    row = {"name": None, "x_mm": "50", "fy_n": "0", "fz_n": "−12,5", "fa_n": None}
    empty = dict.fromkeys(row)
    saved = form_to_data({**form, "extra_loads": [empty, row]})
    assert saved["extra_loads"] == [{"x_mm": 50, "fz_n": -12.5}]        # 0 ve boş bileşen yazılmaz
    assert "extra_loads" not in form_to_data({**form, "extra_loads": [empty]})
    with pytest.raises(InputError, match="Ek kuvvetler, 1. satır: x boş"):
        form_to_data({**form, "extra_loads": [{**row, "x_mm": None}]})
    with pytest.raises(InputError, match="Ek kuvvetler, 1. satır, yatay: .* bir sayı değil"):
        form_to_data({**form, "extra_loads": [{**row, "fz_n": "12 N"}]})


def test_missing_element_values_name_the_element():
    form = form_from_data(design("ara_mil"))
    with pytest.raises(InputError, match="2. dişli, taksimat çapı boş"):
        form_to_data({**form, "pitch_diameter_mm_2": ""})
    with pytest.raises(InputError, match="1. dişli konumu boş"):
        form_to_data({**form, "gear_x_mm": ""})
    with pytest.raises(InputError, match="1. dişli: helis yönü boş"):
        form_to_data({**form, "hand": None})
    pulley = form_from_data(design("kasnak_disli"))
    with pytest.raises(InputError, match="Mil kuvveti katsayısı k boş"):
        form_to_data({**pulley, "force_factor": None})


def test_changing_the_type_renames_untouched_keys():
    old = form_from_data(design("tasarim_rijitlik"))
    old["gear_key_name"], old["coupling_key_name"] = "Dişli federi", "Özel ad"
    new = change_kinds(old, {**old, "element1": "Kasnak"})
    assert new["gear_key_name"] == "Kasnak federi" and new["coupling_key_name"] == "Özel ad"
    assert new["pitch_diameter_mm"] == old["pitch_diameter_mm"]         # geri dönülürse değerler durur


def test_unreadable_new_fields_are_reported():
    for path, value in (("rotation", "sağ"), ("power_input", "1"), ("elements.0.hand", 5), ("extra_loads", 3),
                        ("bearings.locating", "C"), ("stiffness.masses_kg", [1])):
        with pytest.raises(InputError, match=path.split(".")[-1]):
            form_from_data(changed("ara_mil", (path, copy.deepcopy(value))))

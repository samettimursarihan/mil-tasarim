import copy

import pytest

from shaft_sizing.input_loader import InputError, load_bearing_catalog, parse_input
from tests.test_calculations import REFERENCE
from tests.test_fatigue import stepped_data
from tests.test_selection import EXAMPLES, design_data


def test_keys_require_fatigue_steps():
    data = copy.deepcopy(REFERENCE)
    data["keys"] = design_data()["keys"]
    with pytest.raises(InputError, match="'fatigue.steps' .* gerekli"):
        parse_input(data)


def test_bearings_design_requires_fatigue_steps():
    data = copy.deepcopy(REFERENCE)
    data["bearings_design"] = {"life_hours": 20000}
    with pytest.raises(InputError, match="'fatigue.steps' .* gerekli"):
        parse_input(data)


def test_life_must_be_positive():
    data = design_data()
    data["bearings_design"]["life_hours"] = 0
    with pytest.raises(InputError, match="Hedef ömür"):
        parse_input(data)


def test_missing_catalog_file():
    data = design_data()
    data["bearings_design"]["catalog"] = "yok.yaml"
    with pytest.raises(InputError, match="Rulman kataloğu bulunamadı"):
        parse_input(data, base_dir=EXAMPLES)


def test_relative_catalog_path(tmp_path):
    (tmp_path / "kat.yaml").write_text(
        "bearings:\n  - {name: X25, d_mm: 25, D_mm: 40, B_mm: 10, C_kn: 9, C0_kn: 5}\n", encoding="utf-8")
    data = design_data()
    data["bearings_design"]["catalog"] = "kat.yaml"
    inp = parse_input(data, base_dir=tmp_path)
    assert [b.name for b in inp.bearing_design.catalog] == ["X25"]


def test_bad_catalog_entry(tmp_path):
    p = tmp_path / "kat.yaml"
    p.write_text("bearings:\n  - {name: X25, d_mm: 25, D_mm: 20, B_mm: 10, C_kn: 9, C0_kn: 5}\n", encoding="utf-8")
    with pytest.raises(InputError, match="dış çap iç çaptan büyük"):
        load_bearing_catalog(p)


@pytest.mark.parametrize("field, value, message", [
    ("location", "rulman", "'gear' .* ya da 'coupling'"),
    ("form", "C", "formu A ya da B"),
    ("hub_width_mm", 0, "Göbek genişliği"),
    ("tau_allow_mpa", -5, "kayma gerilmesi"),
])
def test_invalid_key_fields(field, value, message):
    data = design_data()
    data["keys"][0][field] = value
    with pytest.raises(InputError, match=message):
        parse_input(data)


def test_duplicate_key_location():
    data = design_data()
    data["keys"][1]["location"] = "gear"
    with pytest.raises(InputError, match="birden fazla feder"):
        parse_input(data)


def test_form_lowercase_accepted():
    data = design_data()
    data["keys"][0]["form"] = "a"
    assert parse_input(data).keys[0].form == "A"


def test_stage2_example_has_no_stage3():
    inp = parse_input(stepped_data())
    assert inp.bearing_design is None and inp.keys == ()

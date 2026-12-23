import copy

import pytest

from shaft_sizing.input_loader import InputError, load_input, parse_input
from tests.test_calculations import REFERENCE


def modified(path, value):
    data = copy.deepcopy(REFERENCE)
    *parents, last = path.split(".")
    target = data
    for p in parents:
        target = target[p]
    if value is KeyError:
        del target[last]
    else:
        target[last] = value
    return data


def test_valid_input_converted_to_si():
    inp = parse_input(copy.deepcopy(REFERENCE))
    assert inp.power == 5000
    assert inp.bearing_b_x == pytest.approx(0.2)
    assert inp.yield_strength == pytest.approx(370e6)


@pytest.mark.parametrize(
    "path, value, message",
    [
        ("power_kw", KeyError, "Zorunlu alan eksik: 'power_kw'"),
        ("gear.pitch_diameter_mm", KeyError, "Zorunlu alan eksik: 'gear.pitch_diameter_mm'"),
        ("power_kw", "beş", "'power_kw' bir sayı olmalı"),
        ("power_kw", True, "'power_kw' bir sayı olmalı"),
        ("speed_rpm", -10, "Devir"),
        ("power_kw", 0, "Güç"),
        ("gear.pressure_angle_deg", 60, "Kavrama açısı 0° ile 45° arasında"),
        ("bearings.b_mm", 0, "İki yatak aynı konumda olamaz"),
        ("gear.x_mm", 200, "Dişli, B yatağıyla aynı konumda"),
        ("coupling.x_mm", 100, "Dişli ve kaplin aynı konumda"),
        ("safety_factor", 0.5, "Emniyet katsayısı en az 1"),
        ("material.yield_strength_mpa", float("nan"), "sonlu bir sayı"),
        ("gear", "yok", "'gear' bir anahtar-değer listesi olmalı"),
    ],
)
def test_invalid_inputs(path, value, message):
    with pytest.raises(InputError, match=message):
        parse_input(modified(path, value))


def test_unknown_key():
    data = copy.deepcopy(REFERENCE)
    data["gear"]["pitch_diametr_mm"] = 100
    with pytest.raises(InputError, match="Bilinmeyen alan"):
        parse_input(data)


def test_missing_file(tmp_path):
    with pytest.raises(InputError, match="bulunamadı"):
        load_input(tmp_path / "yok.yaml")


def test_bad_yaml(tmp_path):
    p = tmp_path / "bozuk.yaml"
    p.write_text("power_kw: [5\n", encoding="utf-8")
    with pytest.raises(InputError, match="biçim hatası"):
        load_input(p)


def test_empty_file(tmp_path):
    p = tmp_path / "bos.yaml"
    p.write_text("", encoding="utf-8")
    with pytest.raises(InputError, match="boş"):
        load_input(p)

"""Form ile YAML arasındaki dönüşüm: sayı yazımı."""
import math

import pytest
import yaml

from shaft_sizing.form_data import (
    dump_yaml,
    form_from_data,
    form_to_data,
    looks_grouped,
    number_text,
    parse_number,
)
from shaft_sizing.input_loader import InputError
from tests.test_selection import EXAMPLES


def example(name="tasarim_rijitlik"):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text, value", [
    ("7,5", 7.5), ("7.5", 7.5), (" 7,5 ", 7.5), ("0,0005", 0.0005), (",5", 0.5), ("5,", 5), ("-10", -10), ("+3", 3),
    ("−2,5", -2.5), ("5e-4", 0.0005), ("1,5E3", 1500), ("20000", 20000), ("1.500", 1.5), ("1,500", 1.5),
])
def test_readable_numbers(text, value):
    assert parse_number(text, "Güç") == value


@pytest.mark.parametrize("text, message", [
    ("1.500,5", "hem nokta hem virgül"), ("1,500.5", "hem nokta hem virgül"), ("1.500.000", "bir sayı değil"),
    ("beş", "bir sayı değil"), ("5 kW", "bir sayı değil"), ("1 500", "bir sayı değil"), ("1_500", "bir sayı değil"),
    ("nan", "bir sayı değil"), ("inf", "bir sayı değil"), ("٥", "bir sayı değil"), ("-", "bir sayı değil"),
    (",", "bir sayı değil"), ("1e", "bir sayı değil"), ("0x10", "bir sayı değil"), ("1e999", "çok büyük"),
])
def test_unreadable_numbers(text, message):
    with pytest.raises(InputError, match=f"Güç: .*{message}"):
        parse_number(text, "Güç")


@pytest.mark.parametrize("value, text", [
    (7.5, "7,5"), (2.0, "2"), (100, "100"), (-10.0, "-10"), (0.0005, "0,0005"), (1e-7, "0,0000001"),
    (1e22, "1" + "0" * 22), (None, ""),
])
def test_number_text(value, text):
    assert number_text(value) == text


@pytest.mark.parametrize("value", [0.1, 1 / 3, math.pi * 1e6, 156.3, 26.02, 1e-300, 1.7976931348623157e308, -0.05])
def test_number_text_reads_back_exactly(value):
    assert parse_number(number_text(value), "x") == value


@pytest.mark.parametrize("text, expected", [
    ("20.000", True), ("1,500", True), ("-1.500", True), ("1.125", True), ("1,125", False), ("0.005", False),
    ("7,5", False), ("1500", False),
    ("1.5000", False), ("", False), (None, False),
])
def test_looks_grouped(text, expected):
    assert looks_grouped(text) is expected


@pytest.mark.parametrize("name", sorted(p.stem for p in EXAMPLES.glob("*.yaml")))
def test_examples_survive_text_fields(name):
    """YAML → form → alanlardaki metin → YAML: değerler aynı kalır."""
    data = yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))
    gear = data["gear"] if "gear" in data else next(e for e in data["elements"] if e["type"] == "gear")
    gear["pitch_diameter_mm"], data["speed_rpm"] = 156.3, 1000 / 3
    form = form_from_data(data)
    for field, value in form.items():
        if isinstance(value, float) or value is None:
            form[field] = number_text(value) if field != "surface" else value
        elif isinstance(value, list):
            form[field] = [{c: number_text(v) if isinstance(v, float) else v for c, v in row.items()} for row in value]
    assert form_to_data(form) == data
    assert yaml.safe_load(dump_yaml(form_to_data(form))) == data


@pytest.mark.parametrize("ratio, name, number", [
    (1, "Sabit", None), (0, "Dur-kalk, 0 ile T arası", None), (-1, "Ters dönen, −T ile +T arası", None),
    (0.5, "Özel oran", 0.5),
])
def test_torque_ratio_round_trip(ratio, name, number):
    data = example()
    if ratio != 1:
        data["fatigue"]["torque_ratio"] = ratio
    form = form_from_data(data)
    assert (form["torsion"], form["torque_ratio"]) == (name, number)
    assert form_to_data(form) == data and yaml.safe_load(dump_yaml(form_to_data(form))) == data
    # 1 açıkça yazılmışsa da kaydedilen dosyaya girmez
    data["fatigue"]["torque_ratio"] = ratio
    assert ("torque_ratio" in form_to_data(form_from_data(data))["fatigue"]) == (ratio != 1)


def test_custom_ratio_must_be_filled():
    form = form_from_data(example())
    form["torsion"] = "Özel oran"
    with pytest.raises(InputError, match="Burulma oranı Tmin/Tmax boş"):
        form_to_data(form)
    form["torque_ratio"] = "−0,25"
    assert form_to_data(form)["fatigue"]["torque_ratio"] == -0.25


def test_shear_deformation_is_written_only_when_off():
    data = example()
    for value in (None, True, False):
        if value is not None:
            data["stiffness"]["shear_deformation"] = value
        form = form_from_data(data)
        assert form["shear_deformation"] is (value is not False)
        assert form_to_data(form)["stiffness"].get("shear_deformation") is (False if value is False else None)


@pytest.mark.parametrize("block, field, value", [
    ("fatigue", "torque_ratio", "sabit"), ("fatigue", "torque_ratio", True), ("stiffness", "shear_deformation", 1),
])
def test_wrong_types_are_reported(block, field, value):
    data = example()
    data[block][field] = value
    with pytest.raises(InputError, match=f"{block}.{field}"):
        form_from_data(data)

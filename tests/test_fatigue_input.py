import pytest

from shaft_sizing.input_loader import InputError, parse_input
from tests.test_fatigue import stepped_data


def fatigue(data):
    return data["fatigue"]


def test_valid_stepped_input():
    inp = parse_input(stepped_data())
    assert inp.fatigue is not None
    assert inp.fatigue.surface == "ince_talas"
    assert len(inp.fatigue.steps) == 5
    assert inp.fatigue.material.fatigue_strength == pytest.approx(240e6)


# ---- madde 4: malzeme tutarlılığı

def test_fatigue_strength_must_be_below_bending_yield():
    data = stepped_data()
    fatigue(data)["material"]["fatigue_strength_mpa"] = 410
    with pytest.raises(InputError, match="σ_eD .* σ_eAk'den .* küçük olmalı"):
        parse_input(data)


def test_yield_must_not_exceed_tensile_strength():
    data = stepped_data()
    data["material"]["yield_strength_mpa"] = 520
    with pytest.raises(InputError, match="Re .* Rm'den .* büyük olamaz"):
        parse_input(data)


def test_yield_equal_to_tensile_strength_is_allowed():
    data = stepped_data()
    data["material"]["yield_strength_mpa"] = 500
    parse_input(data)


# ---- kademeler

def test_step_gap():
    data = stepped_data()
    fatigue(data)["steps"][1]["start_mm"] = 20
    with pytest.raises(InputError, match="boşluk var: 15 mm ile 20 mm"):
        parse_input(data)


def test_step_overlap():
    data = stepped_data()
    fatigue(data)["steps"][1]["start_mm"] = 10
    with pytest.raises(InputError, match="çakışıyor"):
        parse_input(data)


def test_steps_must_cover_elements():
    data = stepped_data()
    fatigue(data)["steps"][4]["end_mm"] = 250   # kaplin x = 260 dışarıda kalır
    with pytest.raises(InputError, match="Kaplin .* kademelerinin dışında"):
        parse_input(data)


def test_step_end_after_start():
    data = stepped_data()
    fatigue(data)["steps"][0]["end_mm"] = -20
    with pytest.raises(InputError, match="bitiş .* başlangıçtan .* büyük olmalı"):
        parse_input(data)


def test_step_diameter_positive():
    data = stepped_data()
    fatigue(data)["steps"][0]["diameter_mm"] = 0
    with pytest.raises(InputError, match="Kademe çapı"):
        parse_input(data)


# ---- kesitler

def test_section_outside_steps():
    data = stepped_data()
    fatigue(data)["sections"][0]["x_mm"] = 300
    with pytest.raises(InputError, match="kademelerinin dışında"):
        parse_input(data)


def test_section_beta_and_alpha_together():
    data = stepped_data()
    fatigue(data)["sections"][0].update({"alpha_k": 2.0, "eta_k": 0.5})
    with pytest.raises(InputError, match="ikisi birden değil"):
        parse_input(data)


def test_section_without_beta():
    data = stepped_data()
    del fatigue(data)["sections"][0]["beta_k"]
    with pytest.raises(InputError, match="beta_k veya alpha_k ile eta_k birlikte"):
        parse_input(data)


def test_section_alpha_without_eta():
    data = stepped_data()
    sec = fatigue(data)["sections"][0]
    del sec["beta_k"]
    sec["alpha_k"] = 2.0
    with pytest.raises(InputError, match="beta_k veya alpha_k ile eta_k birlikte"):
        parse_input(data)


@pytest.mark.parametrize("field, value, message", [
    ("beta_k", 0.8, "βk en az 1"),
    ("eta_k", 1.5, "ηk 0 ile 1 arasında"),
    ("alpha_k", 0.5, "αk en az 1"),
])
def test_section_factor_ranges(field, value, message):
    data = stepped_data()
    sec = fatigue(data)["sections"][0]
    if field != "beta_k":
        del sec["beta_k"]
        sec.update({"alpha_k": 2.0, "eta_k": 0.5})
    sec[field] = value
    with pytest.raises(InputError, match=message):
        parse_input(data)


def test_unknown_section_key():
    data = stepped_data()
    fatigue(data)["sections"][0]["betak"] = 1.5
    with pytest.raises(InputError, match="Bilinmeyen alan"):
        parse_input(data)


# ---- yüzey ve blok yapısı

def test_unknown_surface():
    data = stepped_data()
    fatigue(data)["surface"] = "kumlanmış"
    with pytest.raises(InputError, match="Bilinmeyen yüzey kalitesi.*ince talaş"):
        parse_input(data)


def test_missing_fatigue_material_field():
    data = stepped_data()
    del fatigue(data)["material"]["shear_allowable_mpa"]
    with pytest.raises(InputError, match="Zorunlu alan eksik: 'fatigue.material.shear_allowable_mpa'"):
        parse_input(data)


def test_empty_steps():
    data = stepped_data()
    fatigue(data)["steps"] = []
    with pytest.raises(InputError, match="en az bir kademe"):
        parse_input(data)

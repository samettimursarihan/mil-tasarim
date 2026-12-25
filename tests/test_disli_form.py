"""Dişli formu ile tasarım dosyası arasındaki dönüşüm: gidiş-dönüş, yazılan alanlar, hata iletileri."""
import copy

import pytest
import yaml

from gear_sizing import form_data as gfd
from gear_sizing.design import design_pair
from gear_sizing.form_data import dump_yaml, form_from_data, form_to_data
from gear_sizing.input_loader import InputError, parse_gear_input
from shaft_sizing import form_data as fd
from shaft_sizing.form_data import number_text
from tests.disli_ornekleri import BODY_CASES, CASES, EXAMPLE_NAMES, EXAMPLES, case, changed, example

ALL = (*EXAMPLE_NAMES, *CASES, *BODY_CASES)
HEADER = "# Dişli çifti girdisi – arayüzden kaydedildi\n"


def as_text(form):
    """Alanlardaki gibi: sayılar virgüllü metin, boşlar boş metin."""
    choices = ("quality", "driver", "machine", "pinion_material", "wheel_material")
    return {k: number_text(v) if isinstance(v, float) or v is None and k not in choices else v for k, v in form.items()}


def saved(name="duz", **fields):
    """Alanları değiştirilmiş formun dosyaya yazılan gear_pair bloğu."""
    return form_to_data(form_from_data(case(name)) | fields)["gear_pair"]


# ------------------------------------------------------------------ gidiş-dönüş

@pytest.mark.parametrize("name", ALL)
def test_round_trip(name):
    data = case(name)
    before, expected = copy.deepcopy(data), parse_gear_input(data)
    form = form_from_data(data)
    assert data == before
    for given in (form, as_text(form)):
        out = form_to_data(given)
        assert parse_gear_input(out) == expected
        text = dump_yaml(out).decode("utf-8")
        assert text.startswith(HEADER) and parse_gear_input(yaml.safe_load(text)) == expected
        assert form_from_data(out) == form
    assert out.get("report") == data.get("report")


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_example_is_written_back_as_it_is(name):
    """Örneklerde fazladan alan yazılmaz."""
    data = example(name)
    for field in ("bore_mm", "keyway"):
        assert field not in data["gear_pair"] or name == "delikli"
    assert form_to_data(form_from_data(data)) == data


def test_left_hand_round_trip():
    data = changed(example("helis"), pinion_hand="left")
    assert form_from_data(data)["pinion_hand"] == "Sol" and form_to_data(form_from_data(data)) == data
    assert "pinion_hand" not in form_to_data(form_from_data(changed(example("helis"), pinion_hand="right")))["gear_pair"]


def test_names_are_found_without_turkish_letters():
    data = changed(example("duz"), materials=["42crmo4v nitrurlu", "GG-25"], application={"driver": "Elektrik motoru",
                                                                                          "machine": "orta darbeli"})
    form = form_from_data(data)
    assert (form["pinion_material"], form["driver"]) == ("42CrMo4V nitrürlü", "elektrik motoru")
    assert parse_gear_input(form_to_data(form)) == parse_gear_input(data)


# ------------------------------------------------------------------ ne yazılır

def test_defaults_are_not_written():
    data = changed(example("duz"), helix_angle_deg=0, pressure_angle_deg=20, profile_shift=[0, 0], pinion_hand="right",
                   tool={"dedendum": 1.25, "tip_radius": 0.375}, bore_mm=[0, 0], keyway=False, reversing=False,
                   factors={}, lubrication={}, safety={})
    assert form_to_data(form_from_data(data)) == example("duz")


def test_filled_safeties_are_always_written():
    assert saved(root_safety="1,4", flank_safety="1,2")["safety"] == {"root": 1.4, "flank": 1.2}
    assert "safety" not in saved(root_safety="", flank_safety="")


@pytest.mark.parametrize("text, limit", [("", 2), ("1,4", 1.4), ("1,7", 1.7)])
def test_root_safety_with_reversed_loading(text, limit):
    gear = saved(reversing=True, root_safety=text)
    d = design_pair(parse_gear_input({"gear_pair": gear}))
    assert d.inp.root_safety == limit and d.inp.reversing
    assert gfd.root_safety_hint(True) == "2" and gfd.root_safety_hint(False) == "1,4"


HIDDEN = [
    ("load", "Pinyondaki tork", {"torque_nm": "98,1"}, "power_kw", "torque_nm"),
    ("width", "Genişlik oranı ψ", {"width_ratio": "5"}, "width_mm", "width_ratio"),
    ("ka", "Elle", {"application_factor": "1,5"}, "application", "application_factor"),
    ("module_auto", True, {}, "module_mm", None),
]


@pytest.mark.parametrize("switch, value, fields, gone, new", HIDDEN)
def test_only_the_chosen_option_is_written(switch, value, fields, gone, new):
    """Seçili olmayan seçeneğin yazılanı formda durur, dosyaya girmez."""
    first = form_from_data(example("duz"))
    form = first | fields
    assert form_to_data(form)["gear_pair"].get(new) is None
    gear = form_to_data(form | {switch: value})["gear_pair"]
    assert (gear["module_mm"] == "auto") if new is None else (gone not in gear and new in gear)
    assert form_to_data(form | {switch: first[switch]})["gear_pair"] == example("duz")["gear_pair"]


def test_shift_or_distance():
    fields = dict(x1="0,2", x2="-0,1", center_distance_mm="123", pinion_shift="0,4")
    assert saved(**fields)["profile_shift"] == [0.2, -0.1] and "center_distance_mm" not in saved(**fields)
    gear = saved(shift="Eksen aralığı a", **fields)
    assert (gear["center_distance_mm"], gear["pinion_shift"]) == (123, 0.4) and "profile_shift" not in gear
    assert "pinion_shift" not in saved(shift="Eksen aralığı a", center_distance_mm="123")


def test_hand_is_written_only_on_a_helical_gear():
    assert "pinion_hand" not in saved(pinion_hand="Sol")
    assert saved(pinion_hand="Sol", helix_angle_deg="12")["pinion_hand"] == "left"


def test_keyway_needs_a_bore():
    for bore in ("", "0", None, "8o"):
        assert not gfd.has_bore({"pinion_bore_mm": bore}, 0)
    assert "keyway" not in saved("delikli", pinion_bore_mm="", wheel_bore_mm="0")
    assert saved("delikli", pinion_bore_mm="") | {"bore_mm": [0, 42], "keyway": [False, True]} == \
        saved("delikli", pinion_bore_mm="")


MANUAL = {"pinion_material": "Elle gir", "pinion_root_strength_mpa": "420", "pinion_contact_strength_mpa": "700"}


@pytest.mark.parametrize("fields, item", [
    ({}, {}),
    ({"pinion_surface": "Sertleştirilmiş"}, {"hardened": True}),
    ({"pinion_surface": "Dökme demir", "pinion_e_gpa": "118"}, {"cast_iron": True, "e_gpa": 118}),
    ({"pinion_poisson": "0,28", "pinion_density_kg_m3": "7300", "pinion_e_gpa": "173"},
     {"poisson": 0.28, "density_kg_m3": 7300, "e_gpa": 173}),
])
def test_manual_material(fields, item):
    gear = saved(**MANUAL, **fields)
    assert gear["materials"] == [{"root_strength_mpa": 420, "contact_strength_mpa": 700} | item, gear["materials"][1]]
    m = parse_gear_input({"gear_pair": gear}).materials[0]
    surface = fields.get("pinion_surface")
    assert m.density == item.get("density_kg_m3", 7200 if surface == "Dökme demir" else 7850)
    assert m.size_class == {"Sertleştirilmiş": "hard", "Dökme demir": "cast"}.get(surface, "normal")
    # Boş alanın soluk yazısı, hesabın kullandığı değerdir
    hints = gfd.material_hints(surface)
    assert hints["density_kg_m3"] == ("7200" if surface == "Dökme demir" else "7850") and hints["poisson"] == "0,3"
    assert hints["e_gpa"] == ("" if surface == "Dökme demir" else "206")
    # Tablodaki malzeme seçilince elle girilenler yazılmaz
    assert saved(**MANUAL, **fields, )["materials"][0] != saved(**(MANUAL | fields | {"pinion_material": "St60"}))["materials"][0]


def test_factors_of_two_gears():
    assert saved(pinion_y_nt="1,1", wheel_y_nt="1,1")["factors"] == {"y_nt": 1.1}
    assert saved(pinion_y_nt="1,1", wheel_y_nt="1")["factors"] == {"y_nt": [1.1, 1]}
    assert saved(pinion_rz_um="3", wheel_rz_um="3,0")["lubrication"] == {"roughness_rz_um": 3}
    assert "factors" not in saved() and "lubrication" not in saved()


def test_hints_of_the_factors():
    form = form_from_data(example("duz"))
    hint = lambda name, **fields: gfd.factor_hint(name, form | fields)  # noqa: E731
    assert hint("kh_beta") == "1,25" and {hint(n) for n in ("y_nt", "z_nt", "z_w", "z_x", "z_l", "z_v", "z_r")} == {"1"}
    assert {hint(n) for n in ("kv", "kf_beta", "kh_alpha", "kf_alpha", "y_x", "z_bd")} == {"hesaplanır"}
    assert hint("z_l", viscosity_40_mm2s="100") == hint("z_v", viscosity_40_mm2s="100") == "hesaplanır"
    assert hint("z_r", pinion_rz_um="3") == "hesaplanır" and hint("z_r", viscosity_40_mm2s="100") == "1"


# ------------------------------------------------------------------ hata iletileri

ERRORS = [
    ({"wheel_y_nt": "", "pinion_y_nt": "1,1"},
     "YNT, çark boş. İki dişli için de girin ya da ikisini de boş bırakın."),
    ({"wheel_rz_um": "3"}, "Rz, pinyon boş. İki dişli için de girin ya da ikisini de boş bırakın."),
    ({"wheel_z_bd": "1"}, "ZB/ZD, pinyon boş."),
    ({"power_kw": ""}, "Güç boş"), ({"load": "Pinyondaki tork"}, "Pinyondaki tork boş"),
    ({"speed_rpm": None}, "Pinyonun devri n1 boş"), ({"z1": ""}, "Diş sayısı z1 boş"), ({"z2": ""}, "Diş sayısı z2 boş"),
    ({"module_mm": ""}, "Modül mn boş"), ({"width_mm": ""}, "Genişlik b boş"),
    ({"width": "Genişlik oranı ψ"}, "Genişlik oranı ψ boş"), ({"helix_angle_deg": ""}, "Helis açısı β boş"),
    ({"x1": ""}, "Profil kaydırma x1 boş"), ({"shift": "Eksen aralığı a"}, "Eksen aralığı a boş"),
    ({"ka": "Elle"}, "Uygulama faktörü KA boş"), ({"power_kw": "8o"}, "Güç: “8o” bir sayı değil"),
    ({"power_kw": "1.500,5"}, "hem nokta hem virgül"), ({"pinion_bore_mm": "8o"}, "Pinyon, göbek deliği: “8o” bir sayı değil"),
    ({"z1": "62", "z2": "20"}, "Pinyon küçük dişlidir, z1 ≤ z2 olmalı (girilen: z1 = 62, z2 = 20). İki değerin yerini"),
    ({"shift": "Eksen aralığı a", "center_distance_mm": "120", "module_auto": True},
     "Eksen aralığı a seçiliyken modülü program seçemez. “Modülü program seçsin”i kapatıp"),
    ({"pinion_material": None}, "Pinyon malzemesi seçilmedi. Listeden seçin."),
    ({"wheel_material": None}, "Çark malzemesi seçilmedi."), ({"quality": None}, "Kalite seçilmedi."),
    ({"driver": None}, "Tahrik seçilmedi."), ({"machine": None}, "İş makinesi seçilmedi."),
    (MANUAL | {"pinion_surface": "Dökme demir"},
     "Pinyon, elastiklik modülü E boş. Dökme demirde bu değer girilmelidir: kır dökme demirde yaklaşık 118"),
    (MANUAL | {"pinion_root_strength_mpa": ""}, "Pinyon, dip mukavemeti σFM boş"),
    ({"pinion_bore_mm": "10", "pinion_keyway": True},
     "Pinyonun 10 mm çaplı deliğine feder yuvası açılamaz: DIN 6885 tablosu 12 < d ≤ 50 mm içindir. Çapı değiştirin ya da feder "
     "yuvasını kapatın."),
]


@pytest.mark.parametrize("fields, message", ERRORS, ids=[m[:28] for _, m in ERRORS])
def test_messages_use_the_names_in_the_form(fields, message):
    with pytest.raises(InputError) as info:
        saved(**fields)
    text = str(info.value)
    assert message in text
    for word in ("true", "false", "auto", "[", "gear_pair", "_mm", "YAML"):
        assert word not in text


# ------------------------------------------------------------------ dosya → form

@pytest.mark.parametrize("fields", [{"power_kw": 0}, {"teeth": [62, 20]}, {"module_mm": 900}, {"helix_angle_deg": 70},
                                    {"quality": None}, {"materials": None}, {"power_kw": None}, {"bore_mm": -4}])
def test_unsuitable_values_reach_the_form(fields):
    """Hesap kabul etmese de okunabilen değerler gelir; kullanıcı formda düzeltir."""
    data = changed(example("duz"), **fields)
    with pytest.raises(InputError):
        parse_gear_input(data)
    form = form_from_data(data)
    assert form["speed_rpm"] == 1460
    if "teeth" in fields:
        assert (form["z1"], form["z2"]) == (62, 20)
    if "bore_mm" in fields:
        assert form["pinion_bore_mm"] == -4


@pytest.mark.parametrize("fields", [
    {"torque_nm": 5}, {"yeni": 1}, {"materials": ["Yok", "GG-25"]}, {"teeth": [1, 2, 3]}, {"teeth": 5}, {"quality": 7.5},
    {"power_kw": "beş"}, {"module_mm": [1]}, {"reversing": "evet"}, {"keyway": [1, 0]}, {"pinion_shift": 0.2},
    {"center_distance_mm": 120, "profile_shift": [0, 0]}, {"pinion_hand": "sağ"}, {"factors": {"yok": 1}},
    {"application_factor": 1.2}, {"materials": [{"root_strength_mpa": 1, "contact_strength_mpa": 1, "hardened": True,
                                                 "cast_iron": True, "e_gpa": 100}, "GG-25"]},
])
def test_file_that_does_not_fit_the_form(fields):
    """Ayrıştırıcının iletisi gösterilir."""
    data = changed(example("duz"), **fields)
    with pytest.raises(InputError) as expected:
        parse_gear_input(data)
    with pytest.raises(InputError) as got:
        form_from_data(data)
    assert str(got.value) == str(expected.value)


@pytest.mark.parametrize("data", [None, 5, [], {}, {"gear_pair": []}, {"power_kw": 5}])
def test_not_a_gear_design(data):
    with pytest.raises(InputError):
        form_from_data(data)


def test_design_of_the_other_page():
    shaft = yaml.safe_load((EXAMPLES.parent / "tasarim_cad.yaml").read_text(encoding="utf-8"))
    with pytest.raises(InputError) as info:
        form_from_data(shaft)
    assert str(info.value) == "Bu bir mil tasarımı; Mil sayfasında açın."
    with pytest.raises(InputError) as info:
        fd.form_from_data(example("duz"))
    assert str(info.value) == "Bu bir dişli tasarımı; Dişli çifti sayfasında açın."


def test_notices_speak_the_language_of_the_form():
    """Uyarılar sekmesinde dosyadaki alan adları görünmez."""
    texts = [n.text for name in ALL for r in design_pair(parse_gear_input(case(name))).candidates for n in r.notices]
    for fields in ({"reversing": True, "safety": {"root": 1.4}}, {"speed_rpm": 20000, "power_kw": 100}):
        texts += [n.text for n in design_pair(parse_gear_input(changed(example("duz"), **fields))).result.notices]
    raw = [t for t in texts if ":" in t and "true" in t or "factors." in t]
    assert raw
    for text in map(gfd.form_words, texts):
        assert "true" not in text and "factors." not in text and "gear_pair" not in text and "_deg" not in text

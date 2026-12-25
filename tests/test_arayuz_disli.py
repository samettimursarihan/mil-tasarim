"""Dişli çifti sayfası: sonuçlar, form, dosyalar, hatalar."""
import re

import pytest
import yaml

from tests.arayuz_ornekleri import (
    GEAR,
    GEAR_PLOTS,
    choose,
    downloads,  # noqa: F401
    fake_files,  # noqa: F401
    file_names,
    metrics,
    ok,
    press,
    put,
    quick,  # noqa: F401
    shown,
    start,
    tabs,
    texts,
    upload,
    verdict,
    widget,
)
from tests.disli_ornekleri import case, changed, example

NAMES = ("Modül mn [mm]", "Eksen aralığı a [mm]", "En düşük SF", "En düşük SH", "Uyarı sayısı")
MAKE = ("disli_make_both", "disli_make_pdf", "disli_make_step")


def dump(data):
    return yaml.safe_dump(data, allow_unicode=True).encode("utf-8")


@pytest.fixture
def at(quick, downloads):  # noqa: F811
    return start(GEAR)


def check(at, status, values, gears, notes):
    assert verdict(at) == status and tuple(metrics(at)) == NAMES
    assert tuple(metrics(at).values()) == values
    assert [c.value for c in at.main.caption][:3] == [*gears, notes]


# ------------------------------------------------------------------ beklenen değerler

@pytest.mark.parametrize("name, values, gears, notes", [
    ("delikli", ("2,5", "125,000", "1,938", "1,556", "0"), ("Pinyon", "Pinyon"), "ayrıca 1 not"),
    ("duz", ("3", "121,500", "2,570", "1,230", "0"), ("Pinyon", "Pinyon"), "ayrıca 0 not"),
    ("helis", ("4", "160,000", "3,668", "1,591", "0"), ("Çark", "Çark"), "ayrıca 0 not"),
    ("modul", ("4", "198,000", "4,079", "1,584", "0"), ("Pinyon", "Pinyon"), "ayrıca 0 not")])
def test_examples(at, downloads, name, values, gears, notes):  # noqa: F811
    if name != "delikli":
        choose(at, name)
    assert at.selectbox(key="disli_example").value == name and at.title[0].value == "Dişli çifti"
    check(at, "UYGUN", values, (f"{gears[0]}; en az {'2' if name == 'modul' else '1,4'}", f"{gears[1]}; en az 1,2"), notes)
    assert yaml.safe_load(downloads[f"{name}.yaml"]) == example(name)
    assert [i.proto.imgs[0].caption for i in at.image] == list(GEAR_PLOTS)
    expected = ["Özet", "Çizimler", "Hesap adımları", "Uyarılar"]
    if name == "modul":
        expected.insert(2, "Modül seçimi")
        assert len(next(d.value for d in at.dataframe if "Durum" in d.value.columns)) == 7
    assert tabs(at) == expected
    assert not at.error


def test_interference_and_failure(at):
    put(at, z1="21")
    check(at, "UYGUN", ("2,5", "125,000", "3,233", "1,619", "1"), ("Pinyon; en az 1,4", "Pinyon; en az 1,2"), "ayrıca 1 not")
    assert any("girişim" in w.value for w in at.warning)
    put(at, z1="19", power_kw="20")
    check(at, "YETERSİZ", ("2,5", "125,000", "1,123", "1,184", "0"), ("Pinyon; en az 1,4", "Pinyon; en az 1,2"), "ayrıca 1 not")
    reasons = next(m.value for m in at.markdown if m.value.startswith("**YETERSİZ gerekçeleri**"))
    assert reasons.count("\n- ") == 3


def test_summary_and_steps(at):
    text = "\n".join(texts(at))
    assert "Ftw = 2979,3 N, Fr = 1183,0 N, Fa = 638,6 N" in text and "**Gerekli modül:** dibe göre" in text
    table = at.dataframe[0].value
    assert list(table.columns) == ["Büyüklük", "Pinyon", "Çark"] and "Kütle [kg]" in set(table["Büyüklük"])
    titles = [e.label for e in at.main.expander]
    assert titles[0].startswith("1\\. ") and titles[-1] == "Varsayımlar" and len(titles) == len(at.code) + 1 >= 7


@pytest.mark.parametrize("fields", [{}, {"reversing": True, "safety": {"root": 1.4}}, {"speed_rpm": 9000, "power_kw": 70}])
def test_texts_do_not_show_the_file_format(at, fields):
    upload(at, dump(changed(example("duz"), **fields)))
    everything = "\n".join([*texts(at), *(c.value for c in at.code), *(w.label for w in (*at.text_input, *at.selectbox))])
    for word in ("true", "false", "factors.", "gear_pair", "YAML", "safety."):
        assert word not in everything
    assert not re.search(r"\d\.\d", everything.replace("(7,5 = 7.5)", ""))      # ondalık virgül


# ------------------------------------------------------------------ form

def test_hidden_fields_keep_their_text(at, downloads):  # noqa: F811
    choose(at, "duz")
    put(at, load="Pinyondaki tork", torque_nm="98,1")
    assert not shown(at, "power_kw")
    put(at, load="Güç")
    assert widget(at, "power_kw").value == "15" and not shown(at, "torque_nm")
    put(at, load="Pinyondaki tork")
    assert widget(at, "torque_nm").value == "98,1"
    saved = yaml.safe_load(downloads["duz.yaml"])["gear_pair"]
    assert saved["torque_nm"] == 98.1 and "power_kw" not in saved
    put(at, ka="Elle", application_factor="1,5")
    assert not shown(at, "driver")
    put(at, ka="Tablodan")
    assert widget(at, "driver").value == example("duz")["gear_pair"]["application"]["driver"]
    put(at, ka="Elle")
    assert widget(at, "application_factor").value == "1,5"


def test_hand_is_asked_only_on_a_helical_gear(at, downloads):  # noqa: F811
    put(at, pinion_hand="Sol")
    assert yaml.safe_load(downloads["delikli.yaml"])["gear_pair"]["pinion_hand"] == "left"
    put(at, helix_angle_deg="0")
    assert not shown(at, "pinion_hand")
    put(at, helix_angle_deg="12")
    assert widget(at, "pinion_hand").value == "Sol"


def test_keyway_follows_the_bore(at, downloads):  # noqa: F811
    assert widget(at, "pinion_keyway").value is True
    put(at, pinion_bore_mm="")
    assert not shown(at, "pinion_keyway")
    closed = next(t for t in at.toggle if "pinion_keyway_off" in t.key)
    assert closed.disabled and closed.value is False
    saved = yaml.safe_load(downloads["delikli.yaml"])["gear_pair"]
    assert saved["bore_mm"] == [0, 42] and saved["keyway"] == [False, True]
    put(at, pinion_bore_mm="28")
    assert widget(at, "pinion_keyway").value is True and widget(at, "wheel_keyway").value is True
    assert yaml.safe_load(downloads["delikli.yaml"]) == example("delikli")


def test_manual_material(at, downloads):  # noqa: F811
    put(at, pinion_material="Elle gir")
    assert "Pinyon, dip mukavemeti σFM boş" in at.error[0].value
    assert widget(at, "pinion_e_gpa").placeholder == "206" and widget(at, "pinion_density_kg_m3").placeholder == "7850"
    put(at, pinion_root_strength_mpa="420", pinion_contact_strength_mpa="1300", pinion_surface="Dökme demir")
    assert widget(at, "pinion_density_kg_m3").placeholder == "7200" and widget(at, "pinion_e_gpa").placeholder == ""
    assert "Pinyon, elastiklik modülü E boş. Dökme demirde" in at.error[0].value and not at.metric
    put(at, pinion_e_gpa="173")
    material = yaml.safe_load(downloads["delikli.yaml"])["gear_pair"]["materials"][0]
    assert material == {"root_strength_mpa": 420, "contact_strength_mpa": 1300, "e_gpa": 173, "cast_iron": True}
    put(at, pinion_material="16MnCr5")
    assert not shown(at, "pinion_e_gpa") and yaml.safe_load(downloads["delikli.yaml"]) == example("delikli")
    put(at, pinion_material="Elle gir")
    assert (widget(at, "pinion_e_gpa").value, widget(at, "pinion_surface").value) == ("173", "Dökme demir")


def test_root_safety_when_loaded_both_ways(at):
    assert widget(at, "root_safety").placeholder == "1,4"
    put(at, reversing=True)
    assert widget(at, "root_safety").placeholder == "2" and "Pinyon; en az 2" in [c.value for c in at.main.caption]
    put(at, root_safety="1,4")
    assert "Pinyon; en az 1,4" in [c.value for c in at.main.caption]
    put(at, reversing=False)
    put(at, reversing=True)
    assert widget(at, "root_safety").value == "1,4" and "Pinyon; en az 1,4" in [c.value for c in at.main.caption]


def test_placeholders(at):
    choose(at, "duz")
    hints = {f: widget(at, f).placeholder for f in ("flank_safety", "viscosity_40_mm2s", "pinion_rz_um", "pinion_bore_mm",
                                                    "kv", "kh_beta", "z_l", "wheel_y_nt")}
    assert hints == {"flank_safety": "1,2", "viscosity_40_mm2s": "girilmedi", "pinion_rz_um": "girilmedi",
                     "pinion_bore_mm": "deliksiz", "kv": "hesaplanır", "kh_beta": "1,25", "z_l": "1", "wheel_y_nt": "1"}
    put(at, shift="Eksen aralığı a", center_distance_mm="121,5")
    assert widget(at, "pinion_shift").placeholder == "program böler" and not at.error


def test_grouped_number_is_told(at):
    put(at, speed_rpm="1.440")
    assert any("“1.440”, 1,44 olarak okundu" in m.value for m in at.markdown)


# ------------------------------------------------------------------ dosyalar

def test_files(at, fake_files, downloads):  # noqa: F811
    press(at, "disli_make_both")
    assert "delikli_disli.step" in downloads and "delikli_rapor.pdf" in downloads
    assert fake_files["data"] == [example("delikli")] and fake_files["pdf_models"][0].masses == (0.360933, 8.18793)
    captions = [c.value for c in at.caption]
    assert "Pinyon 0,3609 kg, çark 8,1879 kg" in captions and not any(c.startswith("Bu PDF'te") for c in captions)
    put(at, power_kw="10")
    assert any(i.value.startswith("Girdi değişti;") for i in at.info) and file_names(at, GEAR) == ["delikli_sehim.png"]
    press(at, "disli_make_pdf")
    assert not any(i.value.startswith("Girdi değişti;") for i in at.info) and fake_files["pdf_models"][-1] is None
    assert any(c.value.startswith("Bu PDF'te STEP modelinin hacim ve kütlesi yok.") for c in at.caption)
    assert file_names(at, GEAR) == ["delikli_rapor.pdf", "delikli_sehim.png"]


def test_model_warning_is_counted(at, fake_files):  # noqa: F811
    fake_files["warnings"] = ("Girişim var; modelde dişler birbirinin içine girer.",)
    put(at, z1="21")
    assert metrics(at)["Uyarı sayısı"] == "1"
    press(at, "disli_make_step")
    assert metrics(at)["Uyarı sayısı"] == "2"
    assert any("modelde dişler birbirinin içine girer" in w.value for w in at.warning)


def test_step_is_off_without_cadquery(at, monkeypatch):
    monkeypatch.setattr("shaft_sizing.step_worker.cadquery_available", lambda: False)
    ok(at.run())
    assert [at.button(key=k).disabled for k in MAKE] == [True, False, True]
    assert any("cadquery kurulu değil" in c.value for c in at.caption)


@pytest.mark.parametrize("data, reason", [
    (case("D14"), "hiçbir modül yetmediği için STEP modeli üretilemez"),
    (case("G3"), "pinyon deliği ya da feder yuvası diş dibine ulaşıyor (sR ≤ 0)"),
    (changed(example("duz"), module_mm=2, teeth=[20, 40], bore_mm=[28.2, 0], keyway=[True, False]), "(yuvanın köşesinde)")],
    ids=["modül yok", "delik", "yuva"])
def test_step_is_off_when_it_cannot_be_built(at, fake_files, downloads, data, reason):  # noqa: F811
    upload(at, dump(data))
    assert [at.button(key=k).disabled for k in MAKE] == [True, False, True]
    assert any(reason in c.value for c in at.caption)
    press(at, "disli_make_pdf")
    assert "girdi_rapor.pdf" in downloads and not fake_files["data"]


def test_no_module_is_enough(at):
    upload(at, dump(case("D14")))
    assert verdict(at) == "YETERSİZ" and set(metrics(at).values()) == {"–"} and tuple(metrics(at)) == NAMES
    assert any(m.value == "**Serideki hiçbir modül yetmiyor.**" for m in at.markdown)
    assert "Modül seçimi" in tabs(at) and len(at.dataframe) == 1 and len(at.dataframe[0].value) == 18 and not at.image
    assert at.button(key="disli_send").disabled


# ------------------------------------------------------------------ hatalar ve dosya açma

def test_input_error_removes_the_old_result(at, fake_files):  # noqa: F811
    press(at, "disli_make_both")
    put(at, power_kw="8o")
    assert [e.value for e in at.error] == ["Girdi hatası: Güç: “8o” bir sayı değil. Birim ya da "
                                          "boşluk eklemeden yalnız sayı yazın (ör. 7,5)."]
    assert not at.metric and not at.image and not at.get("download_button") and not file_names(at, GEAR)
    put(at, power_kw="11")
    assert verdict(at) == "UYGUN"


@pytest.mark.parametrize("fields, message", [
    ({"z1": "90"}, "Pinyon küçük dişlidir"), ({"module_auto": True}, "Eksen aralığı a seçiliyken modülü program seçemez"),
    ({"wheel_y_nt": "1,1"}, "YNT, pinyon boş. İki dişli için de girin"), ({"center_distance_mm": "300"}, "Girdi hatası: ")])
def test_messages(at, fields, message):
    put(at, **fields)
    assert len(at.error) == 1 and message in at.error[0].value and not at.metric


def test_save_and_open_again(at, downloads):  # noqa: F811
    put(at, pinion_hand="Sol", root_safety="1,4", pinion_rz_um="3", wheel_rz_um="6", project="Deneme: 1. kademe")
    raw, before = downloads["delikli.yaml"], (metrics(at), [c.value for c in at.code])
    assert raw.decode("utf-8").startswith("# Dişli çifti girdisi – arayüzden kaydedildi\n")
    choose(at, "duz")
    upload(at, raw, "Kayıt 1.yaml")
    assert (metrics(at), [c.value for c in at.code]) == before and downloads["Kayıt_1.yaml"] == raw
    assert widget(at, "project").value == "Deneme: 1. kademe" and at.selectbox(key="disli_example").value is None


def test_unreadable_file(at):
    upload(at, b"gear_pair: [5")
    assert at.error[0].value.startswith("Tasarım dosyası açılamadı. ") and "YAML" not in at.error[0].value and not at.metric
    put(at, power_kw="12")
    assert not at.error and verdict(at)


def test_real_plots():
    """Çizimler gerçekten üretilip sayfada gösterilir."""
    at = start(GEAR)
    assert [i.proto.imgs[0].caption for i in at.image] == list(GEAR_PLOTS)
    assert file_names(at, GEAR) == ["delikli_cift.png", "delikli_dis_dibi.png", "delikli_kavrama.png"]

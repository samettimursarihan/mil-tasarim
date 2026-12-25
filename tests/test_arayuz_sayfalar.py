"""Sayfalar arasında geçiş, sonucun mile aktarılması ve geri alınması."""
from pathlib import Path

import pytest
import yaml

from tests.arayuz_ornekleri import (
    GEAR,
    SHAFT,
    choose,
    downloads,  # noqa: F401
    fake_files,  # noqa: F401
    file_names,
    go,
    metrics,
    ok,
    press,
    put,
    quick,  # noqa: F401
    start,
    texts,
    upload,
    verdict,
    widget,
)
from tests.disli_ornekleri import EXAMPLES, example
from ui.ortak import edited_rows

SHAFT_FILE = (EXAMPLES.parent / "tasarim_cad.yaml").read_bytes()
UNDO = "undo_transfer"


def send(at, gear="Pinyon", slot="1. eleman"):
    at.selectbox(key="disli_transfer_gear").set_value(gear)
    at.selectbox(key="disli_transfer_slot").set_value(slot)
    ok(at.run())
    return press(at, "disli_send")


def shaft_metrics(at):
    m = metrics(at)
    return m["d_min (1. aşama)"], m["En düşük S_yorulma"], m["Rulmanlar (A / B)"], verdict(at)


def notes(at):
    return [i.value for i in at.info if "elemana yazıldı" in i.value]


def has_undo(at):
    return any(b.key == UNDO for b in at.button)


# ------------------------------------------------------------------ geçiş

def test_shaft_page_keeps_everything(quick):  # noqa: F811
    at = start()
    key = f"steps_{at.session_state['rev']}"
    at.session_state[key] = {"edited_rows": {1: {"diameter_mm": "31,5"}}, "deleted_rows": [],
                             "added_rows": [{"start_mm": "290", "end_mm": "300", "diameter_mm": "20"}]}
    ok(at.run())
    put(at, SHAFT, locating="B", project="Mil 7", power_kw="8o")
    assert at.error
    revision = at.session_state["rev"]
    go(go(at, GEAR), SHAFT)
    assert at.title[0].value == "Mil boyutlandırma" and at.session_state["rev"] > revision
    assert [widget(at, f, SHAFT).value for f in ("locating", "project", "power_kw")] == ["B", "Mil 7", "8o"]
    rows = next(d.value for d in at.data_editor if d.key.startswith("steps_")).values.tolist()
    assert rows[1][2] == "31,5" and rows[-1] == ["290", "300", "20"] and len(rows) == 6
    assert "“8o” bir sayı değil" in at.error[0].value


def test_gear_page_keeps_everything(quick):  # noqa: F811
    at = start(GEAR)
    put(at, pinion_hand="Sol", ka="Elle", application_factor="1,3", module_auto=False, author="Ad")
    at.selectbox(key="disli_transfer_gear").set_value("Çark")
    at.selectbox(key="disli_transfer_slot").set_value("2. eleman")
    ok(at.run())
    put(at, power_kw="8o")
    go(go(at, SHAFT), GEAR)
    assert [widget(at, f).value for f in ("pinion_hand", "application_factor", "author", "power_kw")] == ["Sol", "1,3", "Ad", "8o"]
    put(at, ka="Tablodan")
    assert widget(at, "driver").value == "elektrik motoru"            # gizliyken de saklandı
    put(at, power_kw="11")
    assert at.selectbox(key="disli_transfer_gear").value == "Çark" and at.selectbox(key="disli_transfer_slot").value == "2. eleman"


def test_text_typed_just_before_leaving(quick):  # noqa: F811
    """Alandan çıkış ve sayfa değişimi aynı çalıştırmada olsa da yazılan durur."""
    at = start()
    widget(at, "power_kw", SHAFT).set_value("7,5")
    go(at, GEAR)
    widget(at, "speed_rpm").set_value("1500")
    go(at, SHAFT)
    assert widget(at, "power_kw", SHAFT).value == "7,5"
    widget(at, "element2", SHAFT).set_value("Kasnak")
    go(at, GEAR)
    assert widget(at, "speed_rpm").value == "1500"
    go(at, SHAFT)
    assert widget(at, "element2", SHAFT).value == "Kasnak" and any("Kasnak x [mm]" == w.label for w in at.text_input)


def test_results_and_files_stay(quick, fake_files, downloads):  # noqa: F811
    at = start()
    press(at, "make_both")
    go(at, GEAR)
    press(at, "disli_make_both")
    before = file_names(at, SHAFT), file_names(at, GEAR)
    assert before == (["tasarim_cad_mil.step", "tasarim_cad_rapor.pdf", "tasarim_cad_sehim.png"],
                      ["delikli_disli.step", "delikli_rapor.pdf", "delikli_sehim.png"])
    for page, prefix in ((SHAFT, ""), (GEAR, "disli_"), (SHAFT, "")):
        go(at, page)
        assert len(at.get("download_button")) == 3
        assert at.session_state[f"{prefix}files"].keys() == {"step", "pdf"} and not any("Girdi değişti" in i.value for i in at.info)
    assert quick == ["mil", "disli"] and (file_names(at, SHAFT), file_names(at, GEAR)) == before
    # Bir sayfanın girdisi değişince yalnız onun dosyaları silinir
    put(at, SHAFT, power_kw="6")
    assert file_names(at, SHAFT) == ["tasarim_cad_sehim.png"] and file_names(at, GEAR) == before[1]
    go(at, GEAR)
    assert len(at.get("download_button")) == 3
    put(at, power_kw="8o")
    assert file_names(at, GEAR) == [] and file_names(at, SHAFT) == ["tasarim_cad_sehim.png"]
    folder = Path(at.session_state["tmp"].name)
    assert folder.is_dir() and {p.name for p in folder.iterdir()} <= {"mil", "disli"}


@pytest.mark.parametrize("page, other, raw, message", [
    (SHAFT, GEAR, (EXAMPLES / "duz.yaml").read_bytes(), "Bu bir dişli tasarımı; Dişli çifti sayfasında açın."),
    (GEAR, SHAFT, SHAFT_FILE, "Bu bir mil tasarımı; Mil sayfasında açın.")])
def test_design_of_the_other_page(quick, page, other, raw, message):  # noqa: F811
    at = start(page)
    prefix = "disli_" if page == GEAR else ""
    upload(at, raw)
    assert at.error[0].value == f"Tasarım dosyası açılamadı. {message}" and "python" not in " ".join(texts(at))
    revision = at.session_state[f"{prefix}upload_rev"]
    go(go(at, other), page)
    assert not at.error and verdict(at) == "UYGUN"                    # dönüşte eski hata yok, kutu boş
    assert at.session_state[f"{prefix}upload_rev"] > revision and at.file_uploader[0].value is None
    go(at, other)
    assert upload(at, raw) and not at.error


def test_example_choice_stays(quick):  # noqa: F811
    at = start()
    choose(at, "ara_mil", SHAFT)
    choose(go(at, GEAR), "helis")
    go(at, SHAFT)
    assert at.selectbox(key="example").value == "ara_mil"
    assert go(at, GEAR).selectbox(key="disli_example").value == "helis" and metrics(at)["Modül mn [mm]"] == "4"
    upload(at, (EXAMPLES / "duz.yaml").read_bytes())
    assert go(go(at, SHAFT), GEAR).selectbox(key="disli_example").value is None


def test_table_edits_are_applied_as_the_browser_reports_them():
    """Tablo değişip aynı anda sayfa değişirse satırlar, tarayıcının bildirdiği değişikliklerden kurulur."""
    rows = [{"x": 1.0, "ad": "a"}, {"x": 2.0, "ad": "b"}, {"x": 3.0, "ad": "c"}]
    edits = {"edited_rows": {"1": {"x": "2,5"}, 2: {"ad": None}}, "deleted_rows": [0], "added_rows": [{"x": "9"}]}
    assert edited_rows(rows, edits) == [{"x": "2,5", "ad": "b"}, {"x": 3.0, "ad": None}, {"x": "9"}]
    assert rows[1]["x"] == 2.0


# ------------------------------------------------------------------ aktarma

WHEEL = ("Çark 2. elemana yazıldı: yuvarlanma dairesi çapı 201,0309 mm, kavrama açısı 21,2188°, helis açısı 12,0978° (Sol), "
         "kütle 8,188 kg; güç girişi 2. eleman. Milin gücü 5 → 11 kW, devri 1000 → 350,7692 d/dk oldu. Elemanın yeri, kavrama "
         "yeri, dönüş yönü ve bağlantısı değişmedi, denetleyin. KA aktarılmaz; mil hesabı anma torkuyla yapılır.")


def test_wheel_to_the_second_element(quick):  # noqa: F811
    at = start()
    assert shaft_metrics(at) == ("16,54 mm", "6,295", "6005 / 6005", "UYGUN") and not has_undo(at)
    before = widget(at, "pitch_diameter_mm", SHAFT).value
    send(go(at, GEAR), "Çark", "2. eleman")
    assert at.title[0].value == "Mil boyutlandırma" and notes(at) == [WHEEL]
    assert shaft_metrics(at) == ("31,93 mm", "0,542", "yok / 6305", "YETERSİZ")
    fields = {"element1": "Dişli", "element2": "Dişli", "power_input": "2. eleman", "hand_2": "Sol", "coupling_mass_kg": "8,188",
              "pitch_diameter_mm": before, "power_kw": "11", "speed_rpm": "350,7692", "pitch_diameter_mm_2": "201,0309"}
    assert {f: widget(at, f, SHAFT).value for f in fields} == fields
    press(at, UNDO)
    assert shaft_metrics(at) == ("16,54 mm", "6,295", "6005 / 6005", "UYGUN") and not notes(at) and not has_undo(at)
    assert widget(at, "element2", SHAFT).value == "Kaplin"


def test_pinion_from_a_fresh_session(quick):  # noqa: F811
    """Doğrudan dişli sayfasından girilince aktarma varsayılan mil örneği üzerine yapılır."""
    at = send(start(GEAR))
    assert shaft_metrics(at) == ("22,95 mm", "1,940", "yok / 6305", "YETERSİZ")
    fields = {"element1": "Dişli", "power_input": "2. eleman", "hand": "Sağ", "gear_mass_kg": "0,3609", "element2": "Kaplin"}
    assert {f: widget(at, f, SHAFT).value for f in fields} == fields and len(notes(at)) == 1


def test_countershaft(quick):  # noqa: F811
    at = send(start(GEAR), "Çark", "1. eleman")
    assert widget(at, "power_input", SHAFT).value == "1. eleman"
    choose(go(at, GEAR), "duz")
    send(at, "Pinyon", "2. eleman")
    assert [widget(at, f, SHAFT).value for f in ("power_input", "power_kw", "speed_rpm")] == ["1. eleman", "15", "1460"]
    assert "11 → 15 kW" in notes(at)[0] and "350,7692 → 1460 d/dk" in notes(at)[0]
    press(at, UNDO)                                                   # yalnız son aktarma geri alınır
    assert widget(at, "power_kw", SHAFT).value == "11" and widget(at, "element1", SHAFT).value == "Dişli"


def test_transfer_starts_from_the_last_typed_form(quick):  # noqa: F811
    at = start()
    put(at, SHAFT, project="Benim milim", coupling_x_mm="250", power_kw="8o")
    send(go(at, GEAR))
    assert widget(at, "project", SHAFT).value == "Benim milim" and widget(at, "coupling_x_mm", SHAFT).value == "250"
    assert "Milin gücü 11 kW, devri 1000 → 1440 d/dk oldu" in notes(at)[0]
    press(at, UNDO)
    assert widget(at, "power_kw", SHAFT).value == "8o" and widget(at, "coupling_x_mm", SHAFT).value == "250"


def edit(at):
    put(at, SHAFT, life_hours="10000")


@pytest.mark.parametrize("change", [edit, lambda at: choose(at, "ara_mil", SHAFT), lambda at: upload(at, SHAFT_FILE)],
                         ids=["alan", "örnek", "dosya"])
def test_note_goes_away_with_the_first_change(quick, change):  # noqa: F811
    at = send(start(GEAR))
    go(go(at, GEAR), SHAFT)                                           # sayfa değiştirmek düzenleme değildir
    assert notes(at) and has_undo(at)
    change(at)
    assert not notes(at) and not has_undo(at)


def test_note_is_shown_with_an_input_error(quick):  # noqa: F811
    at = start()
    put(at, SHAFT, bearing_b_mm="")
    send(go(at, GEAR))
    assert at.error and notes(at) and has_undo(at)
    press(at, UNDO)
    assert at.error and not notes(at) and widget(at, "power_kw", SHAFT).value == "5"


def test_gear_page_is_not_changed_by_the_transfer(quick, downloads):  # noqa: F811
    at = start(GEAR)
    put(at, power_kw="12")
    send(at)
    go(at, GEAR)
    assert widget(at, "power_kw").value == "12" and yaml.safe_load(downloads["delikli.yaml"])["gear_pair"]["power_kw"] == 12
    assert example("delikli")["gear_pair"]["power_kw"] == 11

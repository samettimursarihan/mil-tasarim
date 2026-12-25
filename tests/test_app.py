"""Arayüz testleri (streamlit AppTest)."""
import base64
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

pytest.importorskip("streamlit")

from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from shaft_sizing import pipeline, step_worker  # noqa: E402
from shaft_sizing.cad_model import CadError, ModelResult  # noqa: E402
from tests.test_selection import EXAMPLES  # noqa: E402

APP = EXAMPLES.parent / "app.py"
AUTHOR = "Samet Timur Sarıhan"
REL = 1e-3


@pytest.fixture
def downloads(monkeypatch):
    """İndirme düğmelerine verilen baytlar: dosya adı → içerik."""
    files = {}
    original = MemoryMediaFileStorage.load_and_get_id

    def record(self, data, mimetype, kind, filename=None, *args, **kwargs):
        if filename:
            files[filename] = data
        return original(self, data, mimetype, kind, filename, *args, **kwargs)

    monkeypatch.setattr(MemoryMediaFileStorage, "load_and_get_id", record)
    return files


@pytest.fixture
def at(downloads):
    app = AppTest.from_file(str(APP), default_timeout=90).run()
    assert not app.exception
    return app


@pytest.fixture
def fake_step(monkeypatch):
    """cadquery gerektirmeyen STEP üretimi."""
    def generate(data, path, timeout=None):
        path = Path(path)
        path.write_bytes(b"ISO-10303-21;\n")
        return ModelResult(path, 191154e-9, 1.5006, 7850.0, ())
    monkeypatch.setattr(step_worker, "cadquery_available", lambda: True)
    monkeypatch.setattr(step_worker, "generate_step", generate)


def example(name="tasarim_cad"):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def widget(items, field):
    return next(w for w in items if w.key.rsplit("_", 1)[0] == field)


def edit_table(at, field, edited=None, added=()):
    key = widget(at.data_editor, field).key
    at.session_state[key] = {"edited_rows": edited or {}, "added_rows": list(added), "deleted_rows": []}
    return at.run()


def upload(at, raw, name="girdi.yaml"):
    if isinstance(raw, dict):
        raw = yaml.safe_dump(raw, allow_unicode=True).encode("utf-8")
    at.file_uploader[0].set_value((name, raw, "application/yaml"))
    return at.run()


def analysis(at):
    return at.session_state["result"]["analysis"]


def verdict(at):
    return [m.value for m in (*at.success, *at.error, *at.warning) if "GENEL SONUÇ" in m.value]


def keys(items):
    return {i.key for i in items}


def snapshot(at):
    """Ekrandaki sonuçların tamamı."""
    return ([(m.label, m.value) for m in at.metric], [c.value for c in at.code],
            [d.value.to_csv() for d in at.dataframe if d.editing_mode == "read_only"], verdict(at))


def assert_only_error(at, *fragments):
    """Hata varken eski sonuç, grafik ya da indirme düğmesi kalmamalı."""
    assert not at.exception
    assert len(at.error) == 1
    for f in fragments:
        assert f in at.error[0].value, at.error[0].value
    assert "Traceback" not in at.error[0].value
    assert not verdict(at) and not at.metric and not at.download_button and not at.code and not at.button
    assert not at.get("imgs") and not at.image


# ------------------------------------------------------------------ istenen senaryolar

def test_opening(at):
    a = analysis(at)
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    assert a.res.min_diameter * 1e3 == pytest.approx(16.54, rel=REL)
    assert [b.selected.name for b in a.sres.bearings] == ["6005", "6005"]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["d_min (1. aşama)"] == "16,54 mm"
    assert metrics["Rulmanlar (A / B)"] == "6005 / 6005"
    assert metrics["Uyarı sayısı"] == "1"
    lowest = min(s.governing.stress.safety_fatigue for s in a.fres.sections if s.governing.moment)
    assert float(metrics["En düşük S_yorulma"].replace(",", ".")) == pytest.approx(lowest, rel=REL)
    assert len(at.image) == 3
    assert widget(at.text_input, "author").value == AUTHOR


def test_power_10_kw(at):
    widget(at.text_input, "power_kw").set_value("10")
    at.run()
    a = analysis(at)
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    assert a.res.min_diameter * 1e3 == pytest.approx(20.84, rel=REL)
    at_100 = next(s for s in a.fres.sections if s.section.x == pytest.approx(0.1))
    assert at_100.governing.stress.safety_fatigue == pytest.approx(3.091, rel=REL)
    for b in a.sres.bearings:
        assert b.selected.name == "6005" and b.life_hours == pytest.approx(26763, rel=REL)
    assert [k.length * 1e3 for k in a.sres.keys] == pytest.approx([36, 45], rel=REL)


def test_last_step_30_mm_cannot_be_mounted(at):
    edit_table(at, "steps", {4: {"diameter_mm": 30.0}})
    assert verdict(at) == ["### GENEL SONUÇ: YETERSİZ"]
    parts = next(d.value for d in at.dataframe if "Parça" in d.value.columns)
    row = parts[parts["Konum"] == "Yatak B"].iloc[0]
    assert row["Montaj"] == "monte edilemez" and row["Durum"] == "YETERSİZ"
    assert set(parts[parts["Konum"] != "Yatak B"]["Durum"]) == {"UYGUN"}
    assert any("Yatak B: monte edilemez" in m.value for m in at.markdown)
    lines = [ln.strip() for c in at.code for ln in c.value.splitlines()]
    assert lines.count("Seçim sonucu: UYGUN; montaj: YETERSİZ") == 1


def test_design_file_labels(at):
    assert at.file_uploader[0].label == "Kayıtlı tasarımı aç (.yaml)"
    assert at.download_button(key="get_yaml").label == "Tasarımı kaydet"
    upload(at, b"power_kw: [5")
    assert_only_error(at, "Tasarım dosyası okunamadı, biçim hatası var")
    shown = [e.value for group in (at.error, at.caption, at.info, at.warning, at.markdown) for e in group]
    shown += [w.label for group in (at.file_uploader, at.selectbox, at.toggle) for w in group]
    assert not any("YAML" in s for s in shown)


def test_zero_power_shows_turkish_error_and_recovers(at):
    widget(at.text_input, "power_kw").set_value("0")
    at.run()
    assert_only_error(at, "Güç", "sıfırdan büyük olmalı")
    widget(at.text_input, "power_kw").set_value("5")
    at.run()
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]


def test_yaml_download_and_upload_round_trip(at, downloads):
    widget(at.text_input, "power_kw").set_value("7,5")
    widget(at.text_input, "author").set_value("Şükrü Çağdaş İğneoğlu ıIğĞ")
    at.run()
    before, raw = snapshot(at), downloads["tasarim_cad.yaml"]
    assert "Şükrü Çağdaş İğneoğlu ıIğĞ" in raw.decode("utf-8")
    at.selectbox(key="example").set_value("ornek").run()
    assert snapshot(at) != before
    upload(at, raw, "tasarim_cad.yaml")
    assert snapshot(at) == before
    assert widget(at.text_input, "author").value == "Şükrü Çağdaş İğneoğlu ıIğĞ"
    # Örneğin kendisi de formdan geçince değişmez
    at.selectbox(key="example").set_value("tasarim_cad").run()
    assert yaml.safe_load(downloads["tasarim_cad.yaml"]) == example()


def test_changed_input_invalidates_files(at, fake_step):
    pytest.importorskip("reportlab")
    at.run()
    at.button(key="make_both").click().run()
    assert {"get_pdf", "get_step"} <= keys(at.download_button)
    old = [Path(f["path"]) for f in at.session_state["files"].values()]
    assert all(p.is_file() for p in old)

    widget(at.text_input, "author").set_value("Başka Biri")
    at.run()
    assert keys(at.download_button) == {"get_yaml"}
    assert any("geçersiz" in i.value for i in at.info)
    assert not any(p.exists() for p in old)


# ------------------------------------------------------------------ dosya üretimi

def test_both_button_writes_volume_and_mass(at, fake_step, downloads):
    pymupdf = pytest.importorskip("pymupdf")
    at.run()
    at.button(key="make_pdf").click().run()
    assert any("hacim ve kütle yok" in c.value for c in at.caption)
    at.button(key="make_both").click().run()
    with pymupdf.open(stream=downloads["tasarim_cad_rapor.pdf"], filetype="pdf") as doc:
        text = " ".join(" ".join(p.get_text() for p in doc).split())
    assert "191154,0" in text and "1,5006" in text and AUTHOR in text


def test_real_step_does_not_load_cadquery_here(at, downloads):
    if not step_worker.cadquery_available():
        pytest.skip("cadquery kurulu değil")
    loaded = "cadquery" in sys.modules      # başka testler bu süreçte yüklemiş olabilir
    at.button(key="make_step").click().run()
    assert not at.error and downloads["tasarim_cad_mil.step"].startswith(b"ISO-10303-21")
    assert at.session_state["files"]["step"]["model"].volume * 1e9 == pytest.approx(191154, rel=REL)
    assert ("cadquery" in sys.modules) == loaded


def test_step_failure_stops_pdf(at, fake_step, monkeypatch):
    def fail(*args, **kwargs):
        raise CadError("STEP modeli 120 saniye içinde tamamlanamadı ve işlem durduruldu.")
    monkeypatch.setattr(step_worker, "generate_step", fail)
    at.run()
    at.button(key="make_both").click().run()
    assert not at.exception and "120 saniye" in at.error[0].value
    assert keys(at.download_button) == {"get_yaml"}
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]


def test_without_cadquery_only_pdf(at, monkeypatch):
    pytest.importorskip("reportlab")
    monkeypatch.setattr(step_worker, "cadquery_available", lambda: False)
    at.run()
    assert at.button(key="make_step").disabled and at.button(key="make_both").disabled
    assert not at.button(key="make_pdf").disabled
    assert any("cadquery kurulu değil" in c.value for c in at.caption)
    at.button(key="make_pdf").click().run()
    assert "get_pdf" in keys(at.download_button)


# ------------------------------------------------------------------ girdi ve yükleme

@pytest.mark.parametrize("absolute", [False, True])
def test_catalog_path_is_never_opened(at, tmp_path, monkeypatch, absolute):
    """Katalog gerçekten var olsa ve farklı sonuç verse bile kullanılmaz."""
    (tmp_path / "katalog.yaml").write_text(
        "bearings:\n  - {name: SAHTE, d_mm: 25, D_mm: 40, B_mm: 8, C_kn: 99, C0_kn: 99}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    data = example()
    data["bearings_design"]["catalog"] = str(tmp_path / "katalog.yaml") if absolute else "katalog.yaml"
    upload(at, data)
    assert not at.error and any("kataloğu yolu" in w.value for w in at.warning)
    assert [b.selected.name for b in analysis(at).sres.bearings] == ["6005", "6005"]
    at.selectbox(key="example").set_value("tasarim").run()
    assert not any("kataloğu yolu" in w.value for w in at.warning)


def test_half_filled_and_empty_rows(at):
    edit_table(at, "steps", added=[{"start_mm": 290.0, "end_mm": 300.0}])
    assert_only_error(at, "Kademeler, 6. satır: çap boş")
    edit_table(at, "steps", added=[{}])
    assert not at.error and verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    edit_table(at, "sections", added=[{"name": "Yeni", "x_mm": 50.0, "notch": "kademe"}])
    assert_only_error(at, "Kritik kesitler, 7. satır: βk (ya da αk ile ηk) boş")
    edit_table(at, "sections")
    edit_table(at, "fillets", added=[{"r_mm": 1.0}])
    assert_only_error(at, "Yuvarlatmalar, 5. satır: x boş")


def test_empty_number_field(at):
    data = example()
    del data["speed_rpm"]       # dosyada olmayan alan formda boş görünür
    upload(at, data)
    assert widget(at.text_input, "speed_rpm").value == ""
    assert_only_error(at, "Devir boş")


@pytest.mark.parametrize("raw, message", [
    (b"power_kw: [5\nspeed_rpm: 3", "biçim hatası"),
    ("power_kw: 5 # güç".encode("cp1254"), "UTF-8 olarak okunamadı"),
    (b"#" * (1024 * 1024 + 1), "1 MB'tan büyük"),
    (b"", "boş"),
    (b"- 1\n- 2\n", "anahtar-değer"),
    (b"power_kw: be\n", "Zorunlu alan eksik"),
], ids=["bozuk", "cp1254", "büyük", "boş", "liste", "eksik"])
def test_bad_files(at, raw, message):
    upload(at, raw)
    assert_only_error(at, "Tasarım dosyası açılamadı", message)
    at.file_uploader[0].clear()
    at.run()
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]


def test_unknown_field_is_reported(at):
    data = example()
    data["gear"]["helix_deg"] = 10
    upload(at, data)
    assert_only_error(at, "Bilinmeyen alan(lar): 'gear.helix_deg'")


def test_upload_with_invalid_value_fills_form(at):
    data = example()
    data["power_kw"] = 0
    upload(at, data)
    assert_only_error(at, "Güç")
    widget(at.text_input, "power_kw").set_value("5")
    at.run()
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]


def test_switching_examples_leaves_nothing_behind(at):
    first = snapshot(at)
    widget(at.text_input, "power_kw").set_value("12")
    widget(at.text_input, "author").set_value("Eski Ad")
    edit_table(at, "steps", {4: {"diameter_mm": 30.0}})
    at.selectbox(key="example").set_value("ornek").run()
    assert not at.error and widget(at.text_input, "author").value == ""
    assert widget(at.data_editor, "steps").value.empty and widget(at.text_input, "life_hours").value == ""
    assert analysis(at).fres is None and analysis(at).inp.power == pytest.approx(5000)
    assert at.button(key="make_step").disabled
    at.selectbox(key="example").set_value("tasarim_cad").run()
    assert snapshot(at) == first and widget(at.text_input, "author").value == AUTHOR


@pytest.mark.parametrize("name", ["ornek", "kademeli", "tasarim"])
def test_other_examples_open(at, name, downloads):
    at.selectbox(key="example").set_value(name).run()
    assert not at.exception and not at.error
    assert yaml.safe_load(downloads[f"{name}.yaml"]) == example(name)


def test_sessions_use_separate_folders_and_close_figures(at):
    import matplotlib.pyplot as plt
    other = AppTest.from_file(str(APP), default_timeout=90).run()
    a, b = (Path(x.session_state["tmp"].name) for x in (at, other))
    assert a != b and a.is_dir() and b.is_dir()
    assert os.path.samefile(a.parent, tempfile.gettempdir())
    assert plt.get_fignums() == []


def test_only_old_leftover_folders_are_removed(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, new, other = (tmp_path / n for n in ("mil_arayuz_eski", "mil_arayuz_yeni", "baska"))
    for folder in (old, new, other):
        folder.mkdir()
    for folder in (old, other):
        os.utime(folder, (0, 0))
    AppTest.from_file(str(APP), default_timeout=90).run()
    assert not old.exists() and new.is_dir() and other.is_dir()


# ------------------------------------------------------------------ sayı yazımı

def type_in(at, field, text):
    widget(at.text_input, field).set_value(text)
    return at.run()


def test_no_browser_number_fields(at):
    """Tarayıcının sayı alanı ve sayı sütunu virgülü dile göre bozuyor; hiçbiri kullanılmamalı."""
    assert not at.get("number_input")
    for editor in at.data_editor:
        assert {str(kind) for kind in editor.value.dtypes} == {"string"}


def test_comma_and_point_give_same_diameter(at):
    for text in ("7,5", "7.5"):
        type_in(at, "power_kw", text)
        assert not at.error and analysis(at).inp.power == pytest.approx(7500)
        assert {m.label: m.value for m in at.metric}["d_min (1. aşama)"] == "18,93 mm"


def test_unreadable_number_is_an_error(at):
    """Değer tahmin edilmez, eski değere dönülmez; yazılan alanda kalır."""
    for text, message in (
        ("1.500,5", "Güç: “1.500,5” hem nokta hem virgül içeriyor"),
        ("beş", "Güç: “beş” bir sayı değil"),
        ("5 kW", "Güç: “5 kW” bir sayı değil"),
        ("", "Güç boş"),
        ("   ", "Güç boş"),
    ):
        type_in(at, "power_kw", text)
        assert_only_error(at, message)
        assert widget(at.text_input, "power_kw").value == text
    type_in(at, "power_kw", "5")
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]


def test_table_accepts_comma_and_point(at):
    results = []
    for text in ("36,5", "36.5"):
        edit_table(at, "steps", {2: {"diameter_mm": text}})
        assert not at.error
        assert analysis(at).inp.fatigue.steps[2].diameter * 1e3 == pytest.approx(36.5)
        assert any("120…185 mm Ø36,5;" in c.value for c in at.code)     # raporda yuvarlanmaz
        results.append(snapshot(at))
    assert results[0] == results[1]


def test_unreadable_table_cell_is_an_error(at):
    for text, message in (
        ("1.036,5", "Kademeler, 3. satır, çap: “1.036,5” hem nokta hem virgül içeriyor"),
        ("otuz", "Kademeler, 3. satır, çap: “otuz” bir sayı değil"),
        ("", "Kademeler, 3. satır: çap boş"),
        (None, "Kademeler, 3. satır: çap boş"),
    ):
        edit_table(at, "steps", {2: {"diameter_mm": text}})
        assert_only_error(at, message)


def test_typed_decimals_survive_save_and_open(at, downloads):
    type_in(at, "power_kw", "7.5")
    type_in(at, "gear_x_mm", "99,25")
    type_in(at, "safety_factor", "1,75")
    edit_table(at, "steps", {2: {"diameter_mm": "36,5"}}, added=[])
    edit_table(at, "sections", {1: {"x_mm": "99.25", "beta_k": "1,65"}})
    assert not at.error
    before, raw = snapshot(at), downloads["tasarim_cad.yaml"]
    saved = yaml.safe_load(raw)
    assert (saved["power_kw"], saved["gear"]["x_mm"], saved["safety_factor"]) == (7.5, 99.25, 1.75)
    assert saved["fatigue"]["steps"][2]["diameter_mm"] == 36.5
    at.selectbox(key="example").set_value("ornek").run()
    upload(at, raw, "tasarim_cad.yaml")
    assert snapshot(at) == before and downloads["tasarim_cad.yaml"] == raw
    assert widget(at.text_input, "power_kw").value == "7,5"
    assert widget(at.data_editor, "steps").value["diameter_mm"][2] == "36,5"


def test_possible_thousands_separator_is_pointed_out(at):
    type_in(at, "life_hours", "20.000")
    assert analysis(at).inp.bearing_design.life_hours == 20
    notes = [m.value for m in at.markdown if "olarak okundu" in m.value]
    assert notes == [":small[:orange[“20.000”, 20 olarak okundu. Binlik ayırıcı yazmayın (20000).]]"]
    type_in(at, "life_hours", "20000")
    assert not [m for m in at.markdown if "olarak okundu" in m.value]


def test_swapped_bearings_and_torsion_note(at):
    torsion = [c.value for c in at.caption if c.value.startswith("Not: Burulma sabit kabul edildi. Mil sık ters")]
    assert len(torsion) == 1
    metrics = [(m.label, m.value) for m in at.metric]
    note = "Yataklar soldan sağa sıralandı: A x = 0 mm, B x = 200 mm."
    assert not any(note in i.value for i in at.info)
    widget(at.text_input, "bearing_a_mm").set_value("200")
    type_in(at, "bearing_b_mm", "0")
    assert [i.value for i in at.info if note in i.value] == [note, f"**NOT:** {note}"]      # üstte ve Uyarılar sekmesinde
    assert [(m.label, m.value) for m in at.metric] == metrics
    at.selectbox(key="example").set_value("ornek").run()       # yorulma yoksa burulma notu da yok
    assert not any("Burulma sabit" in c.value for c in at.caption)


# ------------------------------------------------------------------ rijitlik (5. aşama)

def tab_labels(at):
    return [t.label for t in at.tabs]


def test_stiffness_tab_only_with_block(at, downloads):
    assert tab_labels(at).count("Rijitlik") == 1        # yalnız girdi sekmesi
    assert len(at.image) == 3
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    assert not at.exception and not at.error and verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    assert tab_labels(at).count("Rijitlik") == 2
    assert yaml.safe_load(downloads["tasarim_rijitlik.yaml"]) == example("tasarim_rijitlik")
    table = next(d.value for d in at.dataframe if "Kritik devir" in d.value.columns)
    assert list(table["n_kr [d/dk]"])[:2] == ["29.181", "53.748"]
    assert any("ortalama 0,0126, en büyük 0,0256 rad/m (Ø22 kademesi)" in w.value for w in at.warning)
    assert any("49.428 d/dk" in c.value for c in at.caption)
    assert {m.label: m.value for m in at.metric}["Uyarı sayısı"] == "2"
    at.selectbox(key="example").set_value("tasarim_cad").run()
    assert tab_labels(at).count("Rijitlik") == 1


def test_stiffness_failure_reaches_overall_and_reasons(at):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    widget(at.text_input, "slope_rad").set_value("0,0001")
    at.run()
    assert verdict(at) == ["### GENEL SONUÇ: YETERSİZ"]
    assert any("A yatağında eğim 2,870·10⁻⁴ rad, sınır 0,0001 rad" in m.value for m in at.markdown)


MASSES_NEEDED = "Rijitlik hesabı için dişli ve kaplin kütlesini girin (yoksa 0 yazın)."


def test_switching_stiffness_on_asks_for_masses(at, downloads):
    pymupdf = pytest.importorskip("pymupdf")
    before = snapshot(at)
    widget(at.toggle, "stiffness_on").set_value(True)
    at.run()
    pending = "### GENEL SONUÇ: UYGUN (rijitlik hesaplanmadı)"

    def assert_pending():
        assert not at.error and MASSES_NEEDED in [i.value for i in at.info]
        assert verdict(at) == [pending] and analysis(at).stiff is None
        assert snapshot(at)[:3] == before[:3] and len(at.image) == 3      # diğer sonuçlar duruyor
        assert tab_labels(at).count("Rijitlik") == 1
    assert_pending()
    at.button(key="make_pdf").click().run()
    with pymupdf.open(stream=downloads["tasarim_cad_rapor.pdf"], filetype="pdf") as doc:
        assert "UYGUN (rijitlik hesaplanmadı)" in " ".join(doc[0].get_text().split())
    widget(at.text_input, "gear_mass_kg").set_value("2")      # biri eksikken de sürer
    at.run()
    assert_pending()
    widget(at.text_input, "coupling_mass_kg").set_value("1,5")
    at.run()
    assert not at.error and MASSES_NEEDED not in [i.value for i in at.info]
    assert verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    assert analysis(at).stiff.critical[0].speed == pytest.approx(29181, rel=REL)
    widget(at.toggle, "stiffness_on").set_value(False)
    at.run()
    assert snapshot(at) == before and MASSES_NEEDED not in [i.value for i in at.info]


def test_zero_masses_are_accepted(at):
    widget(at.toggle, "stiffness_on").set_value(True)
    at.run()
    for field in ("gear_mass_kg", "coupling_mass_kg"):
        widget(at.text_input, field).set_value("0")
    at.run()
    assert not at.error and analysis(at).stiff is not None and verdict(at) == ["### GENEL SONUÇ: UYGUN"]


def test_shear_switch(at, downloads):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    assert widget(at.toggle, "shear_deformation").value is True
    assert any(c.value == "Kapalıyken ders kitaplarındaki basit kiriş teorisi kullanılır." for c in at.caption)
    widget(at.toggle, "shear_deformation").set_value(False)
    at.run()
    assert not at.error and analysis(at).stiff.critical[0].speed == pytest.approx(29729, rel=REL)
    raw = downloads["tasarim_rijitlik.yaml"]
    assert yaml.safe_load(raw)["stiffness"]["shear_deformation"] is False
    at.selectbox(key="example").set_value("tasarim").run()
    upload(at, raw)
    assert widget(at.toggle, "shear_deformation").value is False


def test_incompatible_moduli_are_reported(at):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    type_in(at, "g_gpa", "60")
    assert_only_error(at, "birbiriyle uyumsuz", "ν = E/(2G) − 1 = 0,75, 0 ile 0,5 arasında olmalı")
    widget(at.toggle, "shear_deformation").set_value(False)
    at.run()
    assert not at.error and verdict(at) == ["### GENEL SONUÇ: UYGUN"]


# ------------------------------------------------------------------ burulma türü

def test_torsion_type(at, downloads):
    choice = widget(at.selectbox, "torsion")
    assert choice.label == "Burulma türü" and choice.value == "Sabit"
    assert choice.options == ["Sabit", "Dur-kalk, 0 ile T arası", "Ters dönen, −T ile +T arası", "Özel oran"]

    def ratio_shown():
        return any(w.key.startswith("torque_ratio") for w in at.text_input)

    def select(name):
        widget(at.selectbox, "torsion").set_value(name)
        at.run()
    assert not ratio_shown() and "torque_ratio" not in yaml.safe_load(downloads["tasarim_cad.yaml"])["fatigue"]
    metrics = {}
    for name, ratio in (("Dur-kalk, 0 ile T arası", 0), ("Ters dönen, −T ile +T arası", -1)):
        select(name)
        assert not at.error and not ratio_shown() and analysis(at).inp.fatigue.torque_ratio == ratio
        assert yaml.safe_load(downloads["tasarim_cad.yaml"])["fatigue"]["torque_ratio"] == ratio
        metrics[ratio] = {m.label: m.value for m in at.metric}["En düşük S_yorulma"]
        assert any(c.value.startswith(f"Not: Burulma türü: {name[0].lower()}{name[1:]}.") for c in at.caption)
        assert any("**NOT:** Burulma değişken: federin" in i.value for i in at.info)
    assert metrics == {0: "5,884", -1: "3,244"}

    select("Özel oran")
    assert ratio_shown()
    assert_only_error(at, "Burulma oranı Tmin/Tmax boş")
    type_in(at, "torque_ratio", "0,5")
    assert not at.error and analysis(at).inp.fatigue.torque_ratio == 0.5
    assert any("Burulma türü: özel oran, Tmin/Tmax = 0,5." in c.value for c in at.caption)
    raw = downloads["tasarim_cad.yaml"]
    type_in(at, "torque_ratio", "1,5")
    assert_only_error(at, "Tmin/Tmax", "−1 ile 1 arasında olmalı")

    at.selectbox(key="example").set_value("tasarim").run()
    assert widget(at.selectbox, "torsion").value == "Sabit" and not ratio_shown()
    upload(at, raw)
    assert widget(at.selectbox, "torsion").value == "Özel oran"
    assert widget(at.text_input, "torque_ratio").value == "0,5"


# ------------------------------------------------------------------ iki eleman, yönler ve ek kuvvetler

PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@pytest.fixture
def quick(monkeypatch):
    """Çok yeniden çizim yapan testlerde grafiklerin yerine tek piksel; grafikler ayrı test edilir."""
    def plots(analysis, out_dir, stem):
        path = Path(out_dir) / f"{stem}_sehim.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(PIXEL)
        return [("Grafik", path)]
    monkeypatch.setattr(pipeline, "create_plots", plots)


def labels(at):
    return [w.label for w in (*at.text_input, *at.selectbox)]


def value(at, field):
    return widget((*at.text_input, *at.selectbox), field).value


@pytest.mark.parametrize("name, metrics, forces", [
    ("ara_mil", ("23,37 mm", "3,190", "6206 / 6306"),
     [["1. dişli", "1313,0", "488,6", "279,1", "-488,6", "1313,0", "-279,1"],
      ["2. dişli", "3501,4", "1302,9", "744,2", "1302,9", "3501,4", "744,2"]]),
    ("kasnak_disli", ("17,17 mm", "2,745", "6305 / 6005"),
     [["Kasnak", "–", "–", "–", "0,0", "994,7", "0,0"], ["Dişli", "994,7", "362,0", "–", "362,0", "994,7", "0,0"],
      ["Kasnak ağırlığı", "–", "–", "–", "-40,0", "0,0", "0,0"]]),
])
def test_new_examples(at, downloads, name, metrics, forces):
    at.selectbox(key="example").set_value(name).run()
    assert not at.exception and not at.error and verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    shown = {m.label: m.value for m in at.metric}
    assert (shown["d_min (1. aşama)"], shown["En düşük S_yorulma"], shown["Rulmanlar (A / B)"]) == metrics
    table = next(d.value for d in at.dataframe if "Fa [N]" in d.value.columns)
    columns = ["Yük", "Ft [N]", "Fr [N]", "Fa [N]", "Düşey [N]", "Yatay [N]", "Eksenel [N]"]
    assert table[columns].values.tolist() == forces
    assert at.image[0].proto.imgs[0].caption == "Kuvvet şeması (mile sol uçtan bakış)" and len(at.image) == 6
    raw = downloads[f"{name}.yaml"]
    assert yaml.safe_load(raw) == example(name)
    before = snapshot(at)
    at.selectbox(key="example").set_value("ornek").run()
    upload(at, raw, f"{name}.yaml")
    assert snapshot(at) == before and not at.error


def test_numbered_names_are_not_shown_as_a_list(quick, at):
    """'2. dişli …' ile başlayan yazı Markdown'da sıra numaralı liste sayılmaz."""
    at.selectbox(key="example").set_value("ara_mil").run()
    assert "2\\. dişli feder yuvası, x = 140,0⁺ mm" in [c.value for c in at.caption]
    type_in(at, "gear_key_hub_width_mm", "20")
    reasons, = (m.value for m in at.markdown if "YETERSİZ gerekçeleri" in m.value)
    assert "\n- 1\\. dişli federi: " in reasons


def test_default_layout_keeps_the_old_fields(quick, at):
    assert [value(at, f) for f in ("element1", "element2", "power_input", "rotation", "locating")] == \
        ["Dişli", "Kaplin", "2. eleman", "Saat yönü", "A"]
    shown = labels(at)
    for label in ("Dişli x [mm]", "Dişli taksimat çapı [mm]", "Kavrama açısı [°]", "Kaplin x [mm]", "Helis açısı [°]",
                  "Kavrama yeri [°]", "Güç girişi", "Dönüş yönü (sol uçtan bakınca)", "Sabit yatak"):
        assert shown.count(label) == 1, label
    assert "Helis yönü" not in shown and "Kasnak x [mm]" not in shown
    helps = " ".join(c.value for c in at.caption)
    assert "Mile sol uçtan bakın: 0° üst, 90° sağ, 180° alt, 270° sol." in helps and "S1" not in helps


def test_changing_the_element_type(quick, at, downloads):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    type_in(at, "gear_x_mm", "90")
    widget(at.selectbox, "element1").set_value("Kasnak")
    at.run()
    shown = labels(at)
    for label in ("Kasnak x [mm]", "Kasnak çapı [mm]", "Mil kuvveti katsayısı k", "Kayışın çekme yönü [°]"):
        assert shown.count(label) == 1, label
    assert not {"Dişli x [mm]", "Kavrama açısı [°]", "Helis açısı [°]"} & set(shown)
    assert "k = (S1 + S2)/(S1 − S2). Kol kuvvetleri oranı 3 ise k = 2; zincirde yaklaşık 1." in [c.value for c in at.caption]
    assert value(at, "gear_x_mm") == "90"                   # yazılan değer durur
    assert_only_error(at, "Kasnak çapı boş")
    type_in(at, "pulley_diameter_mm", "120")
    type_in(at, "force_factor", "2")
    type_in(at, "pull_angle_deg", "45")
    assert not at.error
    a = analysis(at)
    assert [e.kind for e in a.inp.elements] == ["pulley", "coupling"] and a.inp.elements[0].x == pytest.approx(0.09)
    assert value(at, "gear_key_name") == "Kasnak federi" and a.sres.keys[0].element == "Kasnak"
    raw = downloads["tasarim_rijitlik.yaml"]
    assert yaml.safe_load(raw)["elements"][0] == {"type": "pulley", "x_mm": 90, "diameter_mm": 120, "force_factor": 2,
                                                  "pull_angle_deg": 45}
    before = snapshot(at)
    widget(at.selectbox, "element2").set_value("Kasnak")    # aynı türden iki eleman numaralanır
    at.run()
    assert {"1. kasnak x [mm]", "2. kasnak x [mm]"} <= set(labels(at)) and "Kasnak x [mm]" not in labels(at)
    widget(at.selectbox, "element2").set_value("Kaplin")
    at.run()
    assert snapshot(at) == before
    widget(at.selectbox, "element1").set_value("Dişli")
    at.run()
    assert value(at, "pitch_diameter_mm") == "100" and analysis(at).inp.basic
    upload(at, raw)
    assert snapshot(at) == before


def test_helix_and_direction_fields(quick, at, downloads):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    type_in(at, "helix_angle_deg", "20")
    assert "Helis yönü" in labels(at)
    assert_only_error(at, "Dişli: helis yönü boş")
    widget(at.selectbox, "hand").set_value("Sağ")
    at.run()
    a = analysis(at)
    assert a.res.element_forces[0].axial == pytest.approx(347.57, rel=REL)
    assert a.res.min_diameter * 1e3 == pytest.approx(16.8082, rel=REL)
    assert a.sres.bearings[0].chosen.dynamic.p == pytest.approx(856.4, rel=REL)
    widget(at.selectbox, "locating").set_value("B")
    at.run()
    assert analysis(at).sres.bearings[1].chosen.dynamic.p == pytest.approx(891.08, rel=REL)
    fz = analysis(at).res.forces[0].fz
    widget(at.selectbox, "rotation").set_value("Saat yönünün tersi")
    at.run()
    assert analysis(at).res.forces[0].fz == pytest.approx(-fz)
    widget(at.selectbox, "power_input").set_value("1. eleman")
    at.run()
    assert analysis(at).res.forces[0].fz == pytest.approx(fz)
    type_in(at, "mesh_angle_deg", "90")
    data = yaml.safe_load(downloads["tasarim_rijitlik.yaml"])
    assert (data["rotation"], data["power_input"], data["bearings"]["locating"]) == ("ccw", 1, "B")
    assert data["elements"][0]["mesh_angle_deg"] == 90 and data["elements"][0]["hand"] == "right"


def test_helix_direction_is_remembered(quick, at):
    """β silinip yeniden yazılınca dosyadaki değil, son seçilen helis yönü gelir."""
    at.selectbox(key="example").set_value("ara_mil").run()
    assert value(at, "hand") == "Sağ"
    widget(at.selectbox, "hand").set_value("Sol")
    at.run()
    axial = analysis(at).res.forces[0].fx
    for hidden in ("", "0", "x"):
        type_in(at, "helix_angle_deg", hidden)
        type_in(at, "power_kw", "2")                        # alan gizliyken başka bir alan da değişsin
        type_in(at, "power_kw", "3")
        assert labels(at).count("Helis yönü") == 1          # öbür dişlininki
        type_in(at, "helix_angle_deg", "12")
        assert value(at, "hand") == "Sol", hidden
        assert analysis(at).res.forces[0].fx / axial > 0
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    at.selectbox(key="example").set_value("ara_mil").run()
    assert value(at, "hand") == "Sağ"                       # yeniden açılan dosyanın kendi değeri


def test_user_names_are_not_markdown(quick, at):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    table = widget(at.data_editor, "sections")
    row = analysis(at).fres.sections.index(min(analysis(at).fres.sections, key=lambda s: s.governing.safety))
    at.session_state[table.key] = {"edited_rows": {row: {"name": "2. *yuva* $a$"}}, "added_rows": [], "deleted_rows": []}
    at.run()
    assert any(c.value.startswith(r"2\. \*yuva\* \$a\$, x = ") for c in at.caption)


def test_extra_load_rows(quick, at, downloads):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    before = snapshot(at)
    table = widget(at.data_editor, "extra_loads").value
    assert list(table.columns) == ["name", "x_mm", "fy_n", "fz_n", "fa_n"] and table.empty
    edit_table(at, "extra_loads", added=[{"name": "Zincir", "x_mm": "50", "fy_n": "−120,5", "fa_n": "40"}])
    a = analysis(at)
    assert [(e.name, e.x, e.fy, e.fz, e.fa) for e in a.inp.extra_loads] == [("Zincir", pytest.approx(0.05), -120.5, 0, 40)]
    raw = downloads["tasarim_rijitlik.yaml"]
    assert yaml.safe_load(raw)["extra_loads"] == [{"name": "Zincir", "x_mm": 50, "fy_n": -120.5, "fa_n": 40}]
    with_load = snapshot(at)
    edit_table(at, "extra_loads", added=[{"name": "Yarım", "fy_n": "5"}])
    assert_only_error(at, "Ek kuvvetler, 1. satır: x boş")
    edit_table(at, "extra_loads")                           # satır silindi
    assert snapshot(at) == before
    upload(at, raw)
    assert snapshot(at) == with_load
    key = widget(at.data_editor, "extra_loads").key         # dosyadan gelen satırı sil
    at.session_state[key] = {"edited_rows": {}, "added_rows": [], "deleted_rows": [0]}
    at.run()
    assert not at.error and analysis(at).inp.basic and snapshot(at) == before


def test_free_bearing_choice(quick, at, downloads):
    at.selectbox(key="example").set_value("ara_mil").run()
    choice = widget(at.selectbox, "free_bearing")
    assert (choice.label, choice.value) == ("Serbest yatağın rulmanı", "Bilyalı")
    assert choice.options == ["Bilyalı", "Silindirik makaralı (NU)"]
    assert "Serbest yatak yalnız radyal kuvvet taşır. NU tipinde mil ısınıp uzadıkça rulmanın içinde kayar." in \
        [c.value for c in at.caption]
    assert "free_bearing" not in yaml.safe_load(downloads["ara_mil.yaml"])["bearings_design"]
    choice.set_value("Silindirik makaralı (NU)")
    at.run()
    assert not at.exception and not at.error and verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    assert {m.label: m.value for m in at.metric}["Rulmanlar (A / B)"] == "6206 / NU 206"
    b = analysis(at).sres.bearings[1]
    assert (b.c_required, b.life_hours, b.s0) == pytest.approx((19315.2, 311081, 12.044), rel=REL)
    raw, before = downloads["ara_mil.yaml"], snapshot(at)
    assert yaml.safe_load(raw)["bearings_design"] == {"life_hours": 20000, "free_bearing": "roller"}
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    assert widget(at.selectbox, "free_bearing").value == "Bilyalı"
    upload(at, raw)
    assert snapshot(at) == before and widget(at.selectbox, "free_bearing").value == "Silindirik makaralı (NU)"


def test_governing_load_case_is_shown(quick, at):
    at.selectbox(key="example").set_value("kasnak_disli").run()
    assert not any("Belirleyici yük durumu" in c.value for c in at.caption)
    widget(at.selectbox, "torsion").set_value("Ters dönen, −T ile +T arası")
    at.run()
    assert verdict(at) == ["### GENEL SONUÇ: YETERSİZ"]
    assert any(c.value.startswith("Belirleyici yük durumu tam tork olmayan kesitler: ") for c in at.caption)
    table = next(d.value for d in at.dataframe if "Büyüklük" in d.value.columns)
    row = table[table["Büyüklük"] == "Kasnakta sehim"].iloc[0]
    assert row["Değer"] == "76,14 µm (r = −1)"
    assert any("sınırın 1,36 katı" in e.value for e in at.error)


# ------------------------------------------------------------------ sıkı geçme ve otomatik βk

PRESS_LABELS = {"Geçme", "Göbek dış çapı [mm]", "Sürtünme katsayısı μ", "Kaymaya karşı emniyet k", "Göbek akma sınırı [MPa]",
                "İstenen akma emniyeti", "Rz, mil [µm]", "Rz, göbek [µm]", "Göbek E [GPa]", "Göbek Poisson oranı ν",
                "Göbek yoğunluğu [kg/m³]", "Göbek ısıl genleşmesi [µm/(m·K)]"}
KEY_LABELS = {"Form", "p_mil [MPa]", "p_göbek [MPa]", "τ [MPa]"}


def choose(at, field, text):
    widget(at.selectbox, field).set_value(text)
    return at.run()


def test_press_fit_example(at, downloads):
    at.selectbox(key="example").set_value("siki_gecme").run()
    assert not at.exception and not at.error and verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    shown = {m.label: m.value for m in at.metric}
    assert (shown["d_min (1. aşama)"], shown["En düşük S_yorulma"], shown["Rulmanlar (A / B)"]) == \
        ("24,87 mm", "3,753", "6306 / 6207")
    assert "Rulman ve göbek" in [t.label for t in at.sidebar.tabs]
    assert {"3. aşama: rulman, mil-göbek bağlantısı, montaj", "Malzeme ve pürüzler"} <= {e.label for e in at.expander}
    parts = next(d.value for d in at.dataframe if "Parça" in d.value.columns)
    assert parts.values.tolist()[-1] == ["Dişli", "Sıkı geçme", "H7/t6", "S_kayma = 2,48, S_göbek = 1,35, S_mil = 2,33", "sağ",
                                         "UYGUN"]
    sections = next(d.value for d in at.dataframe if "βk" in d.value.columns)
    assert sections["βk"].tolist()[:3] == ["1,66/1,34", "1,62/1,30", "2,17/1,41"]
    steps = "\n".join(c.value for c in at.code)
    assert "■ Dişli sıkı geçmesi" in steps and "Seçilen: H7/t6 (S_kayma ≥ k olan en gevşek geçme)" in steps
    assert widget(at.data_editor, "sections").value["beta_k"].tolist() == ["otomatik"] * 6
    captions = " ".join(c.value for c in at.caption)
    assert "Göbek dış çapı: çıkıntılı göbekte göbeğin, düz dişlide diş dibinin çapı. Dökme demir göbekte akma sınırı " \
        "yerine çekme dayanımını yazın." in captions
    assert "βk yerine otomatik yazarsanız program DIN 743'e göre hesaplar." in captions and "YAML" not in captions
    raw = downloads["siki_gecme.yaml"]
    assert yaml.safe_load(raw) == example("siki_gecme")
    before = snapshot(at)
    at.selectbox(key="example").set_value("ornek").run()
    assert "3. aşama: rulman, mil-göbek bağlantısı, montaj" not in {e.label for e in at.expander}
    upload(at, raw, "siki_gecme.yaml")
    assert snapshot(at) == before and not at.error


def test_only_the_chosen_joint_is_shown(quick, at):
    assert [value(at, f"{loc}_joint") for loc in ("gear", "coupling")] == ["Feder", "Feder"]
    assert widget(at.selectbox, "gear_joint").options == ["Yok", "Feder", "Sıkı geçme", "Kamalı mil"]
    assert {"Dişli bağlantısı", "Kaplin bağlantısı"} <= set(labels(at)) and not PRESS_LABELS & set(labels(at))
    choose(at, "gear_joint", "Sıkı geçme")
    shown = labels(at)
    assert all(shown.count(label) == 1 for label in PRESS_LABELS | KEY_LABELS)     # federinki kaplinin
    choose(at, "coupling_joint", "Yok")
    assert not KEY_LABELS & set(labels(at)) and PRESS_LABELS <= set(labels(at))
    choose(at, "gear_joint", "Yok")
    assert not (KEY_LABELS | PRESS_LABELS | {"Göbek genişliği [mm]"}) & set(labels(at))


def test_from_key_to_press_fit_and_back(quick, at, downloads):
    """Yazılanlar bağlantı türü değişince silinmez; kaydedilen dosya aynı sonucu açar."""
    at.selectbox(key="example").set_value("ara_mil").run()
    type_in(at, "gear_key_hub_width_mm", "44")
    keyed = snapshot(at)
    choose(at, "gear_joint", "Sıkı geçme")
    assert_only_error(at, "1. dişli sıkı geçmesi, göbek genişliği boş")
    assert [value(at, f"gear_press_{f}") for f in ("name", "friction", "slip_safety", "fit", "yield_safety")] == \
        ["1. dişli sıkı geçmesi", "0,12", "2", "Otomatik", "1,2"]
    for field, text in (("hub_width_mm", "45"), ("hub_outer_mm", "80"), ("slip_safety", "1,5"), ("hub_yield_mpa", "335"),
                        ("rz_shaft_um", "4")):
        type_in(at, f"gear_press_{field}", text)
    assert not at.error and not at.exception
    fit, = analysis(at).sres.press_fits
    assert (fit.fit, fit.spec.rz_shaft) == ("H7/t6", pytest.approx(4e-6)) and len(analysis(at).sres.keys) == 1
    raw, pressed = downloads["ara_mil.yaml"], snapshot(at)
    assert yaml.safe_load(raw)["press_fits"] == [
        {"name": "1. dişli sıkı geçmesi", "location": 1, "hub_width_mm": 45, "hub_outer_mm": 80, "friction": 0.12,
         "slip_safety": 1.5, "hub_yield_mpa": 335, "rz_shaft_um": 4}]
    choose(at, "gear_joint", "Feder")
    assert value(at, "gear_key_hub_width_mm") == "44" and snapshot(at) == keyed
    assert "press_fits" not in yaml.safe_load(downloads["ara_mil.yaml"])
    choose(at, "gear_joint", "Sıkı geçme")
    assert value(at, "gear_press_rz_shaft_um") == "4" and snapshot(at) == pressed
    choose(at, "gear_press_fit", "H7/z6")
    assert analysis(at).sres.press_fits[0].fit == "H7/z6" and "YETERSİZ" in verdict(at)[0]
    at.selectbox(key="example").set_value("ornek").run()
    upload(at, raw)
    assert snapshot(at) == pressed and value(at, "gear_joint") == "Sıkı geçme"


def test_element_type_renames_the_press_fit(quick, at):
    at.selectbox(key="example").set_value("siki_gecme").run()
    choose(at, "element1", "Kasnak")
    assert value(at, "gear_press_name") == "Kasnak sıkı geçmesi" and "Kasnak bağlantısı" in labels(at)
    choose(at, "element1", "Dişli")
    assert value(at, "gear_press_name") == "Dişli sıkı geçmesi" and not at.error


def test_shaft_modulus_without_masses(quick, at):
    """Kütle eksikken yazılan E sıkı geçmeye ulaşmaz; arayüz bunu söyler."""
    at.selectbox(key="example").set_value("siki_gecme").run()
    note = "Kütleler girilene kadar sıkı geçme hesabında mil için yazdığınız E ve yoğunluk kullanılmaz; 210 GPa ve 7850 " \
        "kg/m³ alınır."
    type_in(at, "g_gpa", "38,5")
    type_in(at, "e_gpa", "100")
    assert analysis(at).sres.press_fits[0].shaft.e_modulus == pytest.approx(100e9) and note not in [i.value for i in at.info]
    type_in(at, "gear_mass_kg", "")
    assert not at.error and note in [i.value for i in at.info] and MASSES_NEEDED in [i.value for i in at.info]
    assert analysis(at).sres.press_fits[0].shaft.e_modulus == pytest.approx(210e9)
    choose(at, "gear_joint", "Yok")
    assert note not in [i.value for i in at.info] and MASSES_NEEDED in [i.value for i in at.info]


def test_automatic_notch_factor_in_the_table(quick, at, downloads):
    at.selectbox(key="example").set_value("tasarim_rijitlik").run()
    index = next(i for i, s in enumerate(example("tasarim_rijitlik")["fatigue"]["sections"]) if "feder" in s["notch"])
    edit_table(at, "sections", edited={index: {"beta_k": "Otomatik"}})
    assert not at.error and analysis(at).fres.sections[index].factors.bending == pytest.approx(2.306, rel=REL)
    assert yaml.safe_load(downloads["tasarim_rijitlik.yaml"])["fatigue"]["sections"][index]["beta_k"] == "auto"
    edit_table(at, "sections", edited={index: {"beta_k": "oto"}})
    assert_only_error(at, f"Kritik kesitler, {index + 1}. satır, βk", "“oto” bir sayı değil")


def test_wide_results_stay_readable(quick, at):
    """Kritik kesit tablosunda Durum sabittir ve βk sütununa iki sayı sığar; üstteki sayılar küçük yazılır."""
    at.selectbox(key="example").set_value("siki_gecme").run()
    table = next(d for d in at.dataframe if "βk" in d.value.columns)
    columns = json.loads(table.proto.columns)
    assert columns["Durum"]["pinned"] is True and columns["βk"]["width"] == 80
    assert '[data-testid="stMetricValue"] {font-size: 1.4rem;}' in APP.read_text(encoding="utf-8")


def test_density_from_the_stiffness_block(quick, at):
    data = example("siki_gecme")
    del data["cad"]["density_kg_m3"]
    data["stiffness"]["density_kg_m3"] = 2700
    upload(at, data)
    assert value(at, "density_kg_m3") == "2700" and not at.error
    assert analysis(at).stiff.critical[0].speed == pytest.approx(35002.8, rel=REL)


# ------------------------------------------------------------------ kamalı mil

SPLINE_LABELS = {"Merkezleme", "p_em [MPa]"}


def test_splined_example(quick, at, downloads):
    at.selectbox(key="example").set_value("kamali_mil").run()
    assert not at.error and not at.exception and verdict(at) == ["### GENEL SONUÇ: UYGUN"]
    s, = analysis(at).sres.splines
    assert (s.profile.name, s.force, s.pressure / 1e6) == ("8×36×42", pytest.approx(10062, rel=REL), pytest.approx(13.976, rel=REL))
    parts = next(d.value for d in at.dataframe if "Parça" in d.value.columns)
    assert parts.values.tolist()[-1] == ["Dişli", "Kamalı mil", "8×36×42", "p = 13,98 ≤ 40 MPa, l_ger = 13,98 mm", "iki uçtan",
                                         "UYGUN"]
    sections = next(d.value for d in at.dataframe if "S_yorulma" in d.value.columns)
    assert sections.values.tolist()[1][1:3] == ["Dişli kamaları", "36"]
    captions = [c.value for c in at.caption]
    assert "Kamalı kademede d, kamaların iç çapıdır." in captions
    assert any("feder yuvası, sıkı geçme ya da kamalı mil olmalı" in c for c in captions)
    assert "3. aşama: rulman, mil-göbek bağlantısı, montaj" in {e.label for e in at.expander}
    assert [value(at, f"gear_{f}") for f in ("joint", "spline_name", "spline_hub_width_mm", "spline_centering",
                                             "spline_p_allow_mpa")] == ["Kamalı mil", "Dişli kamaları", "40", "İçten", "40"]
    raw, before = downloads["kamali_mil.yaml"], snapshot(at)
    assert yaml.safe_load(raw) == example("kamali_mil")
    at.selectbox(key="example").set_value("ornek").run()
    assert "Kamalı kademede d, kamaların iç çapıdır." not in [c.value for c in at.caption]
    upload(at, raw, "kamali_mil.yaml")
    assert snapshot(at) == before and not at.error


def test_from_key_to_splines_and_back(quick, at, downloads):
    """Üç bağlantı arasında geçişte yazılanlar durur; yalnız seçilenin alanları görünür ve dosyaya yazılır."""
    at.selectbox(key="example").set_value("ara_mil").run()
    type_in(at, "coupling_key_hub_width_mm", "49")
    keyed = snapshot(at)
    choose(at, "coupling_joint", "Kamalı mil")
    assert_only_error(at, "2. dişli kamaları, göbek genişliği boş")
    assert SPLINE_LABELS <= set(labels(at)) and not PRESS_LABELS & set(labels(at))
    assert widget(at.selectbox, "coupling_spline_centering").options == ["İçten", "Yandan"]
    assert (value(at, "coupling_spline_name"), value(at, "coupling_spline_centering")) == ("2. dişli kamaları", "İçten")
    assert any(c.value.startswith("Kademe çapı kamaların dış çapıdır (D); program ISO 14 profilini buna göre seçer.")
               and c.value.endswith("elle girerken (d/D)³ ile çarpın.") for c in at.caption)
    type_in(at, "coupling_spline_hub_width_mm", "50")
    type_in(at, "coupling_spline_p_allow_mpa", "40")
    assert_only_error(at, "2. dişli kamaları", "Ø35 mm kamalı mil tablosunda (ISO 14) yok", "34, 36, 38")
    edit_table(at, "steps", edited={3: {"diameter_mm": "36"}})
    assert not at.error and not at.exception
    s, = analysis(at).sres.splines
    assert s.profile.name == "8×32×36" and s.pressure / 1e6 == pytest.approx(12.873, rel=REL)
    assert any("2. dişli mile kamalarla bağlanıyor" in w.value for w in at.warning)       # kesitin çentiği hâlâ feder yuvası
    inner = analysis(at).sres.splines[0].pressure
    choose(at, "coupling_spline_centering", "Yandan")
    assert analysis(at).sres.splines[0].pressure == pytest.approx(inner * 0.75 / 0.9, rel=1e-9)
    raw, splined = downloads["ara_mil.yaml"], snapshot(at)
    assert yaml.safe_load(raw)["splines"] == [{"name": "2. dişli kamaları", "location": 2, "hub_width_mm": 50,
                                               "p_allow_mpa": 40, "centering": "side"}]
    assert [k["location"] for k in yaml.safe_load(raw)["keys"]] == [1]
    choose(at, "coupling_joint", "Sıkı geçme")
    assert PRESS_LABELS <= set(labels(at)) and not SPLINE_LABELS & set(labels(at))
    choose(at, "coupling_joint", "Feder")
    assert value(at, "coupling_key_hub_width_mm") == "49" and "splines" not in yaml.safe_load(downloads["ara_mil.yaml"])
    edit_table(at, "steps", edited={})
    assert snapshot(at) == keyed
    edit_table(at, "steps", edited={3: {"diameter_mm": "36"}})
    choose(at, "coupling_joint", "Kamalı mil")
    assert value(at, "coupling_spline_centering") == "Yandan" and snapshot(at) == splined
    at.selectbox(key="example").set_value("ornek").run()
    upload(at, raw)
    assert snapshot(at) == splined and value(at, "coupling_joint") == "Kamalı mil"
    assert value(at, "coupling_spline_centering") == "Yandan"


def test_element_type_renames_the_splines(quick, at):
    at.selectbox(key="example").set_value("kamali_mil").run()
    choose(at, "element1", "Kasnak")
    assert value(at, "gear_spline_name") == "Kasnak kamaları"
    choose(at, "element1", "Dişli")
    assert value(at, "gear_spline_name") == "Dişli kamaları" and not at.error


def test_old_format_with_splines(quick, at, downloads):
    """Eski biçimli kamalı tasarım arayüzde açılır ve aynı biçimde kaydedilir."""
    from tests.test_yukler import design
    data = design("rijitlik-kamalı")
    upload(at, data, "eski.yaml")
    assert not at.error and analysis(at).sres.splines[0].profile.name == "6×26×30"
    assert value(at, "gear_spline_centering") == "Yandan"
    assert yaml.safe_load(downloads["eski.yaml"]) == data

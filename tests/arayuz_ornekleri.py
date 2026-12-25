"""Dişli sayfası ve sayfa geçişi testlerinin ortak parçaları (streamlit AppTest)."""
import base64
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.runtime.memory_media_file_storage import MemoryMediaFileStorage  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import gear_sizing.pipeline  # noqa: E402
import gear_sizing.step_worker  # noqa: E402
import shaft_sizing.pipeline  # noqa: E402
import shaft_sizing.step_worker  # noqa: E402
from gear_sizing.cad_model import GearModelResult  # noqa: E402
from shaft_sizing.cad_model import ModelResult  # noqa: E402
from tests.disli_ornekleri import EXAMPLES  # noqa: E402

APP = str(EXAMPLES.parents[1] / "app.py")
SHAFT, GEAR = "ui/mil.py", "ui/disli.py"
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
GEAR_PLOTS = ("Dişli çifti (enine kesit)", "Kavrama ayrıntısı", "Diş dibi kesiti")


@pytest.fixture
def quick(monkeypatch):
    """Çizimlerin yerine tek piksel. Döndürülen listeye her hesap bir kez yazılır."""
    calls = []

    def fake(kind, titles):
        def plots(design, out_dir, stem):
            calls.append(kind)
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            if getattr(design, "result", design) is None:
                return []
            path = Path(out_dir) / f"{stem}_sehim.png"
            path.write_bytes(PIXEL)
            return [(title, path) for title in titles]
        return plots
    monkeypatch.setattr(shaft_sizing.pipeline, "create_plots", fake("mil", ("Grafik",)))
    monkeypatch.setattr(gear_sizing.pipeline, "create_plots", fake("disli", GEAR_PLOTS))
    return calls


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
def fake_files(monkeypatch):
    """cadquery ve PDF çizimi gerektirmeyen dosyalar. Döndürülen sözlük: STEP'e giden veri ve modelin uyarıları."""
    seen = {"warnings": (), "data": [], "pdf_models": []}

    def shaft_step(data, path, timeout=None):
        Path(path).write_bytes(b"ISO-10303-21;\n")
        return ModelResult(Path(path), 191154e-9, 1.5006, 7850.0, ())

    def gear_step(data, path, timeout=None):
        seen["data"].append(data)
        Path(path).write_bytes(b"ISO-10303-21;\n")
        return GearModelResult(Path(path), (45978.7, 1043048.1), (0.360933, 8.18793), seen["warnings"])

    def pdf(design, images, path, model=None):
        seen["pdf_models"].append(model)
        Path(path).write_bytes(b"%PDF-1.4\n")
        return Path(path)
    monkeypatch.setattr(shaft_sizing.step_worker, "cadquery_available", lambda: True)
    monkeypatch.setattr(shaft_sizing.step_worker, "generate_step", shaft_step)
    monkeypatch.setattr(gear_sizing.step_worker, "generate_gear_step", gear_step)
    for package in (shaft_sizing.pipeline, gear_sizing.pipeline):
        monkeypatch.setattr(package, "write_pdf", pdf)
    return seen


def start(page=SHAFT):
    """Uygulama, verilen sayfada açılmış."""
    app = AppTest.from_file(APP, default_timeout=90)
    if page != SHAFT:
        app.switch_page(page)
    return ok(app.run())


def ok(at):
    assert not at.exception, at.exception
    return at


def go(at, page):
    return ok(at.switch_page(page).run())


def widget(at, field, page=GEAR):
    """Form alanı; anahtarı ön ek + ad + _rev biçimindedir."""
    key = f"{'disli_' if page == GEAR else ''}{field}_{at.session_state['disli_rev' if page == GEAR else 'rev']}"
    return next(w for w in (*at.text_input, *at.selectbox, *at.toggle, *at.text_area) if w.key == key)


def shown(at, field, page=GEAR):
    return any(w.key.rsplit("_", 1)[0] == ("disli_" if page == GEAR else "") + field
               for w in (*at.text_input, *at.selectbox, *at.toggle) if w.key)


def put(at, page=GEAR, **fields):
    """Alanları sırayla değiştirir; her değişiklik bir çalıştırmadır."""
    for field, value in fields.items():
        widget(at, field, page).set_value(value)
        ok(at.run())
    return at


def choose(at, name, page=GEAR):
    at.selectbox(key="disli_example" if page == GEAR else "example").set_value(name)
    return ok(at.run())


def upload(at, raw, name="girdi.yaml"):
    at.file_uploader[0].set_value((name, raw, "application/yaml"))
    return ok(at.run())


def press(at, key):
    at.button(key=key).click()
    return ok(at.run())


def metrics(at):
    return {m.label: m.value for m in at.metric}


def texts(at):
    return [e.value for group in (at.error, at.warning, at.info, at.success, at.caption, at.markdown) for e in group]


def verdict(at):
    return next((e.value.split(": ", 1)[1] for group in (at.error, at.warning, at.success) for e in group
                 if e.value.startswith("### GENEL SONUÇ")), None)


def tabs(at):
    return [t.label for t in at.main.tabs]


def file_names(at, page):
    folder = Path(at.session_state["tmp"].name) / {SHAFT: "mil", GEAR: "disli"}[page]
    return sorted(p.name for p in folder.rglob("*") if p.is_file())

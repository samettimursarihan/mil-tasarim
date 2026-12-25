"""Dişli STEP'inin ayrı süreci: zaman aşımı, bozuk sonuç, Türkçe hata (cadquery gerekmez)."""
import subprocess
import sys

import pytest

from gear_sizing import step_worker
from gear_sizing.cad_model import CadError
from tests.disli_ornekleri import case, changed, example

WRITE = "import sys,json,os; i,s,r = sys.argv[1:4]; "
RESULT = "{'volumes': [1000.0, 2000.0], 'masses': [0.8, 1.6], 'warnings': ['uyarı']}"
DUZ = example("duz")


def fake_worker(monkeypatch, code):
    monkeypatch.setattr(step_worker, "_worker_command",
                        lambda *paths: [sys.executable, "-c", WRITE + code, *map(str, paths)])


def test_timeout(monkeypatch, tmp_path):
    fake_worker(monkeypatch, "import time; open(s,'w').write('ISO-10303-21;'); time.sleep(60)")
    with pytest.raises(CadError, match="2 saniye içinde tamamlanamadı"):
        step_worker.generate_gear_step(DUZ, tmp_path / "a.step", timeout=2)
    assert list(tmp_path.iterdir()) == []
    assert step_worker.STEP_TIMEOUT_S == 300


def test_default_timeout_is_used(monkeypatch, tmp_path):
    fake_worker(monkeypatch, "import time; time.sleep(60)")
    monkeypatch.setattr(step_worker, "STEP_TIMEOUT_S", 1.5)
    with pytest.raises(CadError, match="1.5 saniye"):
        step_worker.generate_gear_step(DUZ, tmp_path / "a.step")


def test_exit_code_alone_does_not_decide(monkeypatch, tmp_path):
    fake_worker(monkeypatch, f"open(s,'w').write('ISO-10303-21;'); f = open(r,'w',encoding='utf-8'); json.dump({RESULT}, f); "
                             "f.close(); os._exit(139)")
    model = step_worker.generate_gear_step(DUZ, tmp_path / "a.step")
    assert (model.volumes, model.masses, model.warnings) == ((1000, 2000), (0.8, 1.6), ("uyarı",)) and model.path.is_file()


@pytest.mark.parametrize("code, message", [
    ("pass", "geçerli bir sonuç vermeden"),
    ("open(s,'w').write('ISO-10303-21;'); open(r,'w').write('{bozuk')", "geçerli bir sonuç vermeden"),
    ("json.dump({'volumes': [1.0], 'masses': [1.0, 2.0], 'warnings': []}, open(r,'w'))", "geçerli bir sonuç vermeden"),
    ("json.dump({'volumes': [1.0, 0.0], 'masses': [1.0, 2.0], 'warnings': []}, open(r,'w'))", "hacim ya da kütle geçersiz"),
    (f"json.dump({RESULT}, open(r,'w'))", "STEP dosyası oluşmadı"),
])
def test_exit_code_zero_is_not_enough(monkeypatch, tmp_path, code, message):
    target = tmp_path / "a.step"
    target.write_text("ISO-10303-21; eski dosya")
    fake_worker(monkeypatch, code)
    with pytest.raises(CadError, match=message):
        step_worker.generate_gear_step(DUZ, target)
    assert not target.exists()


@pytest.mark.parametrize("data, message", [
    (changed(DUZ, quality=3), "üretilemedi: Kalite"), (case("D14"), "hiçbir modül yetmediği"), (case("G3"), "sR ≤ 0"),
])
def test_worker_reports_turkish_errors(tmp_path, data, message):
    with pytest.raises(CadError, match=message):
        step_worker.generate_gear_step(data, tmp_path / "a.step")


def test_this_process_does_not_load_cadquery():
    code = "import sys, gear_sizing.step_worker, gear_sizing.pipeline; assert 'cadquery' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=step_worker.Path(__file__).resolve().parents[1])

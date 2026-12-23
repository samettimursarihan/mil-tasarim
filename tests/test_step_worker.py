import sys

import pytest

from shaft_sizing import step_worker
from shaft_sizing.cad_model import CadError
from tests.test_cad_input import cad_data

WRITE = "import sys,json,os; i,s,r = sys.argv[1:4]; "
RESULT = "{'volume': 1e-4, 'mass': 0.8, 'density': 7850, 'warnings': []}"


def fake_worker(monkeypatch, code):
    monkeypatch.setattr(step_worker, "_worker_command",
                        lambda *paths: [sys.executable, "-c", WRITE + code, *map(str, paths)])


def test_timeout_kills_worker(monkeypatch, tmp_path):
    fake_worker(monkeypatch, "import time; open(s,'w').write('ISO-10303-21;'); time.sleep(60)")
    target = tmp_path / "mil.step"
    with pytest.raises(CadError, match="3 saniye içinde tamamlanamadı"):
        step_worker.generate_step(cad_data(), target, timeout=3)
    assert not target.exists()


def test_default_timeout_is_120_s():
    assert step_worker.STEP_TIMEOUT_S == 120


def test_exit_code_alone_does_not_decide(monkeypatch, tmp_path):
    target = tmp_path / "mil.step"
    # Kapanışta çöken süreç: sonuç ve dosya geçerliyse başarı
    fake_worker(monkeypatch, f"open(s,'w').write('ISO-10303-21;'); json.dump({RESULT}, open(r,'w')); "
                             "sys.stdout.flush(); import gc; gc.collect(); os._exit(139)")
    model = step_worker.generate_step(cad_data(), target)
    assert model.mass == pytest.approx(0.8) and target.is_file()


@pytest.mark.parametrize("code, message", [
    ("pass", "geçerli bir sonuç vermeden"),
    ("open(s,'w').write('ISO-10303-21;'); open(r,'w').write('{bozuk')", "geçerli bir sonuç vermeden"),
    ("open(r,'w').write('[1]')", "geçerli bir sonuç vermeden"),
    (f"json.dump({RESULT}, open(r,'w'))", "STEP dosyası oluşmadı"),
    (f"open(s,'w').write('x'); json.dump({RESULT}, open(r,'w'))", "STEP dosyası oluşmadı"),
])
def test_exit_code_zero_is_not_enough(monkeypatch, tmp_path, code, message):
    target = tmp_path / "mil.step"
    target.write_text("ISO-10303-21; eski dosya")
    fake_worker(monkeypatch, code)
    with pytest.raises(CadError, match=message):
        step_worker.generate_step(cad_data(), target)
    assert not target.exists()


def test_worker_reports_turkish_error(tmp_path):
    data = cad_data()
    data["power_kw"] = 0
    with pytest.raises(CadError, match="Güç"):
        step_worker.generate_step(data, tmp_path / "mil.step")

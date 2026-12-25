"""Komut satırı: python -m gear_sizing dosya [--output-dir klasör] [--pdf] [--step]"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from gear_sizing import cad_model
from gear_sizing.__main__ import main
from gear_sizing.cad_model import CadError, GearModelResult
from gear_sizing.report import print_gear_report
from tests.disli_ornekleri import EXAMPLES, case, design

ROOT = Path(__file__).resolve().parents[1]
PLOTS = ["_cift.png", "_dis_dibi.png", "_kavrama.png"]


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    """Çıktı klasörü verilmezse 'cikti' çalışma klasöründe açılır."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def fake_step(monkeypatch):
    """STEP'i cadquery'siz yazar; kullanılan yolları tutar."""
    paths = []

    def create(inp, r, path):
        cad_model._check_buildable(inp, r)
        path.write_text("ISO-10303-21;")
        paths.append(path)
        return GearModelResult(path, (1000.0, 2000.0), (0.8, 1.6), ("deneme uyarısı",))
    monkeypatch.setattr(cad_model, "import_cadquery", lambda: None)
    monkeypatch.setattr(cad_model, "create_gear_step", create)
    return paths


def write(folder, data):
    path = folder / "çift.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return str(path)


def report(name):
    lines = []
    print_gear_report(design(case(name)), lines.append)
    return "\n".join(lines) + "\n"


def names(folder):
    return sorted(p.name for p in folder.iterdir())


@pytest.mark.parametrize("name", ["duz", "D14"])
def test_without_options_only_the_report(folder, capsys, name):
    path = write(folder, case(name))
    assert main([path]) == 0
    captured = capsys.readouterr()
    assert captured.out == report(name) and captured.err == ""
    assert names(folder) == ["çift.yaml"]


def test_output_dir_adds_the_plots(folder, capsys):
    assert main([str(EXAMPLES / "duz.yaml"), "--output-dir", "yeni/çıktı"]) == 0
    out = capsys.readouterr().out
    target = folder / "yeni" / "çıktı"
    assert names(target) == [f"duz{p}" for p in PLOTS] and names(folder) == ["yeni"]
    assert out.startswith(report("duz") + "\nPNG dosyaları:\n")
    assert out.splitlines()[-3:] == [f"  {(target / f'duz{p}').resolve()}" for p in ("_cift.png", "_kavrama.png", "_dis_dibi.png")]


def test_pdf_goes_to_the_default_folder(folder, capsys):
    pytest.importorskip("reportlab")
    assert main([str(EXAMPLES / "duz.yaml"), "--pdf"]) == 0
    assert names(folder / "cikti") == [f"duz{p}" for p in PLOTS] + ["duz_rapor.pdf"]
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == f"PDF raporu: {(folder / 'cikti' / 'duz_rapor.pdf').resolve()}" and "STEP" not in out


def test_step(folder, capsys, fake_step):
    assert main([str(EXAMPLES / "delikli.yaml"), "--step", "--output-dir", "a"]) == 0
    assert names(folder / "a") == ["delikli_cift.png", "delikli_dis_dibi.png", "delikli_disli.step", "delikli_kavrama.png"]
    path = (folder / "a" / "delikli_disli.step").resolve()
    assert capsys.readouterr().out.splitlines()[-2:] == [f"STEP modeli: {path}", "  UYARI: deneme uyarısı"]


def test_step_values_reach_the_pdf(folder, fake_step):
    pytest.importorskip("reportlab")
    fitz = pytest.importorskip("pymupdf")
    assert main([str(EXAMPLES / "duz.yaml"), "--step", "--pdf"]) == 0
    with fitz.open(folder / "cikti" / "duz_rapor.pdf") as doc:
        text = " ".join(" ".join(p.get_text() for p in doc).split())
    assert "Pinyon 1000,0 7850 0,8000 duz_disli.step Çark 2000,0 7850 1,6000 duz_disli.step" in text


@pytest.mark.parametrize("name, reason, plots", [
    ("D14", "HATA: Serideki hiçbir modül yetmediği için STEP modeli üretilemez.", []),
    ("G3", "HATA: STEP modeli üretilemez: pinyon deliği", PLOTS)])
def test_pdf_is_written_even_without_a_model(folder, capsys, fake_step, name, reason, plots):
    pytest.importorskip("reportlab")
    assert main([write(folder, case(name)), "--step", "--pdf"]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith(reason) and captured.out.startswith(report(name)) and "PDF raporu: " in captured.out
    assert names(folder / "cikti") == sorted([f"çift{p}" for p in plots] + ["çift_rapor.pdf"]) and fake_step == []
    assert ("Modül seçilemediği için çizim yok." in captured.out) == (not plots)


def test_old_files_are_not_mistaken_for_the_result(folder, capsys, fake_step):
    """Model ya da çizim üretilemiyorsa önceki çalıştırmanınkiler klasörde kalmaz."""
    assert main([write(folder, case("G1")), "--step"]) == 0
    assert names(folder / "cikti") == ["çift_cift.png", "çift_dis_dibi.png", "çift_disli.step", "çift_kavrama.png"]
    assert main([write(folder, case("G3")), "--step"]) == 1
    assert names(folder / "cikti") == ["çift_cift.png", "çift_dis_dibi.png", "çift_kavrama.png"]
    assert main([write(folder, case("D14")), "--step"]) == 1
    assert names(folder / "cikti") == []


def test_unwritable_file_is_a_turkish_error(folder, capsys):
    (folder / "dolu").write_text("klasör değil")
    assert main([str(EXAMPLES / "duz.yaml"), "--output-dir", "dolu"]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("HATA: Dosya yazılamadı: ") and "dolu" in captured.err


def test_missing_cadquery_is_told_before_the_calculation(folder, capsys, monkeypatch):
    def missing():
        raise CadError("cadquery yok")
    monkeypatch.setattr(cad_model, "import_cadquery", missing)
    assert main([str(EXAMPLES / "duz.yaml"), "--step"]) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "HATA: cadquery yok\n") and names(folder) == []


@pytest.mark.parametrize("options", [[], ["--pdf"], ["--output-dir", "a"]])
def test_input_error(folder, capsys, options):
    data = case("duz")
    data["gear_pair"]["quality"] = 3
    assert main([write(folder, data), *options]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith("HATA: Kalite") and names(folder) == ["çift.yaml"]


def test_process_with_cadquery_ends_cleanly(folder):
    pytest.importorskip("cadquery")
    proc = subprocess.run([sys.executable, "-m", "gear_sizing", str(EXAMPLES / "duz.yaml"), "--step", "--output-dir", str(folder)],
                          cwd=ROOT, capture_output=True, encoding="utf-8")
    assert (proc.returncode, proc.stderr) == (0, "") and f"STEP modeli: {folder.resolve()}" in proc.stdout
    assert (folder / "duz_disli.step").read_bytes().startswith(b"ISO-10303-21")

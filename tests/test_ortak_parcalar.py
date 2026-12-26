"""Dişli ve kayış paketlerinin ortak kullandığı denetleyici ve yazım yardımcıları; başka programın dosyasını açma.

Dişli raporlarının değişmediğini test_disli_rapor_metni.py, mil raporlarınınkini buradaki test satır satır denetler.
Mil raporu bilerek değiştiğinde tests/mil_raporlari yenilenir (önce farkı oku).
"""
from pathlib import Path

import pytest
import yaml

import belt_sizing.input_loader as belt_loader
import belt_sizing.report as belt_report
import gear_sizing.formatting as gear_formatting
import gear_sizing.input_loader as gear_loader
import gear_sizing.report as gear_report
from belt_sizing.__main__ import main as belt_main
from gear_sizing.__main__ import main as gear_main
from shaft_sizing import input_checks, text_report
from shaft_sizing.__main__ import main as shaft_main
from shaft_sizing.input_loader import load_input
from shaft_sizing.pipeline import Analysis
from tests.test_rapor_satirlari import report_lines

ROOT = Path(__file__).resolve().parents[1]
SHAFT_REPORTS = Path(__file__).with_name("mil_raporlari")
SHAFT_EXAMPLES = sorted(p.stem for p in (ROOT / "examples").glob("*.yaml"))

SHAFT = "Bu bir mil tasarımı; python -m shaft_sizing ile açın."
GEAR = "Bu bir dişli tasarımı; python -m gear_sizing ile açın."
BELT = "Bu bir kayış-kasnak tasarımı; python -m belt_sizing ile açın."


@pytest.mark.parametrize("name", ["_in_range", "_above_zero", "_at_least", "_integer", "_boolean", "_exactly_one",
                                  "_parse_report", "find_name", "read_design"])
def test_checks_are_shared(name):
    assert getattr(gear_loader, name) is getattr(belt_loader, name) is getattr(input_checks, name)


@pytest.mark.parametrize("name", ["Out", "JoinedLine", "_table", "_formula", "plain", "print_sections"])
def test_report_helpers_are_shared(name):
    assert getattr(gear_report, name) is getattr(belt_report, name) is getattr(text_report, name)


def test_old_import_paths():
    assert gear_formatting.plain is text_report.plain and gear_formatting.significant is text_report.significant


@pytest.mark.parametrize("main, path, message", [
    (shaft_main, "kayis/v.yaml", BELT), (gear_main, "kayis/duz.yaml", BELT), (shaft_main, "disli/duz.yaml", GEAR),
    (gear_main, "ornek.yaml", SHAFT), (belt_main, "ornek.yaml", SHAFT), (belt_main, "kasnak_disli.yaml", SHAFT),
    (belt_main, "disli/helis.yaml", GEAR)])
def test_file_of_another_program(main, path, message, capsys):
    assert main([str(ROOT / "examples" / path)]) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", f"HATA: {message}\n")


@pytest.mark.parametrize("main, field, message", [
    (shaft_main, "belt_drive", BELT), (gear_main, "belt_drive", BELT), (belt_main, "bearings", SHAFT),
    (belt_main, "elements", SHAFT), (belt_main, "gear_pair", GEAR)])
def test_one_field_is_enough(main, field, message, tmp_path, capsys):
    path = tmp_path / "tasarim.yaml"
    path.write_text(yaml.safe_dump({field: None, "report": {"project": "x"}}), encoding="utf-8")
    assert main([str(path)]) == 1 and message in capsys.readouterr().err


def test_every_shaft_report_is_checked():
    assert sorted(p.stem for p in SHAFT_REPORTS.iterdir()) == SHAFT_EXAMPLES


@pytest.mark.parametrize("name", SHAFT_EXAMPLES)
def test_shaft_report_text(name):
    lines = report_lines(Analysis(load_input(ROOT / "examples" / f"{name}.yaml")))
    expected = (SHAFT_REPORTS / f"{name}.txt").read_text(encoding="utf-8").splitlines()
    assert "\n".join(lines).splitlines() == expected

"""cadquery kurulu olsa da olmasa da çalışan testler."""
import subprocess
import sys

import pytest

from shaft_sizing import __main__ as cli
from shaft_sizing.cad_model import CadError, import_cadquery
from tests.test_selection import EXAMPLES


def test_missing_cadquery_message(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(sys.modules, "cadquery", None)      # import'u engeller
    with pytest.raises(CadError, match="pip install -r requirements-cad.txt"):
        import_cadquery()
    code = cli.main([str(EXAMPLES / "tasarim_cad.yaml"), "--step", "--output-dir", str(tmp_path)])
    assert code == 1
    assert "pip install -r requirements-cad.txt" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_step_requires_steps(tmp_path, capsys):
    assert cli.main([str(EXAMPLES / "ornek.yaml"), "--step", "--output-dir", str(tmp_path)]) == 1
    assert "'fatigue.steps'" in capsys.readouterr().err


def test_optional_packages_not_imported_without_flags(tmp_path):
    code = ("import sys; from shaft_sizing.__main__ import main; "
            f"c = main([r'{EXAMPLES / 'tasarim_cad.yaml'}', '--output-dir', r'{tmp_path}']); "
            "assert c == 0; assert 'cadquery' not in sys.modules and 'reportlab' not in sys.modules")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=EXAMPLES.parent, capture_output=True)
    assert {p.suffix for p in tmp_path.iterdir()} == {".png"}

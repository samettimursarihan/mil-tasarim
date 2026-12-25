"""Raporun tamamı, okunup onaylanmış metinle satır satır aynı mı?

Rapor bilerek değiştiğinde dosyalar yenilenir (önce farkı oku):
python -m gear_sizing examples/disli/duz.yaml > tests/disli_raporlari/duz.txt   (D3… için tests/disli_ornekleri.py)
"""
from pathlib import Path

import pytest

from gear_sizing.report import print_gear_report
from tests.disli_ornekleri import case, design

REPORTS = Path(__file__).with_name("disli_raporlari")
NAMES = ("duz", "helis", "modul", "delikli", "D3", "D4", "D10", "D14")


def test_every_file_is_checked():
    assert sorted(p.stem for p in REPORTS.iterdir()) == sorted(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_report_text(name):
    lines = []
    print_gear_report(design(case(name)), lines.append)
    expected = (REPORTS / f"{name}.txt").read_text(encoding="utf-8").splitlines()
    for number, (line, wanted) in enumerate(zip(lines, expected), start=1):
        assert line == wanted, f"{name}, {number}. satır"
    assert len(lines) == len(expected)

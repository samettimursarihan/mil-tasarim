"""docs/yontem_disli.md, programdaki alanlar, tablolar ve uyarılarla aynı mı?"""
import re
from pathlib import Path

from gear_sizing import design as design_module
from gear_sizing import input_loader
from gear_sizing.formatting import plain
from gear_sizing.tables import APPLICATION_FACTORS, MODULE_SERIES, QUALITY_FACTORS, materials

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "yontem_disli.md").read_text(encoding="utf-8")
ROWS = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in DOC.splitlines() if line.startswith("|")]


def test_every_input_field_is_described():
    described = set(re.findall(r"`([a-z_0-9.]+)`", DOC))
    fields = {*input_loader.REQUIRED, *input_loader.OPTIONAL} - {"tool", "safety", "lubrication"}
    blocks = {"tool.dedendum", "tool.tip_radius", "safety.root", "safety.flank", "lubrication.viscosity_40_mm2s",
              "lubrication.roughness_rz_um", *input_loader.AT_LEAST_ONE, *input_loader.POSITIVE,
              *input_loader.POSITIVE_PAIRS}
    assert fields | blocks <= described


def test_materials():
    names = {"normal": "normal", "hard": "sert", "cast": "döküm"}

    def text(values):
        low, high = map(plain, values)
        return low if low == high else f"{low}…{high}"
    for m in materials().values():
        row = [m.name, text(m.root_range), text(m.contact_range), plain(m.e_modulus / 1e3), names[m.size_class],
               "evet" if m.hardened else "–"]
        assert row in [r[1:] for r in ROWS], m.name


def test_other_tables():
    for machine, values in APPLICATION_FACTORS.items():
        assert [machine, *map(plain, values)] in ROWS
    for i, name in enumerate(("Kd", "Kh")):
        row = next(r for r in ROWS if r[0] == name)
        assert [float(v.replace(",", ".")) for v in row[1:]] == [QUALITY_FACTORS[q][i] for q in range(4, 13)]
    assert "; ".join(map(plain, MODULE_SERIES)) in DOC


def test_every_notice_is_described():
    source = Path(design_module.__file__).read_text(encoding="utf-8")
    codes = re.findall(r'Notice\((WARNING|NOTE), f?"([a-z_]+)', source)
    assert len(codes) == 13
    for kind, code in codes:
        shown = f"`{code}1`, `_2`" if code.endswith("_") else f"`{code}`"
        assert [{"WARNING": "UYARI", "NOTE": "NOT"}[kind], shown] in [r[:2] for r in ROWS], code

"""docs/yontem_kayis.md, programdaki alanlar, tablolar, sınırlar ve uyarılarla aynı mı?"""
import math
import re
from pathlib import Path

from belt_sizing import design as design_module
from belt_sizing import input_loader, report, wrap_factor
from belt_sizing.tables import (
    DIAMETERS,
    DRIVERS,
    FLAT_DIAMETERS,
    FLAT_WIDTHS,
    MACHINES,
    PITCHES,
    PROFILES,
    PULLEY_TEETH,
    TIMING_BOUNDARIES,
    TIMING_SERVICE,
    V_BOUNDARIES,
    V_MAX_FREQUENCY,
    V_MAX_SPEED,
    flat_materials,
    min_teeth,
    ratio_factor,
    service_factor,
)
from shaft_sizing.text_report import plain
from tests.kayis_ornekleri import EXAMPLE_NAMES
from tests.test_disli_belge import ROOT

DOC = (ROOT / "docs" / "yontem_kayis.md").read_text(encoding="utf-8")
ROWS = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in DOC.splitlines() if line.startswith("|")]


def exact(value):
    return f"{value:.12f}".rstrip("0").rstrip(".").replace(".", ",")


def field_rows(title):
    """`type: …` başlığının altındaki tablo: {alan: satır}"""
    part = DOC[DOC.index(title):]
    lines = part[part.index("\n|"):].lstrip("\n").split("\n\n")[0].splitlines()[2:]
    return {name: line for line in lines for name in re.findall(r"`([a-z_]+)`", line.split("|")[1])}


def test_every_input_field_is_described():
    assert set(field_rows("Üç kayış türünde ortak alanlar:")) == set(input_loader.COMMON)
    for kind, fields in input_loader.FIELDS.items():
        rows = field_rows(f"`type: {kind}`:")
        assert set(rows) == set(fields), kind
        assert {name for name, line in rows.items() if line.endswith("| zorunlu |")} >= set(
            input_loader.REQUIRED[kind]) - set(input_loader.COMMON)
    material = re.search(r"Elle girilen malzeme: `\{(.*?)\}`", DOC, re.S)[1].replace("\n", " ").split(", ")
    assert material == [*input_loader.MATERIAL_REQUIRED, *input_loader.MATERIAL_OPTIONAL]


def test_examples():
    assert re.findall(r"examples/kayis/(\w+)\.yaml", DOC) == ["v", "v_secili", "duz", "disli_kayis"]
    assert set(EXAMPLE_NAMES) == {"v", "v_secili", "duz", "disli_kayis"}


def test_service_and_flat_belts():
    for driver in DRIVERS:
        for machine in MACHINES:
            assert [driver, machine, *(plain(service_factor(driver, machine, h)) for h in (10, 16, 17))] in ROWS
    assert f"tablo değeri {plain(TIMING_SERVICE)} ile çarpılır" in DOC
    for m in flat_materials().values():
        assert [m.name, *("–" if v is None else plain(v) for v in (
            m.allowable_stress, m.bending_modulus, m.modulus, m.density, m.friction, m.max_speed, m.max_frequency))] in ROWS
    assert "]: " + "; ".join(map(str, DIAMETERS)) + "\n" in DOC and FLAT_DIAMETERS[:2] == (40, 50)
    assert "]: " + "; ".join(map(str, FLAT_WIDTHS)) + "\n" in DOC


def test_v_belts():
    for p in PROFILES.values():
        assert [p.name, *map(exact, p.k), f"{p.diameters[0]}…{p.diameters[1]}", *map(plain, (p.mass, p.spacing, p.edge,
                                                                                             p.groove))] in ROWS
    lengths = sorted({length for p in PROFILES.values() for length in p.lengths})
    table = [r for r in ROWS if r[0].isdigit()]
    assert table == [[str(v), *(plain(p.lengths[v]) if v in p.lengths else "–" for p in PROFILES.values())] for v in lengths]
    assert f"En büyük hız {plain(V_MAX_SPEED)} m/s" in DOC and f"frekansı {plain(V_MAX_FREQUENCY)} 1/s" in DOC
    phi = next(r for r in ROWS if r[0] == "φ")
    assert phi[1:] == [plain(ratio_factor(r)) for r in (1, 1.01, 1.06, 1.27, 1.58)]
    angles, values = (next(r for r in ROWS if r[0] == name)[1:] for name in ("β1 [°]", "C1"))
    assert values == [f"{wrap_factor(math.radians(int(a))):.3f}".replace(".", ",") for a in angles]


def test_timing_belts():
    for p in PITCHES.values():
        assert [p.name, *map(plain, (p.pitch, p.base_width, p.tension, p.mass, p.max_speed)),
                "; ".join(map(plain, p.widths))] in ROWS
        teeth = [min_teeth(p.name, n) for n in (899, 1199, 1799, 3599, 4799)]
        assert [p.name, *("–" if z is None else str(z) for z in teeth)] in ROWS
        assert [p.name, "; ".join(map(str, p.belts))] in ROWS and min_teeth(p.name, 4800) is None
    assert "Denenen z1: " + "; ".join(map(str, PULLEY_TEETH)) + "\n" in DOC


def test_selection_diagrams():
    for names, boundaries in ((tuple(PROFILES), V_BOUNDARIES), (tuple(PITCHES), TIMING_BOUNDARIES)):
        for low, high, points in zip(names, names[1:], boundaries, strict=False):
            assert [f"{low} / {high}", " ".join(f"({plain(n)}; {plain(p)})" for n, p in points)] in ROWS


def test_every_notice_and_problem_is_described():
    source = Path(design_module.__file__).read_text(encoding="utf-8")
    codes = re.findall(r'Notice\((WARNING|NOTE), "([a-z_]+)', source)
    assert len(codes) == 11 and len(set(codes)) == 10
    for kind, code in codes:
        assert [{"WARNING": "UYARI", "NOTE": "NOT"}[kind], f"`{code}`"] in [r[:2] for r in ROWS], code
    for code in design_module.PROBLEMS:
        assert f"`{code}`" in [r[0] for r in ROWS], code


def test_limits_in_the_text():
    low, high = design_module.DISTANCE_RANGE
    for text in (f"β1 < {plain(design_module.SMALL_WRAP)}°", f"({plain(low)}…{plain(high)})·(d1 + d2)",
                 f"%{plain(100 * design_module.MAX_DISTANCE_SHIFT)}'dan çok değişti",
                 f"%{plain(100 * design_module.MAX_RATIO_DEVIATION)}'ten çok sapıyor",
                 f"a − {plain(report.MOUNTING)}·L", f"a + {plain(report.TENSIONING)}·L"):
        assert text in DOC, text
    text = " ".join(DOC.split())
    for line in (*report.ASSUMPTIONS, report.CATALOGUE.partition(";")[0]):
        assert line.lower().removeprefix("v kayışında ") in text.lower(), line


def test_contents_and_forbidden_words():
    headings = re.findall(r"^## (.+)$", DOC, re.M)
    links = re.findall(r"^- \[(.+)\]\(#(.+)\)$", DOC, re.M)
    assert [title for title, _ in links] == headings
    for title, anchor in links:
        assert anchor == re.sub(r"[^\w\- ]", "", title.lower().replace("i̇", "i")).replace(" ", "-"), title
    assert "YAML" not in DOC

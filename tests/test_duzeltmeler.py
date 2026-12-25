"""Rapor satırları, kapsam uyarıları, çizimlerdeki yazılar ve PDF'in sayfa düzeni."""
import copy
import itertools
from functools import lru_cache

import matplotlib.pyplot as plt
import pytest

from shaft_sizing.pipeline import create_plots, write_pdf
from shaft_sizing.plotting import build_diagram_figure
from shaft_sizing.stiffness_plotting import build_deflection_figure
from tests.test_rapor_grafik import report
from tests.test_yukler import NEW_EXAMPLES, OLD_EXAMPLES, analyze, design, run, with_ratio

MISSING = " kritik kesitler listesinde yok."


# ------------------------------------------------------------------ rapor satırları

def test_negative_torque_is_in_parentheses():
    """'3·-39,79²' değil '3·(-39,79)²'."""
    text = report(run("kasnak_disli"))
    assert "x = 0,0⁻ mm: √(4·64,71² + 3·(-39,79)²) = 146,62 N·m" in text
    assert "√(4·64,71² + 3·(-39,79)²)]^(1/3)" in text
    text = report(run("ara_mil"))
    assert "√(4·(174,20 + 744,25·0,02337/8)² + 3·(-131,30)²)]^(1/3)" in text
    for name, ratio in itertools.product((*NEW_EXAMPLES, "helis", "tasarim_rijitlik"), (1, 0, -1)):
        assert "·-" not in report(run(name, ratio)) and "·−" not in report(run(name, ratio))


def test_unloaded_bearing_shows_infinity_in_the_parts_list():
    data = design("tasarim_rijitlik")
    data["gear"]["x_mm"], data["coupling"]["x_mm"] = 100, 260
    # B yatağının yükü sıfır: dişlinin yerine kuvvetsiz kaplin, ek kuvvet A yatağının üstünde
    data = {k: v for k, v in data.items() if k not in ("gear", "coupling", "keys", "stiffness")}
    data["elements"] = [{"type": "coupling", "x_mm": 100}, {"type": "coupling", "x_mm": 260}]
    data["extra_loads"] = [{"x_mm": 0, "fy_n": -500}]
    a = analyze(data)
    from shaft_sizing.selection_report import part_rows, print_parts_list
    lines = []
    print_parts_list(a.sres, lines.append)
    assert "s0=∞" in lines[2] and "Lh=∞ sa" in lines[2] and "inf" not in "\n".join(lines)
    assert "s0 = ∞" in part_rows(a.sres)[1][3]


def test_yield_line_uses_the_stress_of_its_own_case():
    """Belirleyici durum r = 1, en büyük M ise r = 0'da: satırdaki gerilme r = 1'inki olmalı."""
    text = report(run("kasnak_disli", 0))
    part = text[text.index("■ Kademe 2"):text.index("■ Kademe 3")]
    assert "= 295,0/√(35,78² + 3·12,97²) = 6,982" in part and "S_akma = Re/√(σ_e² + 3τ²), tam torkla" in part
    assert "39,37² + 3·12,97²) = 6,982" not in part
    assert "S_akma = Re/√(σ_eg² + 3τ²), tam torkla" in report(run("kasnak_disli"))        # tek durumda satır aynı


def test_slope_line_has_the_power_on_both_sides():
    text = report(run("ara_mil"))
    assert "θ_A = √((0,5867)² + (5,7337)²)·10⁻⁴ = 5,7636·10⁻⁴ rad" in text
    assert "θ_B = √((−1,6700)² + (−6,9710)²)·10⁻⁴ = 7,1683·10⁻⁴ rad" in text


# ------------------------------------------------------------------ kapsam uyarıları

FIRST = "1. aşamada bulunan kritik kesit ve M_max kesiti"


@pytest.mark.parametrize("name, ratio, expected", [
    ("ara_mil", 1, [f"{FIRST} (x = 140,0⁻ mm)", "1. dişli federi yeri (x = 60,0 mm)"]),
    ("kasnak_disli", 1, [f"{FIRST} (x = 0,0⁻ mm)", "Kasnak federi yeri (x = -65,0 mm)", "Dişli federi yeri (x = 95,0 mm)"]),
    ("tasarim_rijitlik", 1, [f"{FIRST} (x = 100,0⁺ mm)", "Kaplin federi yeri (x = 260,0 mm)"]),
    ("ara_mil", -1, [f"{FIRST} (x = 140,0⁻ mm)", "1. dişli yeri (x = 60,0 mm, burulma değişken)"]),
    ("kasnak_disli", -1, [f"{FIRST} (x = 95,0⁻ mm)", "Kasnak yeri (x = -65,0 mm, burulma değişken)"]),
    ("tasarim_rijitlik", -1, [f"{FIRST} (x = 100,0⁺ mm)", "Kaplin yeri (x = 260,0 mm, burulma değişken)"]),
])
def test_one_coverage_warning_per_position(name, ratio, expected):
    data = with_ratio(design(name), ratio)
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["name"].startswith("Kademe")]
    a = analyze(data)
    assert list(a.sres.coverage_warnings) == [text + MISSING for text in expected]
    assert [n.text for n in a.notices() if MISSING in n.text] == list(a.sres.coverage_warnings)
    assert a.overall.endswith("(eksik kesit var)")


def test_critical_section_and_largest_moment_at_different_places():
    """Kritik kesit ile M_max ayrı yerdeyse ikisi de yazılır."""
    data = design("ara_mil")
    data["elements"] = [{"type": "coupling", "x_mm": 60}, {"type": "coupling", "x_mm": 100}]
    data["extra_loads"] = [{"x_mm": 140, "fy_n": -1000}]
    data.pop("keys")
    data["fatigue"]["sections"] = [s for s in data["fatigue"]["sections"] if s["name"].startswith("Kademe")]
    a = analyze(data)
    assert a.res.critical.x != a.res.max_moment_x
    assert [w.split(" (x")[0] for w in a.sres.coverage_warnings] == ["1. aşamada bulunan kritik kesit", "M_max kesiti"]


# ------------------------------------------------------------------ çizimlerdeki yazılar

def with_load(name, x, label):
    data = copy.deepcopy(design(name))
    data.setdefault("extra_loads", []).append({"name": label, "x_mm": x, "fy_n": -150})
    return data


def crowded():
    data = with_load("ara_mil", 70, "Volan ağırlığı")
    data["extra_loads"] += [{"name": name, "x_mm": x, "fy_n": -900, "fz_n": 700}
                            for x, name in ((62, "Bir ek kuvvet"), (66, "İkinci"), (75, "Üçüncü"), (138, "Dördüncü"))]
    return data


def one_plane():
    """Bütün kuvvetler düşey: panelin ekseni ters, yazılar yine milden uzağa kayar."""
    data = with_load("ara_mil", 70, "Volan ağırlığı")
    data["elements"] = [{"type": "pulley", "x_mm": x, "diameter_mm": 200, "force_factor": 2, "pull_angle_deg": angle}
                        for x, angle in ((60, 0), (140, 180))]
    data["extra_loads"].append({"name": "Yakın", "x_mm": 63, "fy_n": 300})
    return data


DRAWN = {
    **{name: lambda name=name: design(name) for name in (*OLD_EXAMPLES, *NEW_EXAMPLES, "siki_gecme", "ara_mil-sıkı")},
    **{f"{name}, R = {ratio}": lambda name=name, ratio=ratio: with_ratio(design(name), ratio)
       for name in ("kamali_mil", "ara_mil-kamalı") for ratio in (1, 0, -1)},
    "ara_mil, x = 70": lambda: with_load("ara_mil", 70, "Volan ağırlığı"),
    "ara_mil, x = 205": lambda: with_load("ara_mil", 205, "Uç"),
    "kasnak_disli, x = 100": lambda: with_load("kasnak_disli", 100, "Volan ağırlığı"),
    "kalabalık": crowded, "tek düzlem": one_plane,
}


def crossing(items):
    """Kutuları kesişen yazı çiftleri."""
    boxes = [(t.get_text(), t.get_window_extent()) for t in items]
    return [(a, b) for (a, p), (b, q) in itertools.combinations(boxes, 2)
            if min(p.x1, q.x1) - max(p.x0, q.x0) > 0.01 and min(p.y1, q.y1) - max(p.y0, q.y0) > 0.01]


@pytest.mark.parametrize("name", DRAWN)
def test_labels_do_not_overlap(name):
    a = analyze(DRAWN[name]())
    figures = [build_diagram_figure(a.inp, a.res)]
    if a.stiff is not None:
        figures.append(build_deflection_figure(a.inp, a.stiff, a.res)[0])
    for fig in figures:
        fig.canvas.draw()
        ax = fig.axes[0]
        names = [tick.label2 for tick in ax.child_axes[0].xaxis.get_major_ticks()]
        titles = [t for t in (ax._left_title, *(ax.get_legend().get_texts() if ax.get_legend() else ())) if t.get_text()]
        assert len(names) >= 4 and crossing(names) == []
        assert not [pair for pair in crossing([*names, *titles]) if titles[0].get_text() in pair] or name in OLD_EXAMPLES
        forces = [t for t in ax.texts if t.get_text().startswith("F = ")]
        assert crossing(forces) == []
        frame = ax.get_window_extent()
        assert all(t.get_window_extent().y0 >= frame.y0 and t.get_window_extent().y1 <= frame.y1 for t in forces)
    plt.close("all")


@pytest.mark.parametrize("ratio", [1, -1])
@pytest.mark.parametrize("name", [*NEW_EXAMPLES, "helis", "zor", "siki_gecme", "ara_mil-sıkı", "kamali_mil",
                                  "ara_mil-kamalı"])
def test_largest_moment_label_stays_below_the_legend(name, ratio):
    a = run(name, ratio)
    fig = build_diagram_figure(a.inp, a.res)
    fig.canvas.draw()
    ax = fig.axes[1]
    label, = (t for t in ax.texts if t.get_text().startswith("M_max = "))
    assert label.get_window_extent().y1 <= ax.get_window_extent().y1
    assert crossing([label, *ax.get_legend().get_texts()]) == []
    plt.close(fig)


def test_only_crowded_labels_move():
    """Çakışma yoksa bütün adlar tek satırdadır; çakışınca önce verilen ad (eleman) eksene yakın kalır."""
    def heights(data):
        a = analyze(data)
        fig = build_diagram_figure(a.inp, a.res)
        fig.canvas.draw()
        ticks = fig.axes[0].child_axes[0].xaxis.get_major_ticks()
        found = {t.label2.get_text(): t.label2.get_window_extent().y0 for t in ticks}
        plt.close(fig)
        return found
    assert max(heights(design("ara_mil")).values()) - min(heights(design("ara_mil")).values()) < 3      # 'ş' kuyruğu
    moved = heights(with_load("ara_mil", 70, "Volan ağırlığı"))
    assert moved.pop("Volan ağırlığı") > max(moved.values()) + 8


# ------------------------------------------------------------------ PDF sayfa düzeni

HEADING, CALC = "başlık", "hesap"


def kind_of(span):
    """Başlıklar en az 9,5 puntoluk kalın yazıdır; tablo başlığı ve durum yazıları 7,5 puntodur."""
    if span["font"] == "DejaVuSans-Bold" and span["size"] > 9:
        return HEADING
    return CALC if "Mono" in span["font"] else "yazı"


@lru_cache(maxsize=None)
def pages(name, ratio, folder):
    """Her sayfanın içeriği yukarıdan aşağı: (üst, alt, metin, tür); şekilde metin None. Sayfa yüksekliğine oranlı."""
    fitz = pytest.importorskip("pymupdf")
    a = run(name, ratio) if name != "kademeli" and name != "ornek" else analyze(design(name))
    path = write_pdf(a, create_plots(a, folder, name), folder / f"{name}_{ratio}.pdf")
    result = []
    with fitz.open(path) as doc:
        for page in doc:
            height = page.rect.height
            items = [(i["bbox"][1] / height, i["bbox"][3] / height, None, None) for i in page.get_image_info()]
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", ()):
                    text = "".join(s["text"] for s in line["spans"])
                    if text.strip() and line["bbox"][1] < 0.94 * height:       # alt bilgi dışında
                        items.append((line["bbox"][1] / height, line["bbox"][3] / height, text.strip(),
                                      kind_of(line["spans"][0])))
            result.append(sorted(items, key=lambda i: i[:2]))
    return result


PDF_DESIGNS = [*((name, 1) for name in (*OLD_EXAMPLES, *NEW_EXAMPLES)), ("ara_mil", -1),
               ("siki_gecme", 1), ("siki_gecme", 0), ("siki_gecme", -1), ("ara_mil-sıkı", 1),
               *((name, ratio) for name in ("kamali_mil", "ara_mil-kamalı") for ratio in (1, 0, -1))]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    pytest.importorskip("reportlab")
    return tmp_path_factory.mktemp("sayfalar")


@pytest.mark.parametrize("name, ratio", PDF_DESIGNS)
def test_pages_are_filled(name, ratio, folder):
    """Kapak, son sayfa ve şekille başlayan sayfadan önceki sayfa dışında boş yer kalmaz."""
    found = pages(name, ratio, folder)
    for i, (page, following) in enumerate(zip(found[1:-1], found[2:]), start=2):
        first = following[0]
        if first[2] is None or first[2] == "E. Grafikler":
            continue
        assert max(bottom for _, bottom, *_ in page) >= 0.65, f"{i}. sayfa"


@pytest.mark.parametrize("name, ratio", PDF_DESIGNS)
def test_page_breaks_keep_lines_together(name, ratio, folder):
    found = pages(name, ratio, folder)
    for i, page in enumerate(found[1:], start=2):
        assert page[0][2] is None or page[0][2][0] not in "=≤", f"{i}. sayfa '{page[0][2]}' ile başlıyor"
        last = max(page, key=lambda item: item[1])
        assert last[3] != HEADING, f"{i}. sayfa '{last[2]}' başlığıyla bitiyor"
        assert last[2] is None or not last[2].endswith(":"), f"{i}. sayfa '{last[2]}' ile bitiyor"


@pytest.mark.parametrize("name, ratio", PDF_DESIGNS)
def test_headings_stay_with_their_content(name, ratio, folder):
    """Başlığın altında aynı sayfada en az dört hesap satırı (blok kısaysa tamamı) vardır; E, ilk şekliyle birliktedir."""
    found = pages(name, ratio, folder)
    for i, page in enumerate(found[1:], start=2):
        last = max((k for k, item in enumerate(page) if item[3] == HEADING), default=None)
        if last is not None and i < len(found) and found[i][0][3] == CALC:         # blok sonraki sayfada sürüyor
            below = page[last + 1:]
            assert len(below) >= 4 and {item[3] for item in below} == {CALC}, f"{i}. sayfa, {page[last][2]}"
        if any(item[2] == "E. Grafikler" for item in page):
            assert any(item[2] is None for item in page)
    text = [item[2] for page in found for item in page if item[2]]
    letters = [t[0] for t in text if len(t) > 3 and t[1:3] == ". " and t[0] in "ABCDEFG"]
    assert letters == sorted(letters) and {"A", "B", "C", "E", "F", "G"} <= set(letters)


def test_page_counts(folder):
    """Eski düzende 19 ve 17 sayfaydı."""
    assert len(pages("ara_mil", 1, folder)) <= 17 and len(pages("tasarim_rijitlik", 1, folder)) <= 14


def test_summary_text_is_separated_from_the_table(folder):
    """C. Özet: tablonun son satırıyla altındaki yazı arasında boşluk var."""
    items = next(page for page in pages("ara_mil", 1, folder) if any(i[2] and i[2].startswith("b1 = ") for i in page))
    k = next(k for k, i in enumerate(items) if i[2] and i[2].startswith("b1 = "))
    line = items[k][1] - items[k][0]
    assert items[k][0] - max(i[1] for i in items[:k]) > 0.5 * line

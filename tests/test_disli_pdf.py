"""Dişli PDF raporu: metinler, renkler, sayfa düzeni (delikli, D3, D4, D14)."""
import re
from pathlib import Path

import pytest

pytest.importorskip("reportlab")
fitz = pytest.importorskip("pymupdf")

from gear_sizing.cad_model import GearModelResult  # noqa: E402
from gear_sizing.pdf_report import SOURCES  # noqa: E402
from gear_sizing.pipeline import create_plots, write_pdf  # noqa: E402
from gear_sizing.report import (  # noqa: E402
    JoinedLine,
    assumption_lines,
    calculation_sections,
    print_sections,
    summary_rows,
)
from shaft_sizing.__main__ import main as shaft_main  # noqa: E402
from tests.disli_ornekleri import case, changed, design, example  # noqa: E402

NAMES = ("delikli", "D3", "D4", "D14")
GREEN, RED = "#006c10", "#b3261e"
STEP = GearModelResult(Path("cift_disli.step"), (45978.7, 1043048.1), (0.36093, 8.18793),
                       ("Girişim var; modelde dişler birbirinin içine girer.",))


def norm(text):
    return " ".join(text.split())


def squeeze(text):
    return "".join(text.split())


def make(folder, data, name="a", model=None):
    pair = design(data)
    path = write_pdf(pair, create_plots(pair, folder, name), folder / f"{name}_rapor.pdf", model)
    return pair, fitz.open(path)


def body(doc):
    """Alt bilgisiz metin."""
    return "\n".join(re.sub(r"Dişli hesap raporu\s+Sayfa \d+ / \d+\s*", "", p.get_text()) for p in doc)


def spans(page):
    return [s for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]


def box_color(doc):
    """Kapaktaki GENEL SONUÇ kutusunun rengi."""
    fills = {"#" + "".join(f"{round(255 * c):02x}" for c in d["fill"]) for d in doc[0].get_drawings() if d.get("fill")}
    assert len(fills) == 1
    return fills.pop()


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pdf")
    made = {name: make(folder, case(name), name, STEP if name == "delikli" else None) for name in NAMES}
    yield made
    for _, doc in made.values():
        doc.close()


@pytest.mark.parametrize("name", NAMES)
def test_pages_fonts_and_margins(reports, name):
    doc = reports[name][1]
    for i, page in enumerate(doc, start=1):
        text = page.get_text()
        assert f"Sayfa {i} / {len(doc)}" in text and "Dişli hesap raporu" in text and "Mil hesap raporu" not in text
        assert (round(page.rect.width), round(page.rect.height)) == (595, 842)
        assert all("DejaVuSans" in f[3] and f[1] == "ttf" for f in page.get_fonts())
        rects = [fitz.Rect(w[:4]) for w in page.get_text("words")]
        assert len(rects) > 7           # alt bilgi 7 sözcük; boş sayfa yok
        rects += [fitz.Rect(im["bbox"]) for im in page.get_image_info()]
        for r in rects:
            assert r.x0 >= 50 and r.x1 <= 595 - 50 and r.y0 >= 40 and r.y1 <= 842 - 20, (i, r)


@pytest.mark.parametrize("name", NAMES)
def test_no_heading_left_alone_at_page_bottom(reports, name):
    for i, page in enumerate(reports[name][1], start=1):
        last = max((s for s in spans(page) if s["bbox"][1] < 842 - 57), key=lambda s: s["bbox"][1])
        assert not ("Bold" in last["font"] and last["size"] > 9), (i, last["text"])


@pytest.mark.parametrize("name", NAMES)
def test_sections_are_in_order(reports, name):
    lines = [ln.strip() for ln in body(reports[name][1]).splitlines()]
    titles = [ln for ln in lines if re.fullmatch(r"[A-Z]\. \w.*", ln)]
    assert titles == ["A. Girdiler", "B. Hesaplar", "C. Özet", "D. Çizimler", "E. Varsayımlar", "F. Kaynaklar"]


@pytest.mark.parametrize("name", NAMES)
def test_every_calculation_step_is_there_once(reports, name):
    """B bölümü, rapordaki numaralı hesap bölümlerinin aynısıdır; girdiler ve özet tekrarlanmaz."""
    pair, doc = reports[name]
    lines = []
    print_sections(calculation_sections(pair), lines.append)
    text = squeeze(body(doc))
    steps = text[text.index("B.Hesaplar") + len("B.Hesaplar"):text.index("C.Özet")]
    assert steps == squeeze("".join(ln for ln in lines if not ln or set(ln) != {"-"}))
    assert ("Gerekli modül" in "".join(lines)) == (name != "D14") and "DİŞLİ ÇİFTİ HESABI" not in text


@pytest.mark.parametrize("name", [*NAMES, "modul"])
def test_tables_and_formulas_are_not_split(tmp_path, reports, name):
    pair, doc = reports[name] if name in reports else make(tmp_path, case(name))
    lines = []
    print_sections(calculation_sections(pair), lines.append)
    joined = {squeeze(ln) for ln in lines if isinstance(ln, JoinedLine)}
    assert len(joined) > 10
    for page in list(doc)[1:]:
        first = min(spans(page), key=lambda s: (round(s["bbox"][1]), s["bbox"][0]))
        row = "".join(s["text"] for s in spans(page) if abs(s["bbox"][1] - first["bbox"][1]) < 2)
        assert not any(j.startswith(squeeze(row)) for j in joined), row


@pytest.mark.parametrize("name", [*NAMES, "helis"])
def test_every_table_is_on_one_page(tmp_path, reports, name):
    """Bölünen tablonun başlık satırı sonraki sayfada yinelenir."""
    pair, doc = reports[name] if name in reports else make(tmp_path, case(name), model=STEP)
    lines = [ln.strip() for ln in body(doc).splitlines()]
    others = name in ("D4", "helis")             # yağlama ve elle girilen faktörler tablosu
    assert lines.count("Değer") == 2 + others
    formulas = 1 if pair.result is not None else 0      # B bölümündeki geometri tablosunun başlığı
    assert lines.count("Büyüklük") == 3 + others + formulas
    assert lines.count("Hacim [mm³]") == (name in ("delikli", "helis"))


def test_cover(reports):
    cover = norm(reports["delikli"][1][0].get_text())
    assert cover.startswith("Dişli Çifti Hesap Raporu Redüktör, 1. kademe Hazırlayan: Samet Timur Sarıhan Tarih: ")
    assert "GENEL SONUÇ UYGUN Uyarı sayısı: 2 (1 uyarı, 1 not) " in cover
    assert "Modül mn = 2,5 mm, genişlik b = 35 mm, eksen aralığı a = 125,000 mm" in cover and "Seçilen" not in cover
    meta = reports["delikli"][1].metadata
    assert (meta["title"], meta["author"]) == ("Dişli Çifti Hesap Raporu", "Samet Timur Sarıhan")

    cover = norm(reports["D3"][1][0].get_text())
    assert "GENEL SONUÇ YETERSİZ Uyarı sayısı: 2 (1 uyarı, 1 not)" in cover and "Hazırlayan" not in cover


def test_selected_module_on_cover(tmp_path):
    _, doc = make(tmp_path, case("modul"))
    assert "Seçilen modül mn = 4 mm, genişlik b = 76 mm, eksen aralığı a = 198,000 mm" in norm(doc[0].get_text())
    assert "Modül mn program seçer (DIN 780, 1. seri)" in norm(doc[1].get_text())


@pytest.mark.parametrize("name, status, color", [
    ("delikli", "UYGUN", GREEN), ("D3", "YETERSİZ", RED), ("D4", "YETERSİZ", RED), ("D14", "YETERSİZ", RED)])
def test_result_and_its_color(reports, name, status, color):
    pair, doc = reports[name]
    assert pair.status == status and box_color(doc) == color
    colored = [(s["text"].strip(), f"#{s['color']:06x}") for p in list(doc)[1:] for s in spans(p) if "Bold" in s["font"]
               and s["text"].strip() in ("UYGUN", "YETERSİZ")]
    assert colored[0] == (status, color)
    assert set(colored) <= {("UYGUN", GREEN), ("YETERSİZ", RED)}
    if pair.result is not None:
        assert [t for t, _ in colored[1:]] == summary_rows(pair.inp, pair.result)[-1][1:]


def test_no_module_is_still_a_report(reports):
    pair, doc = reports["D14"]
    cover, text = norm(doc[0].get_text()), norm(body(doc))
    assert "YETERSİZ Serideki hiçbir modül yetmiyor." in cover and "Uyarı sayısı" not in cover and "mn =" not in cover
    assert "2. Modül seçimi" in text and "50 786 1500,000 0,524 0,045 0,048 0,162 0,172 YETERSİZ" in text
    assert "YETERSİZ gerekçeleri • Serideki hiçbir modül yetmiyor." in text
    assert "Modül seçilemediği için çizim yok." in text and "Şekil" not in text
    assert not any(p.get_images() for p in doc) and pair.result is None


def test_input_tables(reports):
    text = norm(body(reports["delikli"][1]))
    for row in ("Güç P 11 kW", "Pinyonun devri n1 1440 d/dk", "KA = 1,5 (tablodan: elektrik motoru, orta darbeli iş makinesi)",
                "Dişlerin zorlanması tek yönde", "Hedef emniyet SFmin = 1,4, SHmin = 1,2", "Diş sayıları z1 / z2 19 / 78",
                "Helis açısı β 12°", "Kavrama açısı αn 20°", "Modül mn 2,5 mm", "Genişlik b 35 mm",
                "Eksen aralığı a 125 mm; profil kaydırma toplamını program böler", "Takım hf = 1,25, ρf = 0,375 (mn'in katı)",
                "Kalite 7 (DIN 3961)", "Malzeme 16MnCr5 16MnCr5", "620 (tabloda 620…1000) 620 (tabloda 620…1000)",
                "Delik 28 mm 42 mm", "Feder yuvası b = 8 mm, t2 = 3,3 mm (DIN 6885) b = 12 mm, t2 = 3,3 mm (DIN 6885)"):
        assert row in text, row
    assert "Yağlama ve elle girilen" not in text

    text = norm(body(reports["D4"][1]))
    for row in ("Pinyondaki tork T1 150 N·m", "Helis açısı β 0° (düz dişli)", "Eksen aralığı a 123 mm; x1 = 0,4",
                "Malzeme 42CrMo4V nitrürlü elle girildi", "Dip mukavemeti σFM [MPa] 520 (tabloda 520…740) 420 (girildi)",
                "E [GPa] / ν 206 / 0,3 173 / 0,28", "Yoğunluk ρ [kg/m³] 7850 7850", "Yüzey sertleştirilmiş sertleştirilmemiş",
                "Boyut faktörü grubu sert normal", "Delik yok yok", "Feder yuvası yok yok",
                "Yüzey pürüzlülüğü Rz 3 / 6 (pinyon / çark) µm", "KV 1,15", "KHβ 1,4", "KFα 1,3", "YNT 1,1 / 1 (pinyon / çark)",
                "ZW 1 / 1,1 (pinyon / çark)", "ZB / ZD 1"):
        assert row in text, row


def test_other_inputs(tmp_path):
    data = changed(example("duz"), reversing=True, lubrication={"viscosity_40_mm2s": 220},
                   factors={"kh_alpha": 1.3, "y_x": [1, 0.9]}, materials=["GG-25", "St60"])
    text = norm(body(make(tmp_path, data)[1]))
    for row in ("Dişlerin zorlanması iki yönde", "Yağ ν40 220 mm²/s", "KHα 1,3", "YX 1 / 0,9 (pinyon / çark)",
                "110 (tablodan)", "Yoğunluk ρ [kg/m³] 7200 7850", "Boyut faktörü grubu döküm normal"):
        assert row in text, row


@pytest.mark.parametrize("name", ["delikli", "D3", "D4"])
def test_summary(reports, name):
    pair, doc = reports[name]
    text = norm(body(doc))
    summary = text[text.index("C. Özet"):text.index("D. Çizimler")]
    for row in summary_rows(pair.inp, pair.result):
        assert " ".join(row) in summary, row
    assert ("YETERSİZ gerekçeleri" in summary) == bool(pair.result.failures)
    for item in (*pair.result.failures, *(f"{n.kind}: {n.text}" for n in pair.result.notices)):
        assert summary.count(norm(item)) == 1, item
    count = len(pair.result.notices) + (name == "delikli")
    assert f"Uyarılar ve notlar ({count})" in summary and ("Uyarı yok." in summary) == (count == 0)
    figures = text[text.index("D. Çizimler"):text.index("E. Varsayımlar")]
    assert norm(figures).count("Şekil") == 3 == sum(len(p.get_image_info()) for p in doc)
    for i, title in enumerate(("Dişli çifti (enine kesit)", "Kavrama ayrıntısı", "Diş dibi kesiti"), start=1):
        assert f"Şekil {i}. {title}" in figures


def test_step_model(reports):
    text = norm(body(reports["delikli"][1]))
    assert ("Pinyon 45978,7 7850 0,3609 cift_disli.step Çark 1043048,1 7850 8,1879 cift_disli.step") in text
    assert "UYARI: Girişim var; modelde dişler birbirinin içine girer." in text
    assert "STEP modeli" not in body(reports["D3"][1])


@pytest.mark.parametrize("name", NAMES)
def test_assumptions_and_sources(reports, name):
    pair, doc = reports[name]
    text = norm(body(doc))
    assumptions, sources = text[text.index("E. Varsayımlar"):].split("F. Kaynaklar")
    for item in assumption_lines(pair.inp):
        assert norm(item) in assumptions, item
    assert ("DIN 6885" in sources) == (name == "delikli") and "uygunluk belgesi değildir" in sources
    for word in ("DIN 3960", "DIN 3990", "ISO 6336", "IACS UR M56", "V. Temiz, Dişli Çarklar"):
        assert word in sources


def test_sources_match_the_document():
    path = Path(__file__).resolve().parents[1] / "docs" / "yontem_disli.md"
    document = norm(path.read_text(encoding="utf-8").split("## Kaynaklar")[1].replace("*", ""))
    for source in SOURCES:
        assert source in document, source


def test_names_are_escaped(tmp_path):
    data = {**example("duz"), "report": {"project": "A <b>& B", "author": "C & <i>D"}}
    data["gear_pair"]["materials"] = ["16MnCr5", {"root_strength_mpa": 620, "contact_strength_mpa": 1300}]
    cover = norm(make(tmp_path, data)[1][0].get_text())
    assert "A <b>& B Hazırlayan: C & <i>D" in cover


def test_shaft_report_keeps_its_footer(tmp_path):
    source = Path(__file__).resolve().parents[1] / "examples" / "ornek.yaml"
    assert shaft_main([str(source), "--pdf", "--output-dir", str(tmp_path)]) == 0
    with fitz.open(tmp_path / "ornek_rapor.pdf") as doc:
        for i, page in enumerate(doc, start=1):
            assert norm(page.get_text()).count(f"Mil hesap raporu Sayfa {i} / {len(doc)}") == 1
            assert "Dişli hesap raporu" not in page.get_text()

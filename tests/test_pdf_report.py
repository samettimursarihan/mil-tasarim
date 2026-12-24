import pytest
import yaml

pytest.importorskip("reportlab")
fitz = pytest.importorskip("pymupdf")

from shaft_sizing.__main__ import main  # noqa: E402
from tests.test_cad_input import HUB_WARNING, cad_data  # noqa: E402
from tests.test_selection import EXAMPLES, design_data  # noqa: E402


TORSION_NOTE = ("Burulma sabit kabul edildi. Mil sık ters dönüyor ya da dur-kalk çalışıyorsa burulma türünü "
                "değiştirin; gerçek emniyet hesaplanandan düşük olur.")


def norm(text):
    return " ".join(text.split())


def make(tmp_path, source):
    if isinstance(source, dict):
        path = tmp_path / "girdi.yaml"
        path.write_text(yaml.safe_dump(source, allow_unicode=True), encoding="utf-8")
    else:
        path = EXAMPLES / source
    assert main([str(path), "--pdf", "--output-dir", str(tmp_path)]) == 0
    return fitz.open(tmp_path / f"{path.stem}_rapor.pdf")


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    doc = make(tmp_path_factory.mktemp("pdf"), "tasarim_cad.yaml")
    yield doc
    doc.close()


@pytest.fixture(scope="module")
def text(pdf):
    return norm(" ".join(p.get_text() for p in pdf))


def test_expected_text(text):
    for ch in "ğşıİ√στβ²⁻⁺":
        assert ch in text, ch
    for s in ("d_min", "6005", "8×7×22", "6×6×28", "GENEL SONUÇ", "UYGUN", "A. Girdiler", "B. Hesaplar",
              "C. Özet", "D. Parça listesi", "E. Grafikler", "F. Varsayımlar", "G. Kaynaklar"):
        assert s in text, s
    assert "\ufffd" not in text and "■" not in text


def test_cover(pdf):
    cover = norm(pdf[0].get_text())
    assert "UYGUN" in cover and "YETERSİZ" not in cover
    assert "Uyarı sayısı: 5 (1 uyarı, 4 not)" in cover
    assert "Hazırlayan: Samet Timur Sarıhan" in cover


def test_notices_sources_and_assumptions(text):
    assert text.count(HUB_WARNING) == 1
    report = cad_data()["cad"]["report"]
    assert "Kullanıcı kabulleri" in text
    for item in report["sources"] + report["assumptions"]:
        assert norm(item) in text, item
    assert "kullanıcı tarafından sağlandı" not in text


def test_constant_torsion_note_under_fatigue_table(text):
    summary = text[text.index("C. Özet"):]
    assert text.count(TORSION_NOTE) == 1
    assert summary.index("Kritik kesitler") < summary.index(TORSION_NOTE) < summary.index("Mil hacmi ve kütlesi")


def test_swapped_bearings_are_noted(tmp_path):
    data = cad_data()
    data["bearings"] = {"a_mm": 200, "b_mm": 0}
    with make(tmp_path, data) as doc:
        assert "Uyarı sayısı: 6 (1 uyarı, 5 not)" in norm(doc[0].get_text())
        body = norm(" ".join(p.get_text() for p in doc))
    note = "Yataklar soldan sağa sıralandı: A x = 0 mm, B x = 200 mm."
    assert f"Not: {note}" in body and f"NOT: {note}" in body


def test_page_numbers_fonts_and_margins(pdf):
    for i, page in enumerate(pdf, start=1):
        assert f"Sayfa {i} / {len(pdf)}" in page.get_text()
        assert (round(page.rect.width), round(page.rect.height)) == (595, 842)
        assert all("DejaVuSans" in f[3] and f[1] == "ttf" for f in page.get_fonts())
        rects = [fitz.Rect(w[:4]) for w in page.get_text("words")]
        rects += [fitz.Rect(im["bbox"]) for im in page.get_image_info()]
        for r in rects:
            assert r.x0 >= 50 and r.x1 <= 595 - 50 and r.y0 >= 40 and r.y1 <= 842 - 20, (i, r)


def test_insufficient_and_missing_section_on_cover(tmp_path):
    data = design_data()
    data["fatigue"]["steps"][4]["diameter_mm"] = 30       # yatak B monte edilemez
    data["fatigue"]["sections"].pop()                     # kaplin federi kesiti eksik
    with make(tmp_path, data) as doc:
        assert "YETERSİZ (eksik kesit var)" in norm(doc[0].get_text())
        full = norm(" ".join(p.get_text() for p in doc))
        assert "Genel sonuç: YETERSİZ (eksik kesit var)" in full
        assert "Yatak B: monte edilemez" in full
        assert "Kaplin federi yeri (x = 260,0 mm)" in full
        assert "kullanıcı tarafından sağlandı" in full     # varsayılan kaynak ifadesi


def test_stage1_only_pdf(tmp_path):
    with make(tmp_path, "ornek.yaml") as doc:
        cover = norm(doc[0].get_text())
        assert "Uygunluk kontrolü yapılmadı" in cover and "15,34 mm" in cover
        assert "Burulma sabit kabul edildi" not in norm(" ".join(p.get_text() for p in doc))


def test_no_heading_left_alone_at_page_bottom(pdf):
    for i, page in enumerate(pdf, start=1):
        lines = [ln for b in page.get_text("dict")["blocks"] for ln in b.get("lines", [])]
        body = [ln for ln in lines if ln["bbox"][1] < 842 - 57]
        size = max(body, key=lambda ln: ln["bbox"][1])["spans"][0]
        assert not ("Bold" in size["font"] and size["size"] > 9), (i, size["text"])


def test_unmountable_part_is_failed_in_pdf_and_terminal(tmp_path, capsys):
    data = cad_data()
    data["fatigue"]["steps"][-1]["diameter_mm"] = 30
    data["cad"]["fillets"].pop()
    doc = make(tmp_path, data)
    lines = capsys.readouterr().out.splitlines()
    line = next(ln for ln in lines if ln.startswith("Yatak B") and "6005" in ln)
    result = "Seçim sonucu: UYGUN; montaj: YETERSİZ"
    assert [ln.strip() for ln in lines].count(result) == 1
    assert "monte edilemez" in line and line.rstrip().endswith("YETERSİZ")
    body = norm(" ".join(p.get_text() for p in doc))
    assert body.count(result) == 1
    parts = body[body.index("D. Parça listesi"):body.index("E. Grafikler")]
    assert parts.count("YETERSİZ") == 1 and "monte edilemez YETERSİZ" in parts
    doc.close()


def test_updated_assumptions(text):
    assert "Dış yükler zamanla değişmez; dönen milde eğilme gerilmesi tam değişken olur." in text
    assert "Yük statik olarak alınır" not in text and "yuvarlatma bölgesiyle" in text
    assert "Eğilme gerilmesi tam değişken, burulma gerilmesi sabittir." in text


def test_variable_torsion_and_simple_beam(tmp_path):
    data = yaml.safe_load((EXAMPLES / "tasarim_rijitlik.yaml").read_text(encoding="utf-8"))
    data["fatigue"]["torque_ratio"] = 0
    data["stiffness"]["shear_deformation"] = False
    with make(tmp_path, data) as doc:
        body = norm(" ".join(p.get_text() for p in doc))
    for s in ("Burulma türü dur-kalk, 0 ile T arası",
              "Not: Burulma türü: dur-kalk, 0 ile T arası. Eğilme ve burulma genliklerinin aynı anda etkidiği, "
              "çevrim sayısının sınırsız olduğu varsayılır.",
              "NOT: Burulma değişken: federin emniyet değerlerini (p_mil, p_göbek, τ) değişken yüke göre girin.",
              "burulma gerilmesi de değişkendir (dur-kalk, 0 ile T arası)",
              "βk hem eğilme hem burulma genliğine uygulanır",
              "Kayma etkisi kapalı (basit kiriş teorisi)", "Euler-Bernoulli kiriş elemanları", "29.729"):
        assert s in body, s
    for s in ("burulma gerilmesi sabittir", "Burulma sabit", "Dış yükler zamanla değişmez", "Timoshenko",
              "Kayma etkisi olmasaydı"):
        assert s not in body, s

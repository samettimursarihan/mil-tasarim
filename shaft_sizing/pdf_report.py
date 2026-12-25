"""PDF hesap raporu (reportlab, A4).

Hesap yapmaz: adımlar terminal raporu fonksiyonlarının çıktısından, tablolar sonuç
nesnelerinden alınır.
"""

from __future__ import annotations

import datetime as dt
import math
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .assembly import num_mm
from .cad_checks import CadCheckResult, Notice
from .cad_model import ModelResult
from .cad_report import print_cad_report
from .elements import element_names
from .fatigue import STATUS_FAIL, FatigueResult
from .fatigue_report import (
    SECTION_COLUMNS,
    VARIABLE_TORSION_NOTE,
    diameter_note,
    governing_note,
    print_fatigue_report,
    section_rows,
    step_diameter_text,
    torsion_name,
    torsion_note,
)
from .fatigue_tables import SURFACE_NAMES
from .models import PressFitInput, ShaftInput, ShaftResult
from .notch import KIND_SPLINE, KIND_STEP
from .report import (
    FORCE_COLUMNS,
    describe_element,
    element_role,
    fmt,
    force_rows,
    num,
    print_report,
    rotation_name,
    stage1_table,
)
from .selection import SelectionResult
from .spline import CENTERING_NAMES, step_profiles
from .selection_report import PART_COLUMNS, failure_reasons, fmt_int, part_rows, print_selection_report
from .stiffness import NOT_COMPUTED, StiffnessResult, tr_g
from .stiffness_report import (
    CRITICAL_COLUMNS,
    NO_CHECK,
    STIFFNESS_COLUMNS,
    critical_rows,
    print_stiffness_report,
    stiffness_rows,
)

MM, MPA = 1e3, 1e-6
FONT, BOLD, MONO = "DejaVuSans", "DejaVuSans-Bold", "DejaVuSansMono"
MARGIN = 20 * mm
WIDTH = A4[0] - 2 * MARGIN
CALC_SIZE = 7.8
CALC_COLUMNS = int(WIDTH / (0.6021 * CALC_SIZE))   # eş aralıklı satıra sığan karakter
SECTION_ROOM = 60 * mm       # sayfada bundan az yer kaldıysa bölüm yeni sayfada başlar
MIN_CALC_LINES = 4           # başlıkla aynı sayfada kalan en az hesap satırı

INK, MUTED, RULE = colors.HexColor("#191919"), colors.HexColor("#666666"), colors.HexColor("#cfcfcf")
HEAD_BG = colors.HexColor("#e8f1fc")
GREEN, RED, AMBER = colors.HexColor("#006c10"), colors.HexColor("#b3261e"), colors.HexColor("#9a5b00")

# Kritik kesitler özet tablosunun sütun oranları; otomatik βk hücresi iki sayı içerir ("1,66/1,34")
SECTION_WIDTHS = (1.35, 2.3, .8, .95, 1.15, 1.15, 1.3, 1.1, 1.8, 1.35, 1.15, 1.9)
SECTION_WIDTHS_AUTO = (1.3, 2.25, .8, 1.5, 1.15, 1.15, 1.15, 1.0, 1.8, 1.35, 1.1, 1.75)

DEFAULT_SOURCES = (
    "b0, b1, βk, feder ve rulman tabloları kullanıcı tarafından sağlandı.",
    "İlgili standartlar: ISO 281 (dinamik yük sayısı ve ömür), ISO 76 (statik yük sayısı), "
    "DIN 6885 (paralel kamalar). Bu rapor standartlara uygunluk belgesi değildir.",
)
AXIAL_SOURCE = ("Bileşik yükte X, Y ve e: V. Temiz, Rulmanlı Yataklar (normal boşluk); paketteki kataloğun f0 değerleri: "
                "SKF kataloğu.")
ROLLER_SOURCE = ("Silindirik makaralı rulmanlar: SKF kataloğu (paketteki kataloğun yük sayıları, gerekli en küçük yük, NU 2 "
                 "ve 3 serilerinin kaldırdığı eğim); ömür üssü ve s0 sınırı: V. Temiz, Rulmanlı Yataklar.")
PRESS_SOURCE = ("Sıkı geçme: V. Temiz, Mil-Göbek Bağlantıları; tolerans ve sapmalar ISO 286; ısıtma sıcaklığının sınırları "
                "DIN 7190.")
SPLINE_SOURCE = "Kamalı mil: profiller ISO 14; yan yüzey basıncı V. Temiz, Mil-Göbek Bağlantıları."
CONSTANT_LOAD = "Dış yükler zamanla değişmez; dönen milde eğilme gerilmesi tam değişken olur."
VARIABLE_LOAD = ("Kuvvet ve momentler iletilen en büyük torkla hesaplanır; dönen milde eğilme gerilmesi tam "
                 "değişken olur.")
CASE_LOAD = ("Dişli kuvvetleri torkla değişir. Her kontrol r = T/Tmax'ın {} değerleri için ayrı yapılır, en elverişsizi "
             "alınır; dönen milde eğilme gerilmesi tam değişken olur.")
STAGE1_ASSUMPTIONS = (
    "Yataklar basit mesnettir ve moment taşımaz.",
    "Mil, dişli ve kaplin ağırlıkları ihmal edilir. Kaplin yalnızca tork iletir.",
    "Ft yatay, Fr düşey düzlemde etkiyen tekil kuvvetlerdir. Eksenel yük yoktur.",
    "Tork dişli ile kaplin arasında sabittir; kayıplar ihmal edilir.",
    "1. aşamanın d_min değeri sabit çaplı, dolu ve çentiksiz mil içindir.",
    "Enine kesme kuvvetinin kayma gerilmesi ihmal edilir.",
)
CONSTANT_TORSION = (
    "Eğilme gerilmesi tam değişken, burulma gerilmesi sabittir.",
    "βk yalnızca eğilme genliğine uygulanır; akma kontrolüne girmez.",
)
STAGE2_ASSUMPTIONS = (
    "Smith diyagramının üst sınırı tan36° eğimli doğrudur ve σ_eAk'de kesilir.",
    "Kademe geçişinde küçük çap kullanılır.",
    "b0 ve b1 tablolarında doğrusal interpolasyon yapılır; aralık dışında uç değer kullanılır.",
)
FIXED_NOTCH = " Yuvarlatma yarıçapı βk'yi otomatik değiştirmez."
AUTO_NOTCH = ("Otomatik βk DIN 743-2'ye göre eğilme, çekme ve burulma için ayrı hesaplanır. Gerekli çap aranırken bu "
              "değerler değişmez; çap değişirse hesabı yeni ölçülerle yineleyin.")
AUTO_SOURCE = "Otomatik βk (αk formülleri, destek sayısı n, feder yuvası ve sıkı geçme değerleri): DIN 743-2."
STAGE3_ASSUMPTIONS = (
    "Rulmanlar yalnızca radyal yük taşır; ömür L10'dur, düzeltme katsayısı kullanılmaz.",
    "Rulmanların eksenel tespiti kontrol edilmez.",
    "Rulman ve göbekler elemanın konumuna ortalanır.",
    "Feder tam torku iletir; yük yan yüzeylere düzgün yayılır.",
    "Montaj kontrolü yalnızca kademe çaplarına bakar; geçme toleransları incelenmez.",
)
PRESS_ASSUMPTIONS = (
    "Sıkı geçmede mil dolu, göbek verilen dış çapta (D_G) düz halkadır; gerilmeler elastiktir.",
    "Radyal kuvvetin ve devrilme momentinin sıkı geçmedeki yüzey basıncına etkisi hesaba katılmaz.",
    "Sıkı geçmede mil ve göbek aynı sıcaklıktadır; farklı malzemelerde sıcaklığın sıkılığa etkisi hesaplanmaz.",
)
SPLINE_ASSUMPTIONS = (
    "Kamalar, kamalı kademe boyunca açılır. Dayanım ve rijitlik kamaların iç çapıyla hesaplanır.",
    "Kamalı milde otomatik βk yalnız kama diplerini kapsar; göbeğin kenar etkisi ve kama çıkışı hesaba katılmaz.",
)
ROLLER_ASSUMPTION = ("NU tipi rulman eksenel kuvvet taşımaz; mil uzayınca içinde kayar. Bu yüzden iki bileziği de eksenel "
                     "yönde tutulmalıdır.")
SHOULDER_ASSUMPTION = ("Omuz kontrolü yalnız kademe çaplarına bakar; omuz yüksekliği, segman ve somun "
                       "hesaplanmaz.")
STAGE4_ASSUMPTIONS = (
    "STEP modeli yalnızca mili içerir; toleranslar ve yüzey işaretleri modelde yoktur.",
    "Yuvarlatma uyarısı, yuvarlatma bölgesiyle (omuzdan küçük çap tarafına r kadar) kesişen rulman ve "
    "göbekler için verilir. Omuza tam değmeyen elemanda da r'den büyük pah istenir; bu güvenli taraftadır.",
)
SPLINE_MODEL_ASSUMPTION = "Kama dibi yuvarlatması ve kama çıkışı STEP modelinde yoktur."
SHEAR_MODEL = ("Rijitlik hesabı Timoshenko kiriş modelidir; kayma şekil değişimi ve kesitlerin dönme eylemsizliği "
               "hesaba katılır. Eğim, kesitin dönmesidir.")
SIMPLE_MODEL = ("Rijitlik hesabı basit kiriş (Euler-Bernoulli) modelidir; kayma şekil değişimi ve kesitlerin dönme "
                "eylemsizliği yoktur.")
STAGE5_ASSUMPTIONS = (
    "Yataklar rijit basit mesnettir. Gerçek rulman ve yatak yuvaları esnektir; bu yüzden gerçek kritik "
    "devir hesaplanandan düşük, gerçek sehim daha büyük olur.",
    "Feder yuvalarının rijitliği azaltması ve göbeklerin rijitliğe katkısı ihmal edilir.",
    "Dişli ve kaplin noktasal kütledir; bunların dönme eylemsizliği ve jiroskopik etki hesaba katılmaz.",
    "Sehim yalnızca dişli kuvvetinden hesaplanır; ağırlıkların sehmi katılmaz. Yalnız ilk üç kritik devir kontrol edilir.",
    "Burulma sınırı öneridir; aşılması yalnızca uyarı verir.",
)


@dataclass(frozen=True)
class ReportData:
    inp: ShaftInput
    res: ShaftResult
    fres: FatigueResult | None = None
    sres: SelectionResult | None = None
    cad: CadCheckResult | None = None
    model: ModelResult | None = None
    notices: tuple[Notice, ...] = ()
    images: tuple[tuple[str, Path], ...] = ()   # (başlık, dosya)
    stiff: StiffnessResult | None = None
    overall: str | None = None                  # genel sonuç; yalnızca 1. aşama varsa None


def _stage1_assumptions(d: ReportData) -> list[str]:
    inp = d.inp
    if inp.basic:
        return list(STAGE1_ASSUMPTIONS)
    kinds = [e.kind for e in inp.elements]
    items = [STAGE1_ASSUMPTIONS[0]]
    weights = "Mil ve elemanların ağırlıkları ihmal edilir" + \
        (" (ek kuvvet olarak girilenler dışında)." if inp.extra_loads else ".")
    items.append(weights + (" Kaplin yalnızca tork iletir." if "coupling" in kinds else ""))
    items.append("Kuvvetler tekildir: dişli kuvveti taksimat dairesinde, kayış kuvveti ve ek kuvvetler mil ekseninde "
                 "etkir.")
    items.append(f"Eksenel kuvvetin tamamını sabit yatak ({inp.locating}) alır; öbür yatak eksenel yönde serbesttir."
                 if d.res.has_axial else "Eksenel yük yoktur.")
    items.append("Tork iki eleman arasında sabittir; kayıplar ihmal edilir.")
    if "pulley" in kinds and inp.torque_ratio != 1:
        items.append("Kayış kuvveti ön gerilmeden gelir; tork azalsa da sabit kabul edilir.")
    if d.res.has_axial:
        items.append("Burkulma kontrol edilmez.")
    return items + list(STAGE1_ASSUMPTIONS[4:])


def _stage2_assumptions(d: ReportData) -> list[str]:
    first, transition, *rest = STAGE2_ASSUMPTIONS
    auto = [s for s in d.inp.fatigue.sections if s.auto]
    if not any(s.notch == KIND_STEP for s in auto):
        transition += FIXED_NOTCH
    return [first, transition, *([AUTO_NOTCH] if auto else []), *rest]


def _has_roller(d: ReportData) -> bool:
    return d.sres is not None and any(b.kind == "roller" for b in d.sres.bearings)


def _stage3_assumptions(d: ReportData) -> list[str]:
    items = _bearing_assumptions(d) + ([ROLLER_ASSUMPTION] if _has_roller(d) else [])
    *_, key, mounting = STAGE3_ASSUMPTIONS
    if (d.inp.press_fits or d.inp.splines) and not d.inp.keys:
        items.remove(key)
    if d.inp.press_fits:
        items.remove(mounting)
        items += ["Montaj kontrolü yalnızca kademe çaplarına bakar; sıkı geçme dışındaki geçme toleransları incelenmez.",
                  *PRESS_ASSUMPTIONS]
    return [*items, *(SPLINE_ASSUMPTIONS if d.inp.splines else ())]


def _bearing_assumptions(d: ReportData) -> list[str]:
    if d.inp.basic:
        return list(STAGE3_ASSUMPTIONS)
    axial = any(b.has_axial for b in d.sres.bearings)
    first = "Eksenel yükü yalnızca sabit yatağın rulmanı taşır; ömür L10'dur, düzeltme katsayısı kullanılmaz. X, Y ve e " \
            "normal boşluklu sabit bilyalı rulman içindir." if axial else STAGE3_ASSUMPTIONS[0]
    fixing = SHOULDER_ASSUMPTION if d.sres.supports else STAGE3_ASSUMPTIONS[1]
    return [first, "Rulman ömrü sürekli en büyük eşdeğer yükle hesaplanır.", fixing, *STAGE3_ASSUMPTIONS[2:]]


def _stage5_assumptions(d: ReportData) -> list[str]:
    if d.inp.basic:
        return list(STAGE5_ASSUMPTIONS)
    items = [*STAGE5_ASSUMPTIONS[:2],
             "Elemanlar noktasal kütledir; dönme eylemsizlikleri ve jiroskopik etki hesaba katılmaz.",
             "Sehim eleman kuvvetlerinden ve ek kuvvetlerden hesaplanır; ağırlıkların sehmi katılmaz. Yalnız ilk üç "
             "kritik devir kontrol edilir."]
    if d.inp.extra_loads:
        items.append("Ek kuvvetlerin kütlesi kritik devir hesabına katılmaz.")
    if d.res.has_axial:
        items.append("Eksenel kuvvetin sehme etkisi hesaba katılmaz.")
    return [*items, STAGE5_ASSUMPTIONS[-1]]


def _register_fonts() -> None:
    folder = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name in (FONT, BOLD, MONO):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(folder / f"{name}.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def _style(name: str, size: float, font: str = FONT, **kw) -> ParagraphStyle:
    kw.setdefault("leading", size * 1.4)
    kw.setdefault("textColor", INK)
    kw.setdefault("bulletFontName", FONT)
    return ParagraphStyle(name, fontName=font, fontSize=size, **kw)


BODY = _style("body", 9, spaceAfter=3)
SMALL = _style("small", 8, textColor=MUTED)
BULLET = _style("bullet", 9, leftIndent=12, bulletIndent=2, spaceAfter=3)
H1 = _style("h1", 15, BOLD, spaceBefore=8 * mm, spaceAfter=8, keepWithNext=1)
H2 = _style("h2", 11.5, BOLD, spaceBefore=10, spaceAfter=5, keepWithNext=1)
H3 = _style("h3", 9.5, BOLD, spaceBefore=7, spaceAfter=3, keepWithNext=1)
CELL = _style("cell", 7.5, leading=9.5)
CELL_HEAD = _style("cellhead", 7.5, BOLD, leading=9.5)
CALC = _style("calc", CALC_SIZE, MONO, leading=10.6)
CAPTION = _style("caption", 8.5, alignment=TA_CENTER, textColor=MUTED, spaceBefore=3, spaceAfter=10)


class _NumberedCanvas(Canvas):
    """Toplam sayfa sayısını bilen alt bilgi için sayfaları sonda yazar."""

    def __init__(self, *args, **kwargs):
        kwargs["initialFontName"] = FONT
        super().__init__(*args, **kwargs)
        self._pages: list[dict] = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for page in self._pages:
            self.__dict__.update(page)
            self.setFont(FONT, 8)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, 11 * mm, "Mil hesap raporu")
            self.drawRightString(A4[0] - MARGIN, 11 * mm, f"Sayfa {self._pageNumber} / {len(self._pages)}")
            super().showPage()
        super().save()


def _status_color(status: str):
    if status.startswith(STATUS_FAIL):
        return RED
    return AMBER if "eksik" in status or NOT_COMPUTED in status or status == "UYARI" else GREEN


def _status(status: str) -> str:
    return f'<font color="#{_status_color(status).hexval()[2:]}"><b>{escape(status)}</b></font>'


def _table(header: list[str], rows: list[list[str]], widths: list[float], markup: tuple[int, ...] = ()) -> Table:
    """Genişlikler oran olarak verilir. markup: hazır biçimli metin içeren sütunlar."""
    total = sum(widths)
    data = [[Paragraph(escape(h), CELL_HEAD) for h in header]]
    for row in rows:
        data.append([Paragraph(c if i in markup else escape(c), CELL) for i, c in enumerate(row)])
    table = Table(data, colWidths=[WIDTH * w / total for w in widths], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    table.spaceAfter = 6         # altındaki yazı tabloya yapışmasın
    return table


def _with_headings(headings: list[Paragraph], room: float, body) -> list:
    """Başlıklar ve gövde. Sayfada başlıklarla gövdenin ilk `room` puntosuna yer yoksa hepsi yeni sayfada başlar.

    keepWithNext gövdeyi bütün halinde taşır ve yarı boş sayfa bırakır; burada gövde bölünebilir.
    """
    for h in headings:
        h.keepWithNext = 0
        room += h.wrap(WIDTH, A4[1])[1] + h.getSpaceBefore() + h.getSpaceAfter()
    return [CondPageBreak(room), *headings, body]


def _headed_table(headings: list[Paragraph], table: Table) -> list:
    """Başlıklar tablonun ilk iki satırından ayrılmaz; uzun tablo sonraki sayfada başlık satırıyla sürer."""
    table.wrap(WIDTH, A4[1])
    return _with_headings(headings, sum(table._rowHeights[:3]), table)


def _status_or_dash(status: str) -> str:
    return NO_CHECK if status == NO_CHECK else _status(status)


def _bullets(items) -> list:
    return [Paragraph(escape(t), BULLET, bulletText="•") for t in items]


def _section(title: str) -> list:
    """Bölüm başlığı: yer varsa önceki bölümün altında, yoksa yeni sayfada."""
    return [CondPageBreak(SECTION_ROOM), Paragraph(title, H1)]


def _cover(d: ReportData) -> list:
    cad = d.inp.cad
    title = _style("title", 24, BOLD, alignment=TA_CENTER, leading=32)
    center = _style("center", 11, alignment=TA_CENTER, spaceAfter=5)
    flow: list = [Spacer(1, 45 * mm), Paragraph("Mil Hesap Raporu", title), Spacer(1, 8 * mm)]
    if cad is not None and cad.project:
        flow.append(Paragraph(f"<b>{escape(cad.project)}</b>", _style("project", 14, alignment=TA_CENTER, leading=20)))
        flow.append(Spacer(1, 4 * mm))
    if cad is not None and cad.author:
        flow.append(Paragraph(f"Hazırlayan: {escape(cad.author)}", center))
    flow.append(Paragraph(f"Tarih: {dt.date.today():%d.%m.%Y}", center))
    flow.append(Spacer(1, 18 * mm))

    if d.overall is None:
        text, color = "Uygunluk kontrolü yapılmadı (yalnızca 1. aşama)", MUTED
    else:
        text, color = d.overall, _status_color(d.overall)
    box = Table([[Paragraph("GENEL SONUÇ", _style("boxlabel", 10, alignment=TA_CENTER, textColor=colors.white))],
                 [Paragraph(escape(text), _style("box", 18, BOLD, alignment=TA_CENTER, leading=24,
                                                 textColor=colors.white))]], colWidths=[125 * mm])
    box.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT), ("BACKGROUND", (0, 0), (-1, -1), color),
                             ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    flow += [box, Spacer(1, 6 * mm)]
    warnings = sum(n.kind == "UYARI" for n in d.notices)
    notes = len(d.notices) - warnings
    flow.append(Paragraph(f"Uyarı sayısı: <b>{len(d.notices)}</b> ({warnings} uyarı, {notes} not)", center))
    flow.append(Paragraph(f"1. aşama (sabit çaplı mil): d_min = {fmt(d.res.min_diameter * MM)} mm", center))
    flow.append(PageBreak())
    return flow


def _element_rows(inp: ShaftInput) -> list[list[str]]:
    if inp.basic:
        return [["Dişli", f"x = {num_mm(inp.gear.x)} mm, d = {num_mm(inp.gear.pitch_diameter)} mm, "
                          f"α = {fmt(math.degrees(inp.gear.pressure_angle), 1)}°"],
                ["Kaplin", f"x = {num_mm(inp.coupling.x)} mm"]]
    rows = [["Dönüş yönü (sol uçtan bakınca)", rotation_name(inp)], ["Sabit yatak", inp.locating]]
    rows += [[name, f"{describe_element(e)}; {element_role(inp, i)}"]
             for i, (name, e) in enumerate(zip(element_names(inp), inp.elements))]
    for load in inp.extra_loads:
        parts = [f"{text} {fmt(value, 1)} N" for text, value in
                 (("düşey", load.fy), ("yatay", load.fz), ("eksenel", load.fa)) if value]
        rows.append([f"Ek kuvvet: {load.name}", f"x = {num_mm(load.x)} mm; {', '.join(parts)}"])
    return rows


def _press_rows(inp: ShaftInput) -> list[tuple[str, Callable[[PressFitInput], str]]]:
    """Sıkı geçme girdileri: (büyüklük, değerin yazılışı); isteğe bağlı değerler dahil."""
    return [
        ("Yer", lambda p: element_names(inp)[p.element_index]),
        ("Göbek genişliği b", lambda p: f"{num_mm(p.hub_width)} mm"),
        ("Göbek dış çapı D_G", lambda p: f"{num_mm(p.hub_outer)} mm"),
        ("Sürtünme katsayısı μ", lambda p: num(p.friction)),
        ("Kaymaya karşı emniyet k", lambda p: num(p.slip_safety)),
        ("Göbek akma sınırı", lambda p: f"{num(p.hub_yield * MPA)} MPa"),
        ("Geçme", lambda p: p.fit or "otomatik"),
        ("İstenen akma emniyeti", lambda p: num(p.yield_safety)),
        ("Rz mil / göbek", lambda p: f"{num(p.rz_shaft * 1e6)} / {num(p.rz_hub * 1e6)} µm"),
        ("Göbek E / ν", lambda p: f"{num(p.hub_e / 1e9)} GPa / {num(p.hub_poisson)}"),
        ("Göbek yoğunluğu", lambda p: f"{num(p.hub_density)} kg/m³"),
        ("Göbek ısıl genleşmesi", lambda p: f"{num(p.hub_expansion * 1e6)} µm/(m·K)"),
    ]


def _inputs(d: ReportData) -> list:
    inp = d.inp
    rows = [
        ["Güç P", f"{fmt(inp.power / 1e3, 3)} kW"],
        ["Devir n", f"{fmt(inp.omega * 60 / (2 * math.pi), 1)} d/dk"],
        ["Yatak konumları", f"A: x = {num_mm(inp.bearing_a_x)} mm, B: x = {num_mm(inp.bearing_b_x)} mm"],
        *_element_rows(inp),
        ["Akma dayanımı Re", f"{fmt(inp.yield_strength * MPA, 1)} MPa"],
        ["Emniyet katsayısı S", fmt(inp.safety_factor)],
    ]
    fat = inp.fatigue
    if fat is not None:
        m = fat.material
        rows += [["σ_eD / σ_eAk", f"{fmt(m.fatigue_strength * MPA, 1)} / {fmt(m.bending_yield * MPA, 1)} MPa"],
                 ["Rm / τ_em", f"{fmt(m.tensile_strength * MPA, 1)} / {fmt(m.shear_allowable * MPA, 1)} MPa"],
                 ["Yüzey kalitesi", SURFACE_NAMES[fat.surface]],
                 ["Burulma türü", torsion_name(fat.torque_ratio)]]
    if inp.bearing_design is not None:
        rows.append(["Hedef rulman ömrü Lh", f"{fmt_int(inp.bearing_design.life_hours)} saat"])
        if inp.bearing_design.free_bearing == "roller":
            rows.append(["Rulman türleri", f"sabit yatak {inp.locating}: sabit bilyalı; serbest yatak "
                                           f"{inp.free_bearing}: silindirik makaralı (NU)"])
    if inp.cad is not None:
        rows += [["Uç pahı", f"{num_mm(inp.cad.chamfer)} mm × 45°" if inp.cad.chamfer else "yok"],
                 ["Yoğunluk ρ", f"{fmt(inp.cad.density, 0)} kg/m³"]]
    if inp.stiffness is not None:
        st, names = inp.stiffness, element_names(inp)
        rows += [["Kayma etkisi", "hesaba katıldı" if st.shear_deformation else "kapalı (basit kiriş teorisi)"],
                 ["E / G", f"{tr_g(st.e_modulus / 1e9)} / {tr_g(st.g_modulus / 1e9)} GPa"],
                 [f"{names[0]} / {names[1].lower()} kütlesi", f"{tr_g(st.masses[0])} / {tr_g(st.masses[1])} kg"],
                 ["Rijitlikte yoğunluk", f"{tr_g(st.density)} kg/m³ ({st.density_source})"],
                 ["Sehim / eğim sınırı", f"{tr_g(st.deflection_ratio)}·l / {tr_g(st.slope_limit)} rad"],
                 ["Yasak n/n_kr bölgesi", f"{tr_g(st.critical_low)}–{tr_g(st.critical_high)}"],
                 ["Önerilen burulma sınırı", f"{tr_g(st.twist_limit)} rad/m"]]
    flow = _headed_table(_section("A. Girdiler")[1:], _table(["Büyüklük", "Değer"], rows, [1, 2]))
    if fat is not None:
        flow += _headed_table([Paragraph("Kademeler", H2)], _table(
            ["Başlangıç [mm]", "Bitiş [mm]", "Çap [mm]"],
            [[num_mm(s.start), num_mm(s.end), step_diameter_text(s.diameter, p)] for s, p in step_profiles(inp)],
            [1, 1, 1]))
        flow += _headed_table([Paragraph("Kritik kesitler", H2)], _table(
            ["Kesit", "x [mm]", "Çentik", "βk", "αk", "ηk"],
            [[s.name, num_mm(s.x), s.notch, "otomatik" if s.auto else fmt(s.beta_k),
              "–" if s.alpha_k is None else fmt(s.alpha_k), "–" if s.eta_k is None else fmt(s.eta_k)]
             for s in fat.sections], [3, 1, 3, 1, 1, 1]))
    if inp.keys:
        flow += _headed_table([Paragraph("Federler", H2)], _table(
            ["Feder", "Yer", "Göbek [mm]", "Form", "p_mil [MPa]", "p_göbek [MPa]", "τ [MPa]"],
            [[k.name, element_names(inp)[k.element_index], num_mm(k.hub_width), k.form, fmt(k.p_shaft_allow * MPA, 0),
              fmt(k.p_hub_allow * MPA, 0), fmt(k.tau_allow * MPA, 0)] for k in inp.keys],
            [3, 1.5, 1.5, 1, 1.7, 1.9, 1.3]))
    if inp.press_fits:
        flow += _headed_table([Paragraph("Sıkı geçmeler", H2)], _table(
            ["Büyüklük", *(p.name for p in inp.press_fits)],
            [[name, *(value(p) for p in inp.press_fits)] for name, value in _press_rows(inp)],
            [1.6] + [1.4] * len(inp.press_fits)))
    if inp.splines:
        flow += _headed_table([Paragraph("Kamalı miller", H2)], _table(
            ["Kamalı mil", "Yer", "Göbek [mm]", "Merkezleme", "p_em [MPa]"],
            [[s.name, element_names(inp)[s.element_index], num_mm(s.hub_width), CENTERING_NAMES[s.centering],
              num(s.p_allow * MPA)] for s in inp.splines], [3, 1.5, 1.5, 1.7, 1.7]))
    if inp.cad is not None and inp.cad.fillets:
        flow += _headed_table([Paragraph("Yuvarlatmalar", H2)], _table(
            ["x [mm]", "r [mm]"], [[num_mm(f.x), num_mm(f.radius)] for f in inp.cad.fillets], [1, 1]))
    return flow


def _wrap(line: str) -> list[str]:
    if len(line) <= CALC_COLUMNS:
        return [line]
    indent = " " * (len(line) - len(line.lstrip()) + 4)
    return textwrap.wrap(line, CALC_COLUMNS, subsequent_indent=indent, drop_whitespace=True,
                         break_on_hyphens=False)


class _CalcBlock(Preformatted):
    """Eş aralıklı hesap satırları; sayfaya yalnız bir büyüklüğün ilk satırında bölünür."""

    def __init__(self, lines: list[tuple[str, bool]]):
        """lines: (satır, sayfa bu satırla başlayabilir mi?)."""
        super().__init__("\n".join(text for text, _ in lines), CALC)
        self.marked = lines

    @classmethod
    def from_report(cls, block: list[str]) -> _CalcBlock:
        """'=' ya da '≤' ile başlayan ve alt satıra taşan satırlar üsttekinden, liste ilk öğesinden ayrılmaz."""
        marked = []
        above = ""
        for line in block:
            text = line.strip()
            free = bool(text) and text[0] not in "=≤" and not above.endswith(":")
            marked += [(part, free and i == 0) for i, part in enumerate(_wrap(line))]
            above = text
        return cls(marked)

    def first_lines(self) -> int:
        """Başlığın altında kalacak satır sayısı: en az MIN_CALC_LINES, bölünebilen ilk yere kadar."""
        return next((i for i, (_, free) in enumerate(self.marked) if i >= MIN_CALC_LINES and free), len(self.marked))

    def split(self, availWidth, availHeight):
        fits = int(availHeight / CALC.leading + 1e-6)
        cut = next((i for i in range(min(fits, len(self.marked) - 1), 0, -1) if self.marked[i][1]), 0)
        if not cut:
            if fits < 1 or not getattr(getattr(self, "_frame", None), "_atTop", False):
                return []        # sonraki sayfaya geçer
            cut = fits           # bir sayfadan uzun ve bölünecek yeri yok
        head, tail = self.marked[:cut], self.marked[cut:]
        while len(head) > 1 and not head[-1][0].strip():
            head.pop()
        return [_CalcBlock(head), _CalcBlock(tail)]


def _calc_flow(lines: list[str], headings: list[Paragraph]) -> list:
    """Terminal raporu satırlarını başlık ve eş aralıklı bloklara dönüştürür.

    headings: ilk bloğun üstüne yazılacak başlıklar; içeriğiyle aynı sayfada kalır.
    """
    flow: list = []
    headings = list(headings)
    block: list[str] = []

    def flush() -> None:
        while block and not block[-1].strip():
            block.pop()
        if block:
            body = _CalcBlock.from_report(block)
            flow.extend(_with_headings(headings, body.first_lines() * CALC.leading, body))
            headings.clear()
        block.clear()

    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if line and set(line) <= {"="} or line and set(line) == {"-"}:
            continue
        if nxt and set(nxt) == {"="} and i > 0 and set(lines[i - 1]) == {"="}:
            flush()
            headings.append(Paragraph(escape(line), H2))
        elif nxt and set(nxt) == {"-"}:
            flush()
            headings.append(Paragraph(escape(line), H3))
        elif line.startswith("■"):
            flush()
            headings.append(Paragraph(escape(line.lstrip("■ ")), H3))
        elif line.strip() or block:
            block.append(line)
    flush()
    return flow + headings


def _calculations(d: ReportData) -> list:
    flow: list = []
    stages = [lambda out: print_report(d.inp, d.res, out)]
    if d.fres is not None:
        stages.append(lambda out: print_fatigue_report(d.inp, d.fres, out, details_only=True))
    if d.sres is not None:
        stages.append(lambda out: print_selection_report(d.inp, d.sres, out, details_only=True))
    if d.model is not None or (d.cad is not None and d.cad.fillets):
        stages.append(lambda out: print_cad_report(d.cad, d.model, out, details_only=True))
    if d.stiff is not None:
        stages.append(lambda out: print_stiffness_report(d.inp, d.stiff, d.overall, out, details_only=True))
    for stage in stages:
        lines: list[str] = []
        stage(lines.append)
        flow += _calc_flow(lines, _section("B. Hesaplar")[1:] if not flow else [])
    return [CondPageBreak(SECTION_ROOM), *flow]


def _summary(d: ReportData) -> list:
    flow: list = _section("C. Özet")
    if d.overall is None:
        flow.append(Paragraph("Uygunluk kontrolü yapılmadı (yalnızca 1. aşama).", BODY))
    else:
        flow.append(Paragraph(f"Genel sonuç: {_status(d.overall)}", _style("overall", 12, spaceAfter=6)))
    reasons = failure_reasons(d.fres, d.sres, d.stiff)
    if reasons:
        flow += [Paragraph("YETERSİZ gerekçeleri", H2), *_bullets(reasons)]
    flow.append(Paragraph(f"Uyarılar ve notlar ({len(d.notices)})", H2))
    if d.notices:
        flow += [Paragraph(f"<b>{n.kind}:</b> {escape(n.text)}", BULLET, bulletText="•") for n in d.notices]
    else:
        flow.append(Paragraph("Uyarı yok.", BODY))

    if not d.inp.basic:
        flow += _headed_table(
            [Paragraph("Kuvvetler (tam torkta; artı yönler: yukarı, sağa, mil boyunca sağ uca)", H2)],
            _table(list(FORCE_COLUMNS), force_rows(d.inp, d.res), [2, 1, 1, 1, 1, 1, 1.1, 1.1, 1.2]))
    columns, row = stage1_table(d.inp, d.res)
    flow += _headed_table([Paragraph("1. aşama", H2)], _table(list(columns), [row], [1] * len(columns)))

    if d.fres is not None:
        rows = [r[:-1] + [_status(r[-1])] for r in section_rows(d.fres)]
        auto = any(s.factors is not None for s in d.fres.sections)
        flow += [*_headed_table([Paragraph("Kritik kesitler (gerilmeler MPa, çaplar mm)", H2)], _table(
            list(SECTION_COLUMNS),
            rows, list(SECTION_WIDTHS_AUTO if auto else SECTION_WIDTHS), markup=(11,))),
            *(Paragraph(escape(note), BODY) for note in (diameter_note(d.inp), governing_note(d.fres)) if note is not None),
            Paragraph(f"b1 = {fmt(d.fres.b1.value, 3)}; ön çap = {fmt(d.fres.pre_diameter * MM)} mm", SMALL),
            Paragraph(f"<b>Not:</b> {escape(torsion_note(d.inp.fatigue.torque_ratio))}", BODY)]
    if d.stiff is not None:
        positive = "sehim ve eğim: iki düzlemin bileşkesi" if d.stiff.two_planes else "sehimde artı: yük yönü"
        flow += [*_headed_table([Paragraph(f"Rijitlik ({positive})", H2)], _table(
            list(STIFFNESS_COLUMNS), [r[:-1] + [_status_or_dash(r[-1])] for r in stiffness_rows(d.stiff)],
            [3, 1.9, 2.4, 1.4, 1.3], markup=(4,))),
            Paragraph(f"Burulma sınırını sağlayan düz mil çapı: {fmt(d.stiff.twist_diameter * MM)} mm", SMALL),
            *_headed_table([Paragraph(f"Kritik devirler (n = {fmt(d.stiff.speed, 1)} d/dk)", H2)], _table(
                list(CRITICAL_COLUMNS), [r[:-1] + [_status(r[-1])] for r in critical_rows(d.stiff)],
                [1, 1.2, 1, 1.2, 1.2], markup=(4,)))]
    if d.model is not None:
        flow += _headed_table([Paragraph("Mil modeli", H2)], _table(
            ["Hacim [mm³]", "Yoğunluk [kg/m³]", "Kütle [kg]", "STEP dosyası"],
            [[fmt(d.model.volume * 1e9, 1), fmt(d.model.density, 0), fmt(d.model.mass, 4), d.model.path.name]],
            [1, 1, 1, 2]))
    elif d.inp.cad is not None:
        flow.append(Paragraph("Mil hacmi ve kütlesi hesaplanmadı (STEP modeli üretilmedi).", SMALL))
    return flow


def _parts(d: ReportData) -> list:
    if d.sres is None:
        return []
    rows = [r[:-1] + [_status(r[-1])] for r in part_rows(d.sres)]
    if not rows:
        return []
    table = _table(list(PART_COLUMNS), rows, [1.2, 1.2, 1.4, 4.2, 1.2, 1.5], markup=(5,))
    return [CondPageBreak(SECTION_ROOM), *_headed_table(_section("D. Parça listesi")[1:], table)]


def _figures(d: ReportData) -> list:
    if not d.images:
        return []
    flow: list = []
    max_h = A4[1] - 2 * MARGIN - 35 * mm
    for i, (caption, path) in enumerate(d.images, start=1):
        w, h = ImageReader(str(path)).getSize()
        scale = min(WIDTH / w, max_h / h)
        heading = [Paragraph("E. Grafikler", H1)] if i == 1 else []          # ilk şekliyle aynı sayfada
        flow.append(KeepTogether([*heading, Image(str(path), w * scale, h * scale),
                                  Paragraph(f"Şekil {i}. {escape(caption)}", CAPTION)]))
    return flow


def _assumptions_and_sources(d: ReportData) -> list:
    ratio = d.inp.fatigue.torque_ratio if d.inp.fatigue is not None else 1.0
    if ratio == 1:
        load = CONSTANT_LOAD
    elif d.inp.basic:
        load = VARIABLE_LOAD
    else:
        load = CASE_LOAD.format(", ".join(num(c.ratio) for c in d.res.cases[:-1]) + f" ve {num(d.res.cases[-1].ratio)}")
    items = [load, *_stage1_assumptions(d)]
    if d.fres is not None:
        items += CONSTANT_TORSION if ratio == 1 else (
            f"Eğilme gerilmesi tam değişkendir; burulma gerilmesi de değişkendir ({torsion_name(ratio)}).",
            VARIABLE_TORSION_NOTE,
            "βk hem eğilme hem burulma genliğine uygulanır; akma kontrolüne girmez.",
        )
        items += _stage2_assumptions(d)
    if d.sres is not None:
        items += _stage3_assumptions(d)
    if d.cad is not None or d.model is not None:
        items += STAGE4_ASSUMPTIONS + ((SPLINE_MODEL_ASSUMPTION,) if d.inp.splines else ())
    if d.stiff is not None:
        items += (SHEAR_MODEL if d.inp.stiffness.shear_deformation else SIMPLE_MODEL, *_stage5_assumptions(d))
    cad = d.inp.cad
    flow: list = [*_section("F. Varsayımlar"), Paragraph("Yöntem varsayımları", H2), *_bullets(items)]
    if cad is not None and cad.assumptions:
        flow += [Paragraph("Kullanıcı kabulleri", H2), *_bullets(cad.assumptions)]
    automatic = [s.auto for s in d.inp.fatigue.sections] if d.inp.fatigue is not None else []
    if cad is not None and cad.sources:
        sources = cad.sources
    elif automatic and all(automatic):      # βk değerlerini kullanıcı vermedi
        sources = (DEFAULT_SOURCES[0].replace(" βk,", ""), *DEFAULT_SOURCES[1:])
    else:
        sources = DEFAULT_SOURCES
    if any(automatic):
        splined = any(s.auto and s.notch == KIND_SPLINE for s in d.inp.fatigue.sections)
        sources = (*sources, AUTO_SOURCE.replace("feder yuvası ve sıkı geçme", "feder yuvası, sıkı geçme ve kamalı mil")
                   if splined else AUTO_SOURCE)
    if d.sres is not None and any(b.has_axial for b in d.sres.bearings):
        sources = (*sources, AXIAL_SOURCE)
    if _has_roller(d):
        sources = (*sources, ROLLER_SOURCE)
    if d.inp.press_fits:
        sources = (*sources, PRESS_SOURCE)
    if d.inp.splines:
        sources = (*sources, SPLINE_SOURCE)
    flow += [*_section("G. Kaynaklar"), *_bullets(sources)]
    return flow


def create_pdf(data: ReportData, path: str | Path) -> Path:
    """Raporu yazar ve dosya yolunu döndürür."""
    _register_fonts()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cad = data.inp.cad
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=MARGIN, title="Mil Hesap Raporu",
                            author=cad.author if cad is not None else "", initialFontName=FONT)
    story = (_cover(data) + _inputs(data) + _calculations(data) + _summary(data) + _parts(data)
             + _figures(data) + _assumptions_and_sources(data))
    doc.build(story, canvasmaker=_NumberedCanvas)
    return path

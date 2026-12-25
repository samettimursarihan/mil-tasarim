"""PDF raporlarının ortak parçaları (reportlab, A4): yazı tipi, stiller, tablolar, hesap blokları, sayfa numarası.

Mil raporu (shaft_sizing.pdf_report) ve dişli raporu (gear_sizing.pdf_report) bunları kullanır.
"""

from __future__ import annotations

import datetime as dt
import textwrap
from collections.abc import Iterable, Sequence
from functools import partial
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

from .fatigue import STATUS_FAIL
from .stiffness import NOT_COMPUTED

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


def register_fonts() -> None:
    folder = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name in (FONT, BOLD, MONO):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(folder / f"{name}.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def style(name: str, size: float, font: str = FONT, **kw) -> ParagraphStyle:
    kw.setdefault("leading", size * 1.4)
    kw.setdefault("textColor", INK)
    kw.setdefault("bulletFontName", FONT)
    return ParagraphStyle(name, fontName=font, fontSize=size, **kw)


BODY = style("body", 9, spaceAfter=3)
SMALL = style("small", 8, textColor=MUTED)
BULLET = style("bullet", 9, leftIndent=12, bulletIndent=2, spaceAfter=3)
H1 = style("h1", 15, BOLD, spaceBefore=8 * mm, spaceAfter=8, keepWithNext=1)
H2 = style("h2", 11.5, BOLD, spaceBefore=10, spaceAfter=5, keepWithNext=1)
H3 = style("h3", 9.5, BOLD, spaceBefore=7, spaceAfter=3, keepWithNext=1)
CELL = style("cell", 7.5, leading=9.5)
CELL_HEAD = style("cellhead", 7.5, BOLD, leading=9.5)
CALC = style("calc", CALC_SIZE, MONO, leading=10.6)
CAPTION = style("caption", 8.5, alignment=TA_CENTER, textColor=MUTED, spaceBefore=3, spaceAfter=10)


class NumberedCanvas(Canvas):
    """Toplam sayfa sayısını bilen alt bilgi için sayfaları sonda yazar."""

    def __init__(self, *args, footer: str, **kwargs):
        kwargs["initialFontName"] = FONT
        super().__init__(*args, **kwargs)
        self._footer = footer
        self._pages: list[dict] = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for page in self._pages:
            self.__dict__.update(page)
            self.setFont(FONT, 8)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, 11 * mm, self._footer)
            self.drawRightString(A4[0] - MARGIN, 11 * mm, f"Sayfa {self._pageNumber} / {len(self._pages)}")
            super().showPage()
        super().save()


def status_color(status: str):
    if status.startswith(STATUS_FAIL):
        return RED
    return AMBER if "eksik" in status or NOT_COMPUTED in status or status == "UYARI" else GREEN


def status_markup(status: str) -> str:
    return f'<font color="#{status_color(status).hexval()[2:]}"><b>{escape(status)}</b></font>'


def table(header: list[str], rows: list[list[str]], widths: list[float], markup: tuple[int, ...] = ()) -> Table:
    """Genişlikler oran olarak verilir. markup: hazır biçimli metin içeren sütunlar."""
    total = sum(widths)
    data = [[Paragraph(escape(h), CELL_HEAD) for h in header]]
    for row in rows:
        data.append([Paragraph(c if i in markup else escape(c), CELL) for i, c in enumerate(row)])
    made = Table(data, colWidths=[WIDTH * w / total for w in widths], repeatRows=1, hAlign="LEFT")
    made.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    made.spaceAfter = 6         # altındaki yazı tabloya yapışmasın
    return made


def with_headings(headings: list[Paragraph], room: float, body) -> list:
    """Başlıklar ve gövde. Sayfada başlıklarla gövdenin ilk `room` puntosuna yer yoksa hepsi yeni sayfada başlar.

    keepWithNext gövdeyi bütün halinde taşır ve yarı boş sayfa bırakır; burada gövde bölünebilir.
    """
    for h in headings:
        h.keepWithNext = 0
        room += h.wrap(WIDTH, A4[1])[1] + h.getSpaceBefore() + h.getSpaceAfter()
    return [CondPageBreak(room), *headings, body]


def headed_table(headings: list[Paragraph], body: Table, whole: bool = False) -> list:
    """Başlıklar tablonun ilk iki satırından ayrılmaz; uzun tablo sonraki sayfada başlık satırıyla sürer.

    whole: bir sayfaya sığan tablo bölünmez, yer yoksa yeni sayfada başlar.
    """
    body.wrap(WIDTH, A4[1])
    return with_headings(headings, sum(body._rowHeights if whole else body._rowHeights[:3]), body)


def bullets(items) -> list:
    return [Paragraph(escape(t), BULLET, bulletText="•") for t in items]


def section(title: str) -> list:
    """Bölüm başlığı: yer varsa önceki bölümün altında, yoksa yeni sayfada."""
    return [CondPageBreak(SECTION_ROOM), Paragraph(title, H1)]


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
        """'=' ya da '≤' ile başlayan ve alt satıra taşan satırlar üsttekinden, liste ilk öğesinden, `joined` işaretli
        satır üstündekinden ayrılmaz."""
        marked = []
        above = ""
        for line in block:
            text = line.strip()
            free = bool(text) and text[0] not in "=≤" and not above.endswith(":") and not getattr(line, "joined", False)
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


def calc_flow(lines: list[str], headings: list[Paragraph]) -> list:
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
            flow.extend(with_headings(headings, body.first_lines() * CALC.leading, body))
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


def cover(title: str, project: str, author: str, result: str, color, lines: Sequence[str]) -> list:
    """Kapak: başlık, proje, hazırlayan, tarih, GENEL SONUÇ kutusu ve altındaki satırlar (hazır biçimli)."""
    center = style("center", 11, alignment=TA_CENTER, spaceAfter=5)
    flow: list = [Spacer(1, 45 * mm), Paragraph(title, style("title", 24, BOLD, alignment=TA_CENTER, leading=32)),
                  Spacer(1, 8 * mm)]
    if project:
        flow.append(Paragraph(f"<b>{escape(project)}</b>", style("project", 14, alignment=TA_CENTER, leading=20)))
        flow.append(Spacer(1, 4 * mm))
    if author:
        flow.append(Paragraph(f"Hazırlayan: {escape(author)}", center))
    flow.append(Paragraph(f"Tarih: {dt.date.today():%d.%m.%Y}", center))
    flow.append(Spacer(1, 18 * mm))
    box = Table([[Paragraph("GENEL SONUÇ", style("boxlabel", 10, alignment=TA_CENTER, textColor=colors.white))],
                 [Paragraph(escape(result), style("box", 18, BOLD, alignment=TA_CENTER, leading=24,
                                                  textColor=colors.white))]], colWidths=[125 * mm])
    box.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT), ("BACKGROUND", (0, 0), (-1, -1), color),
                             ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return [*flow, box, Spacer(1, 6 * mm), *(Paragraph(line, center) for line in lines), PageBreak()]


def notice_count(notices: Sequence) -> str:
    """Kapaktaki uyarı satırı; her öğenin `kind` alanı UYARI ya da NOT'tur."""
    warnings = sum(n.kind == "UYARI" for n in notices)
    return f"Uyarı sayısı: <b>{len(notices)}</b> ({warnings} uyarı, {len(notices) - warnings} not)"


def notice_flow(notices: Sequence) -> list:
    flow: list = [Paragraph(f"Uyarılar ve notlar ({len(notices)})", H2)]
    if not notices:
        return [*flow, Paragraph("Uyarı yok.", BODY)]
    return flow + [Paragraph(f"<b>{n.kind}:</b> {escape(n.text)}", BULLET, bulletText="•") for n in notices]


def figures(title: str, images: Iterable[tuple[str, Path]]) -> list:
    """(başlık, dosya) çiftlerinden numaralı şekiller; bölüm başlığı ilk şekliyle aynı sayfadadır."""
    flow: list = []
    max_h = A4[1] - 2 * MARGIN - 35 * mm
    for i, (caption, path) in enumerate(images, start=1):
        w, h = ImageReader(str(path)).getSize()
        scale = min(WIDTH / w, max_h / h)
        heading = [Paragraph(title, H1)] if i == 1 else []
        flow.append(KeepTogether([*heading, Image(str(path), w * scale, h * scale),
                                  Paragraph(f"Şekil {i}. {escape(caption)}", CAPTION)]))
    return flow


def build_pdf(path: str | Path, story: list, title: str, author: str, footer: str) -> Path:
    """Belgeyi yazar ve dosya yolunu döndürür. footer: her sayfanın solundaki alt bilgi."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=MARGIN, title=title, author=author, initialFontName=FONT)
    doc.build(story, canvasmaker=partial(NumberedCanvas, footer=footer))
    return path

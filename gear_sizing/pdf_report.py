"""Dişli çiftinin PDF hesap raporu (reportlab, A4).

Hesap yapmaz: adımlar terminal raporunun bölümlerinden, tablolar sonuç nesnelerinden alınır.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

from reportlab.platypus import CondPageBreak, Paragraph, Table

from shaft_sizing.pdf_base import (
    BODY,
    H2,
    SECTION_ROOM,
    build_pdf,
    bullets,
    calc_flow,
    cover,
    figures,
    headed_table,
    notice_count,
    notice_flow,
    register_fonts,
    section,
    status_color,
    status_markup,
    style,
    table,
)
from shaft_sizing.report import fmt

from .body import keyway_size
from .formatting import plain
from .models import WARNING, GearDesign, GearMaterial, GearPairInput, Notice
from .report import (
    NAMES,
    NO_MODULE,
    SIZE_CLASS_NAMES,
    SUMMARY_COLUMNS,
    application_text,
    assumption_lines,
    calculation_sections,
    exact_deg,
    hand_text,
    print_sections,
    summary_rows,
)

if TYPE_CHECKING:
    from .cad_model import GearModelResult

FACTOR_NAMES = {
    "kv": "KV", "kh_beta": "KHβ", "kf_beta": "KFβ", "kh_alpha": "KHα", "kf_alpha": "KFα", "z_l": "ZL", "z_v": "ZV",
    "z_r": "ZR", "y_nt": "YNT", "y_delta_rel": "YδrelT", "y_r_rel": "YRrelT", "y_x": "YX", "z_nt": "ZNT", "z_w": "ZW",
    "z_x": "ZX", "z_bd": "ZB / ZD",
}
SOURCES = (
    "DIN 3960 (geometri), DIN 3961 (kalite), DIN 3990 (mukavemet), DIN 780 (modül serisi)",
    "ISO 6336-1, -2, -3",
    "IACS UR M56, Marine gears – load capacity of involute parallel axis spur and helical gears (açık erişim): KV, KFβ, ZL, "
    "ZV, ZR, ZB/ZD, YX, YB",
    "DIN 6885 (feder yuvası ölçüleri)",
    "V. Temiz, Dişli Çarklar: KA, malzeme değerleri, genişlik oranı sınırları, KHα ve KFα",
)
DISCLAIMER = "Bu rapor standartlara uygunluk belgesi değildir."
Rows = list[list[str]]


def _whole_table(headings: list[Paragraph], body: Table) -> list:
    return headed_table(headings, body, whole=True)


def _pair(values: tuple[float, float]) -> str:
    return plain(values[0]) if values[0] == values[1] else f"{plain(values[0])} / {plain(values[1])} (pinyon / çark)"


def _load_rows(inp: GearPairInput) -> Rows:
    load = ["Güç P", f"{plain(inp.power_kw)} kW"] if inp.torque is None else \
        ["Pinyondaki tork T1", f"{plain(inp.torque / 1e3)} N·m"]
    return [load, ["Pinyonun devri n1", f"{plain(inp.speed_rpm)} d/dk"],
            ["Uygulama faktörü", application_text(inp)],
            ["Dişlerin zorlanması", "iki yönde" if inp.reversing else "tek yönde"],
            ["Hedef emniyet", f"SFmin = {plain(inp.root_safety)}, SHmin = {plain(inp.flank_safety)}"]]


def _geometry_rows(inp: GearPairInput) -> Rows:
    rows = [["Diş sayıları z1 / z2", f"{inp.teeth[0]} / {inp.teeth[1]}"],
            ["Helis açısı β", f"{exact_deg(inp.helix_angle)} {hand_text(inp)}" if inp.helix_angle else "0° (düz dişli)"],
            ["Kavrama açısı αn", exact_deg(inp.pressure_angle)],
            ["Modül mn", "program seçer (DIN 780, 1. seri)" if inp.module is None else f"{plain(inp.module)} mm"],
            ["Genişlik b", f"{plain(inp.width)} mm"] if inp.width_ratio is None else
            ["Genişlik oranı ψ = b/(π·mn)", plain(inp.width_ratio)]]
    if inp.center_distance is None:
        rows.append(["Profil kaydırma x1 / x2", f"{plain(inp.profile_shift[0])} / {plain(inp.profile_shift[1])}"])
    else:
        share = "profil kaydırma toplamını program böler" if inp.pinion_shift is None else f"x1 = {plain(inp.pinion_shift)}"
        rows.append(["Eksen aralığı a", f"{plain(inp.center_distance)} mm; {share}"])
    return [*rows, ["Takım", f"hf = {plain(inp.tool.dedendum)}, ρf = {plain(inp.tool.tip_radius)} (mn'in katı)"],
            ["Kalite", f"{inp.quality} (DIN 3961)"]]


def _other_rows(inp: GearPairInput) -> Rows:
    """Yağlama ve elle girilen faktörler; girilmediyse boş."""
    rows = []
    if inp.lubrication.viscosity_40 is not None:
        rows.append(["Yağ ν40", f"{plain(inp.lubrication.viscosity_40)} mm²/s"])
    if inp.lubrication.roughness is not None:
        rows.append(["Yüzey pürüzlülüğü Rz", f"{_pair(inp.lubrication.roughness)} µm"])
    for field, name in FACTOR_NAMES.items():
        value = getattr(inp.factors, field)
        if value is not None:
            rows.append([name, _pair(value) if isinstance(value, tuple) else plain(value)])
    return rows


def _strength(m: GearMaterial, value: float, interval: tuple[float, float] | None) -> str:
    if interval is None:
        return f"{plain(value)} (girildi)"
    low, high = interval
    return f"{plain(value)} (tabloda {plain(low)}…{plain(high)})" if high > low else f"{plain(value)} (tablodan)"


def _gear_rows(inp: GearPairInput) -> Rows:
    """İki dişlinin malzemesi ve deliği."""
    def row(name: str, value) -> list[str]:
        return [name, *(value(m) for m in inp.materials)]

    def keyway(i: int) -> str:
        if not inp.keyway[i]:
            return "yok"
        width, depth = keyway_size(inp.bore[i])
        return f"b = {plain(width)} mm, t2 = {plain(depth)} mm (DIN 6885)"
    return [
        row("Malzeme", lambda m: m.name),
        row("Dip mukavemeti σFM [MPa]", lambda m: _strength(m, m.root_strength, m.root_range)),
        row("Yüzey mukavemeti pHlim [MPa]", lambda m: _strength(m, m.contact_strength, m.contact_range)),
        row("E [GPa] / ν", lambda m: f"{plain(m.e_modulus / 1e3)} / {plain(m.poisson)}"),
        row("Yoğunluk ρ [kg/m³]", lambda m: plain(m.density)),
        row("Yüzey", lambda m: "sertleştirilmiş" if m.hardened else "sertleştirilmemiş"),
        row("Boyut faktörü grubu", lambda m: SIZE_CLASS_NAMES[m.size_class]),
        ["Delik", *(f"{plain(bore)} mm" if bore else "yok" for bore in inp.bore)],
        ["Feder yuvası", *(keyway(i) for i in (0, 1))],
    ]


def _inputs(inp: GearPairInput) -> list:
    columns = ["Büyüklük", "Değer"]
    flow = _whole_table([*section("A. Girdiler")[1:], Paragraph("Yük ve emniyet", H2)],
                        table(columns, _load_rows(inp), [1, 2]))
    flow += _whole_table([Paragraph("Dişli çifti", H2)], table(columns, _geometry_rows(inp), [1, 2]))
    flow += _whole_table([Paragraph("Malzeme ve delik", H2)], table(list(SUMMARY_COLUMNS), _gear_rows(inp), [1.2, 1.6, 1.6]))
    others = _other_rows(inp)
    if others:
        flow += _whole_table([Paragraph("Yağlama ve elle girilen faktörler", H2)], table(columns, others, [1, 2]))
    return flow


def _calculations(design: GearDesign) -> list:
    lines: list[str] = []
    print_sections(calculation_sections(design), lines.append)
    return [CondPageBreak(SECTION_ROOM), *calc_flow(lines, section("B. Hesaplar")[1:])]


def _summary(design: GearDesign, notices: tuple[Notice, ...], model: GearModelResult | None) -> list:
    r = design.result
    flow: list = [*section("C. Özet"),
                  Paragraph(f"Genel sonuç: {status_markup(design.status)}", style("overall", 12, spaceAfter=6))]
    reasons = (NO_MODULE,) if r is None else r.failures
    if reasons:
        flow += [Paragraph("YETERSİZ gerekçeleri", H2), *bullets(reasons)]
    if r is None:
        return [*flow, Paragraph("Denenen modüllerin emniyetleri B bölümündeki tablodadır.", BODY)]
    flow += notice_flow(notices)
    *rows, (name, *statuses) = summary_rows(design.inp, r)       # yalnız son satır (Durum) renkli
    rows = [[escape(cell) for cell in row] for row in rows]
    title = f"Özet tablo (mn = {plain(r.module)} mm, b = {plain(r.width)} mm, a = {fmt(r.center_distance, 3)} mm)"
    body = table(list(SUMMARY_COLUMNS), [*rows, [name, *map(status_markup, statuses)]], [1.2, 1.6, 1.6], markup=(0, 1, 2))
    flow += _whole_table([Paragraph(title, H2)], body)
    if model is not None:
        flow += _whole_table([Paragraph("STEP modeli", H2)], table(
            ["Dişli", "Hacim [mm³]", "Yoğunluk [kg/m³]", "Kütle [kg]", "STEP dosyası"],
            [[gear, fmt(volume, 1), plain(m.density), fmt(mass, 4), model.path.name]
             for gear, volume, m, mass in zip(NAMES, model.volumes, design.inp.materials, model.masses)],
            [1, 1.2, 1.3, 1, 2]))
    return flow


def _drawings(design: GearDesign, images: tuple[tuple[str, Path], ...]) -> list:
    title = "D. Çizimler"
    if images:
        return figures(title, images)
    text = "Modül seçilemediği için çizim yok." if design.result is None else "Çizim eklenmedi."
    return [*section(title), Paragraph(text, BODY)]


def _sources(inp: GearPairInput) -> Iterator[str]:
    for source in SOURCES:
        if any(inp.keyway) or not source.startswith("DIN 6885"):
            yield source
    yield DISCLAIMER


def create_gear_pdf(design: GearDesign, images: tuple[tuple[str, Path], ...], path: str | Path,
                    model: GearModelResult | None = None) -> Path:
    """Raporu yazar ve dosya yolunu döndürür. images: (başlık, dosya)."""
    register_fonts()
    inp, r = design.inp, design.result
    notices: tuple[Notice, ...] = ()
    if r is None:
        lines = [NO_MODULE]
    else:
        notices = (*r.notices, *(Notice(WARNING, "step", text) for text in (model.warnings if model is not None else ())))
        chosen = "Seçilen modül" if inp.module is None else "Modül"
        lines = [notice_count(notices), f"{chosen} mn = {plain(r.module)} mm, genişlik b = {plain(r.width)} mm, eksen aralığı "
                                        f"a = {fmt(r.center_distance, 3)} mm"]
    title = "Dişli Çifti Hesap Raporu"
    story = [*cover(title, inp.project, inp.author, design.status, status_color(design.status), lines),
             *_inputs(inp), *_calculations(design), *_summary(design, notices, model), *_drawings(design, images),
             *section("E. Varsayımlar"), *bullets(assumption_lines(inp)),
             *section("F. Kaynaklar"), *bullets(_sources(inp))]
    return build_pdf(path, story, title, inp.author, "Dişli hesap raporu")

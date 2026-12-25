"""Dişli çifti sayfası. Yalnızca girdi toplar ve sonuç gösterir; hesaplar gear_sizing paketindedir."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from gear_sizing import form_data as gfd
from gear_sizing import step_worker
from gear_sizing.cad_model import step_problem
from gear_sizing.design import design_pair
from gear_sizing.formatting import plain as number
from gear_sizing.input_loader import parse_gear_input
from gear_sizing.models import WARNING, GearDesign, GearPairInput, GearPairResult
from gear_sizing.pipeline import create_plots, write_pdf
from gear_sizing.report import (
    NO_MODULE,
    SUMMARY_COLUMNS,
    assumption_lines,
    calculation_sections,
    candidate_columns,
    candidate_rows,
    summary_rows,
)
from gear_sizing.tables import DRIVERS, MACHINES, materials
from gear_sizing.transfer import ASSUMPTION, DRIVES, SLOTS, preview_text, shaft_values, transfer_text
from shaft_sizing import form_data as fd
from shaft_sizing.report import fmt
from ui.ortak import (
    GEAR,
    SHAFT,
    SHAFT_PAGE,
    STATE,
    Form,
    load_error_shown,
    overall_box,
    plain,
    render_files,
    render_inputs,
    report_text,
    save_button,
    show_failure,
    show_images,
    show_table,
)

NOT_GIVEN = "girilmedi"
KEYWAY = "Feder yuvası (DIN 6885)"


# --------------------------------------------------------------------------- form

def render_choice(f: Form, box, choice: str, label: str, options: dict[str, tuple[str, str]]) -> None:
    """Seçim ve yalnız seçilenin alanı. options: seçim → (form alanı, alanın başlığı)."""
    chosen = f.select(box, choice, label, list(options))
    for option, (field, title) in options.items():
        if option == chosen:
            f.number(box, field, title)
        else:
            f.keep_last(field)


def render_load(f: Form) -> None:
    a, b = st.columns(2)
    render_choice(f, a, "load", "Yük", {gfd.POWER: ("power_kw", "Güç [kW]"), gfd.TORQUE: ("torque_nm", "Tork T1 [N·m]")})
    f.number(b, "speed_rpm", "Pinyonun devri n1 [d/dk]")
    f.select(b, "quality", "Kalite (DIN 3961)", list(gfd.QUALITIES))
    f.number(a, "z1", "Pinyonun diş sayısı z1")
    f.number(b, "z2", "Çarkın diş sayısı z2")
    a, b = st.columns(2)
    auto = f.toggle(a, "module_auto", "Modülü program seçsin")
    f.number(a, "module_mm", "Modül mn [mm]", auto)
    render_choice(f, b, "width", "Genişlik", {gfd.WIDTH: ("width_mm", "Genişlik b [mm]"),
                                              gfd.WIDTH_RATIO: ("width_ratio", "ψ = b/(π·mn)")})
    a, b = st.columns(2)
    helix = f.number(a, "helix_angle_deg", "Helis açısı β [°]")
    f.number(b, "pressure_angle_deg", "Kavrama açısı αn [°]")
    if fd.is_positive(helix):
        f.select(a, "pinion_hand", "Pinyonun helis yönü", list(fd.HAND_CHOICES))
        st.caption("Çarkın helis yönü pinyonunkinin tersidir.")
    else:
        f.keep_last("pinion_hand")
    if f.select(st, "ka", "Uygulama faktörü KA", list(gfd.KA_CHOICES)) == gfd.KA_TABLE:
        a, b = st.columns(2)
        f.select(a, "driver", "Tahrik", list(DRIVERS))
        f.select(b, "machine", "İş makinesi", list(MACHINES))
        f.keep_last("application_factor")
    else:
        f.number(st, "application_factor", "KA (1…3)")
        f.keep_last("driver", "machine")
    f.toggle(st, "reversing", "Dişler iki yönde de zorlanıyor")
    st.caption("Yön değiştiren tahrikte ve avara dişlide açın. Pinyon küçük dişlidir; hız yükselten çiftte de güç ve devir "
               "onundur.")


def render_body(f: Form, i: int, box) -> None:
    """Dişlinin malzemesi, deliği ve feder yuvası."""
    def name(field: str) -> str:
        return gfd.gear_field(i, field)

    box.markdown(f"**{gfd.TITLES[i]}**")
    manual = f.select(box, name("material"), "Malzeme", [*materials(), gfd.MANUAL]) == gfd.MANUAL
    if manual:
        surface = f.select(box, name("surface"), "Yüzey", list(gfd.SURFACE_CHOICES))
        hints = gfd.material_hints(surface)
        for field, label in (("root_strength_mpa", "σFM [MPa]"), ("contact_strength_mpa", "pHlim [MPa]"), ("e_gpa", "E [GPa]"),
                             ("poisson", "Poisson oranı ν"), ("density_kg_m3", "Yoğunluk [kg/m³]")):
            f.number(box, name(field), label, hint=hints.get(field))
    else:
        f.keep_last(name("surface"), *(name(field) for field in gfd.MATERIAL_FIELDS))
    f.number(box, name("bore_mm"), "Göbek deliği [mm]", hint="deliksiz")
    if gfd.has_bore(f.values, i):
        f.toggle(box, name("keyway"), KEYWAY)
    else:                                    # deliksiz dişlide kapalı görünür; seçim, delik girilince geri gelir
        f.keep_last(name("keyway"))
        box.toggle(KEYWAY, value=False, disabled=True, key=f.key(f"{name('keyway')}_off"))


def render_shift(f: Form) -> None:
    by_distance = f.select(st, "shift", "Girilen", list(gfd.SHIFT_CHOICES)) == gfd.DISTANCE
    a, b = st.columns(2)
    if by_distance:
        f.number(a, "center_distance_mm", "Eksen aralığı a [mm]")
        f.number(b, "pinion_shift", "x1 (isteğe bağlı)", hint="program böler")
        f.keep_last("x1", "x2")
        st.caption("x1 + x2 eksen aralığından hesaplanır.")
    else:
        f.number(a, "x1", "x1 (pinyon)")
        f.number(b, "x2", "x2 (çark)")
        f.keep_last("center_distance_mm", "pinion_shift")
    st.markdown("**Dişleri açan takım** (modülün katı)")
    a, b = st.columns(2)
    f.number(a, "dedendum", "Baş yüksekliği hf")
    f.number(b, "tip_radius", "Uç yarıçapı ρf")


def render_safety(f: Form) -> None:
    a, b = st.columns(2)
    f.number(a, "root_safety", "Diş dibi emniyeti SFmin", hint=gfd.root_safety_hint(f.values["reversing"]))
    f.number(b, "flank_safety", "Yüzey emniyeti SHmin", hint=number(gfd.DEFAULT_FLANK_SAFETY))
    st.caption("Dişler iki yönde de zorlanıyorsa SFmin'in varsayılanı 2'dir.")
    f.number(st, "viscosity_40_mm2s", "Yağın 40 °C'deki viskozitesi ν40 [mm²/s]", hint=NOT_GIVEN)
    a, b = st.columns(2)
    for i, box in enumerate((a, b)):
        f.number(box, gfd.gear_field(i, "rz_um"), f"Rz, {gfd.TITLES[i].lower()} [µm]", hint=NOT_GIVEN)
    st.caption("Boş bırakılan yağ ve pürüzlülük hesaba girmez: ZL = ZV = 1, ZR = 1.")


def render_factors(f: Form) -> None:
    st.caption("Boş bırakılan faktörü program belirler. Yazdığınız sayı onun yerine geçer.")
    boxes = st.columns(2)
    for k, name in enumerate(gfd.SINGLE_FACTORS):
        f.number(boxes[k % 2], name, gfd.FACTOR_NAMES[name], hint=gfd.factor_hint(name, f.values))
    st.markdown("**Pinyon ve çark için ayrı**")
    boxes = st.columns(2)
    for name in gfd.PAIR_FACTORS:
        for i, box in enumerate(boxes):
            title = ("ZB", "ZD")[i] if name == "z_bd" else gfd.FACTOR_NAMES[name]
            f.number(box, gfd.gear_field(i, name), f"{title}, {gfd.TITLES[i].lower()}", hint=gfd.factor_hint(name, f.values))


def render_form(f: Form) -> None:
    tabs = st.tabs(["Yük ve dişler", "Malzeme ve delik", "Profil kaydırma", "Emniyet ve yağ", "Faktörler", "Rapor"])
    with tabs[0]:
        render_load(f)
    with tabs[1]:
        for i, box in enumerate(st.columns(2)):
            render_body(f, i, box)
        st.caption("Delik, dişlinin gövdesini denetlemek ve kütlesini bulmak içindir.")
    with tabs[2]:
        render_shift(f)
    with tabs[3]:
        render_safety(f)
    with tabs[4]:
        render_factors(f)
    with tabs[5]:
        f.text(st, "project", "Proje adı")
        f.text(st, "author", "Hazırlayan")
        st.caption("PDF raporunun kapağında yazılır.")


# --------------------------------------------------------------------------- hesap

def compute(form: dict[str, Any]) -> dict[str, Any]:
    """Güncel girdinin sonucu. Girdi değişmediyse saklanan sonucu döndürür."""
    data = gfd.form_to_data(form)

    def run(folder: Path, stem: str) -> dict[str, Any]:
        design = design_pair(parse_gear_input(data))
        return {"design": design, "images": create_plots(design, folder, stem)}

    return GEAR.compute(data, None, run)


# --------------------------------------------------------------------------- sonuç ekranı

def notices_of(design: GearDesign, model) -> list[tuple[str, str]]:
    """(tür, metin): hesabın uyarı ve notları, ardından üretilen modelin uyarıları."""
    if design.result is None:
        return []
    return [(n.kind, gfd.form_words(n.text)) for n in design.result.notices] + [(WARNING, w) for w in
                                                                                (model.warnings if model else ())]


def lowest(values: tuple[float, float], limit: float) -> tuple[str, str]:
    """(iki dişliden küçüğün emniyeti, hangi dişlide ve en az kaç olması gerektiği)"""
    i = 0 if values[0] <= values[1] else 1
    return fmt(values[i], 3), f"{gfd.TITLES[i]}; en az {number(limit)}"


def render_header(design: GearDesign, model) -> None:
    overall_box(design.status)
    inp, r = design.inp, design.result
    boxes = st.columns([1, 1.25, 1.02, 1.02, .9])          # başlıklar 1366 px genişlikte de sığar
    titles = ("Modül mn [mm]", "Eksen aralığı a [mm]", "En düşük SF", "En düşük SH", "Uyarı sayısı")
    if r is None:
        st.markdown(f"**{NO_MODULE}**")
        for box, title in zip(boxes, titles):
            box.metric(title, "–")
        return
    notices = notices_of(design, model)
    warnings = sum(kind == WARNING for kind, _ in notices)
    cells = ((number(r.module), ""), (fmt(r.center_distance, 3), ""), lowest(r.s_f, inp.root_safety),
             lowest(r.s_h, inp.flank_safety), (str(warnings), f"ayrıca {len(notices) - warnings} not"))
    for box, title, (value, caption) in zip(boxes, titles, cells):
        box.metric(title, value)
        if caption:
            box.caption(caption)


def render_downloads(result: dict[str, Any]) -> None:
    design: GearDesign = result["design"]
    path = result["folder"] / result["stem"]
    render_files(
        GEAR, lambda: step_worker.generate_gear_step(result["data"], path.with_name(f"{path.name}_disli.step")),
        lambda model: write_pdf(design, result["images"], path.with_name(f"{path.name}_rapor.pdf"), model),
        step_problem(design.result),
        lambda m: f"Pinyon {fmt(m.masses[0], 4)} kg, çark {fmt(m.masses[1], 4)} kg",
        "Bu PDF'te STEP modelinin hacim ve kütlesi yok. Eklemek için “PDF + STEP üret”i kullanın.")


def remembered(box, name: str, label: str, options: tuple[str, ...]) -> int:
    """Sayfa değişince de duran seçim; seçilenin sırasını döndürür."""
    key = GEAR.key(name)
    if key not in STATE:
        STATE[key] = GEAR.get(f"{name}_kept", options[0])
    GEAR[f"{name}_kept"] = chosen = box.selectbox(label, options, key=key)
    return options.index(chosen)


def render_transfer(design: GearDesign) -> None:
    with st.container(border=True):
        st.markdown("**Mile aktar**")
        a, b, c = st.columns(3, vertical_alignment="bottom")
        i = remembered(a, "transfer_gear", "Dişli", gfd.TITLES)
        slot = remembered(b, "transfer_slot", "Mildeki yeri", SLOTS)
        pressed = c.button("Mile aktar", key=GEAR.key("send"), disabled=design.result is None, width="stretch")
        if design.result is None:
            st.caption("Seçilmiş bir modül olmadan aktarılacak değer yoktur.")
            return
        values = shaft_values(design, i)
        st.caption(f"{plain(preview_text(values, i, slot))} {ASSUMPTION}")
    if pressed:
        SHAFT.start()                        # mil sayfası hiç açılmadıysa varsayılan örnek üzerine yazılır
        before = SHAFT["current"]
        SHAFT.set_form(fd.place_gear(before, slot, values, DRIVES[i]))
        SHAFT["transfer"] = {"text": transfer_text(before, values, i, slot), "before": before}
        SHAFT["load_error"] = None
        st.switch_page(SHAFT_PAGE)


def render_summary(inp: GearPairInput, r: GearPairResult | None) -> None:
    if r is None:
        st.markdown(f"**YETERSİZ gerekçesi**\n- {NO_MODULE} Denenen modüller Modül seçimi sekmesindedir.")
        return
    if r.failures:
        st.markdown("**YETERSİZ gerekçeleri**\n" + "\n".join(f"- {plain(text)}" for text in r.failures))
    show_table(SUMMARY_COLUMNS, summary_rows(inp, r), height="content")
    st.markdown(f"**Mile gelen kuvvetler:** Ftw = {fmt(r.ft_w, 1)} N, Fr = {fmt(r.fr, 1)} N, Fa = {fmt(r.fa, 1)} N")
    root, flank = r.required_module
    st.markdown(f"**Gerekli modül:** dibe göre {fmt(root, 3)} mm, yüzeye göre {fmt(flank, 3)} mm")
    st.caption("Gerekli modül, eldeki modülün faktörleriyle bulunur; tasarımın sınıra ne kadar yakın olduğunu gösterir.")


def render_tabs(result: dict[str, Any], model) -> None:
    design: GearDesign = result["design"]
    inp, r = design.inp, design.result
    names = ["Özet", "Çizimler", *(["Modül seçimi"] if inp.module is None else []), "Hesap adımları", "Uyarılar"]
    tabs = dict(zip(names, st.tabs(names)))
    with tabs["Özet"]:
        render_summary(inp, r)
    with tabs["Çizimler"]:
        if result["images"]:
            show_images(result["images"])
        else:
            st.info("Seçilmiş bir modül olmadığı için çizim yok.")
    if inp.module is None:
        with tabs["Modül seçimi"]:
            st.caption("DIN 780'in 1. serisi küçükten büyüğe denenir; UYGUN çıkan ilk modül seçilir.")
            show_table(candidate_columns(inp), candidate_rows(design), height="content")
    with tabs["Hesap adımları"]:
        for k, (title, write) in enumerate(calculation_sections(design)):
            with st.expander(f"{k + 1}\\. {title}", expanded=k == 0):
                st.code(gfd.form_words(report_text(write)), language=None)
        with st.expander("Varsayımlar"):
            st.markdown("\n".join(f"- {plain(gfd.form_words(line))}" for line in assumption_lines(inp)))
    with tabs["Uyarılar"]:
        notices = notices_of(design, model)
        if not notices:
            st.info("Uyarı yok.")
        for kind, text in notices:
            (st.warning if kind == WARNING else st.info)(f"**{kind}:** {plain(text)}")


# --------------------------------------------------------------------------- sayfa

def main() -> None:
    GEAR.enter()
    form, save_slot = render_inputs(GEAR, render_form)
    st.title("Dişli çifti")
    if load_error_shown(GEAR):
        return
    try:
        result = compute(form)
    except Exception as exc:
        show_failure(GEAR, exc)
        return
    save_button(GEAR, save_slot, gfd.dump_yaml(result["data"]))
    header = st.container()                  # üst bölüm, yeni üretilen modelin uyarısını da saysın diye sonra dolar
    render_downloads(result)
    render_transfer(result["design"])
    model = GEAR.model()
    with header:
        render_header(result["design"], model)
    render_tabs(result, model)


main()

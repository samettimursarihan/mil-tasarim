"""Mil boyutlandırma arayüzü: streamlit run app.py

Yalnızca girdi toplar ve sonuç gösterir; hesaplar shaft_sizing paketindedir.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from shaft_sizing import form_data as fd
from shaft_sizing import step_worker
from shaft_sizing.cad_checks import KIND_WARNING
from shaft_sizing.cad_report import print_cad_report
from shaft_sizing.elements import element_names, names_for_kinds
from shaft_sizing.fatigue import STATUS_FAIL
from shaft_sizing.fatigue_report import (
    SECTION_COLUMNS,
    diameter_note,
    fmt_safety,
    governing_note,
    print_fatigue_report,
    section_rows,
    torsion_note,
)
from shaft_sizing.fatigue_tables import SURFACE_NAMES
from shaft_sizing.input_loader import InputError, parse_input
from shaft_sizing.pipeline import Analysis, create_plots, write_pdf
from shaft_sizing.report import (
    FORCE_COLUMNS,
    bearing_order_note,
    fmt,
    force_rows,
    print_report,
    side_label,
    stage1_table,
)
from shaft_sizing.selection_report import (
    PART_COLUMNS,
    failure_reasons,
    only_keys,
    part_rows,
    print_selection_report,
)
from shaft_sizing.stiffness import NOT_COMPUTED, tr_int
from shaft_sizing.stiffness_report import (
    CRITICAL_COLUMNS,
    STIFFNESS_COLUMNS,
    critical_rows,
    print_stiffness_report,
    stiffness_rows,
)

EXAMPLES = Path(__file__).resolve().parent / "examples"
DEFAULT_EXAMPLE = "tasarim_cad"
STATE = st.session_state
TMP_PREFIX = "mil_arayuz_"
LEFTOVER_AGE_S = 2 * 24 * 3600
CATALOG_WARNING = ("Tasarım dosyasındaki rulman kataloğu yolu ('bearings_design.catalog') kullanılmadı. Arayüz, dosyada "
                   "yazan yolları açmaz; hesap paketteki katalogla yapıldı.")

ANGLE_HELP = "Mile sol uçtan bakın: 0° üst, 90° sağ, 180° alt, 270° sol."
BELT_HELP = "k = (S1 + S2)/(S1 − S2). Kol kuvvetleri oranı 3 ise k = 2; zincirde yaklaşık 1."

# Streamlit'in yükleme kutusundaki İngilizce yazıları Türkçeleştirir; yedi sekmeyi panele, üstteki dört sayıyı sütunlarına
# sığdırır.
CSS = """<style>
[data-testid="stFileUploaderDropzone"] button p {font-size: 0;}
[data-testid="stFileUploaderDropzone"] button p::after {content: "Dosya seç"; font-size: .875rem;}
[data-testid="stFileUploaderDropzoneInstructions"] span {font-size: 0;}
[data-testid="stFileUploaderDropzoneInstructions"] span::after {content: "ya da buraya sürükleyin"; font-size: .875rem;}
[data-testid="stSidebar"] [role="tablist"] {gap: .4rem;}
[data-testid="stSidebar"] [role="tab"] p {font-size: .7rem;}
[data-testid="stSidebar"] [data-testid="stTabs"] {container: sekmeler / inline-size;}
@container sekmeler (min-width: 32.5rem) {[data-testid="stTabsScrollRight"] {display: none;}}
[data-testid="stMetricValue"] {font-size: 1.4rem;}
</style>"""


# --------------------------------------------------------------------------- oturum ve yükleme

def set_form(raw: bytes, stem: str) -> None:
    """Yeni girdiyi yükler. `rev` tüm alanların anahtarını değiştirir; eski formdan değer kalmaz."""
    data, had_catalog = fd.strip_catalog(fd.read_yaml(raw))
    form = fd.form_from_data(data)
    STATE.form, STATE.catalog_ignored = form, had_catalog
    STATE.stem = re.sub(r"[^\w\-]+", "_", stem).strip("_")[:60] or "mil"
    STATE.rev = STATE.get("rev", 0) + 1
    STATE.load_error = None


def remove_leftovers() -> None:
    """Komut penceresi kapatılınca silinemeyen, 2 günden eski arayüz klasörlerini temizler."""
    for folder in Path(tempfile.gettempdir()).glob(f"{TMP_PREFIX}*"):
        try:
            if time.time() - folder.stat().st_mtime > LEFTOVER_AGE_S:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


def init_state() -> None:
    if "rev" not in STATE:
        remove_leftovers()
        # Klasör, oturum kapanıp bu nesne silinince kendiliğinden temizlenir.
        STATE.tmp = tempfile.TemporaryDirectory(prefix=TMP_PREFIX, ignore_cleanup_errors=True)
        STATE.result, STATE.files, STATE.outdated = None, {}, False
        STATE.upload_rev = 0
        STATE.example = DEFAULT_EXAMPLE
        set_form((EXAMPLES / f"{DEFAULT_EXAMPLE}.yaml").read_bytes(), DEFAULT_EXAMPLE)


def on_example() -> None:
    if STATE.example is None:
        return
    set_form((EXAMPLES / f"{STATE.example}.yaml").read_bytes(), STATE.example)
    STATE.upload_rev += 1       # yükleme kutusundaki eski dosya adını da temizle


def on_upload() -> None:
    file = STATE.get(f"upload_{STATE.upload_rev}")
    STATE.load_error = None
    if file is None:
        return
    try:
        # Sınırı aşan dosyayı belleğe kopyalamadan reddet
        raw = file.getvalue() if file.size <= fd.MAX_YAML_BYTES else bytes(fd.MAX_YAML_BYTES + 1)
        set_form(raw, Path(file.name).stem)
        STATE.example = None
    except InputError as exc:
        STATE.load_error = str(exc)


def on_edit() -> None:
    STATE.load_error = None


# --------------------------------------------------------------------------- form

class Form:
    """Alanları çizer ve güncel değerleri `values` içinde toplar."""

    def __init__(self, base: dict[str, Any], rev: int):
        self.base, self.rev, self.values = base, rev, {}

    def _common(self, field: str) -> dict[str, Any]:
        return {"key": f"{field}_{self.rev}", "on_change": on_edit}

    @staticmethod
    def shown(value: Any) -> str:
        """Dosyadan gelen sayının ya da eleman türü değişmeden önce yazılmış metnin alandaki hali."""
        return value if isinstance(value, str) else fd.number_text(value)

    def keep(self, *fields: str) -> None:
        """Ekranda olmayan alanlar: değerleri saklanır."""
        for field in fields:
            self.values[field] = self.base[field]

    def keep_last(self, field: str) -> None:
        """Yazılan bir değer yüzünden gizlenen alan: son seçim, alan geri geldiğinde de durur."""
        key = f"{field}_{self.rev}"
        if key in STATE:             # alan bir önceki çizimde ekrandaydı
            self.base[field] = STATE[key]
        self.values[field] = self.base[field]

    def number(self, box, field: str, label: str, disabled: bool = False) -> None:
        """Metin alanı: tarayıcının sayı alanı virgülü dile göre yutuyor. Yazılanı fd.form_to_data okur."""
        base = self.shown(self.base[field])
        text = box.text_input(label, value=base, disabled=disabled, **self._common(field))
        self.values[field] = text
        if text != base and not disabled:
            grouping_note(box, [text])

    def text(self, box, field: str, label: str, disabled: bool = False) -> None:
        self.values[field] = box.text_input(label, value=self.base[field], disabled=disabled, **self._common(field))

    def area(self, box, field: str, label: str) -> None:
        self.values[field] = box.text_area(label, value=self.base[field], height=150, **self._common(field))

    def toggle(self, box, field: str, label: str, disabled: bool = False) -> bool:
        self.values[field] = box.toggle(label, value=self.base[field], disabled=disabled, **self._common(field))
        return self.values[field]

    def select(self, box, field: str, label: str, options: list[str], disabled: bool = False) -> None:
        value = self.base[field]
        self.values[field] = box.selectbox(label, options, index=options.index(value) if value else None,
                                           placeholder="Seçin", disabled=disabled, **self._common(field))

    def table(self, box, field: str, columns: dict[str, str], disabled: bool) -> None:
        """columns: sütun → başlık. Sayılar da metin sütunundadır; sayı sütunu virgüllü yazımı bozuyor."""
        base = [{c: v if c in fd.TEXT_COLUMNS or v is None else self.shown(v) for c, v in row.items()}
                for row in self.base[field]]
        config = {c: st.column_config.TextColumn(title, alignment="left" if c in fd.TEXT_COLUMNS else "right")
                  for c, title in columns.items()}
        edited = box.data_editor(pd.DataFrame(base, columns=list(columns), dtype="string"), column_config=config,
                                 num_rows="dynamic", hide_index=True, disabled=disabled, width="stretch",
                                 placeholder="–", **self._common(field))
        self.values[field] = [{c: None if pd.isna(v) else v for c, v in row.items()}
                              for row in edited.to_dict("records")]
        if not disabled:
            known = {v for row in base for v in row.values()}
            grouping_note(box, [v for row in self.values[field] for c, v in row.items()
                                if c not in fd.TEXT_COLUMNS and v not in known])


def grouping_note(box, texts: list[str]) -> None:
    """Yeni yazılan "20.000" binlik sanılabilir; 20 olarak okunduğunu alanın altında bildirir."""
    for text in filter(fd.looks_grouped, texts):
        value = fd.number_text(fd.parse_number(text, ""))
        whole = re.sub("[.,]", "", text.strip())
        box.markdown(f":small[:orange[“{text.strip()}”, {value} olarak okundu. Binlik ayırıcı yazmayın ({whole}).]]")


def render_element(f: Form, slot: int, kind: str, name: str) -> None:
    """Elemanın türüne göre alanları; ekranda olmayan alanların değerleri durur."""
    f.keep(*(field for fields in fd.ELEMENT_FIELDS.values() for field in (fd.element_field(slot, n) for n in fields)
             if field not in f.values), fd.element_field(slot, "hand"))

    def number(box, field: str, label: str) -> str:
        f.number(box, fd.element_field(slot, field), label)
        return f.values[fd.element_field(slot, field)]

    st.markdown(f"**{name}**")
    a, b = st.columns(2)
    number(a, "x_mm", f"{name} x [mm]")
    if kind == "gear":
        number(b, "pitch_diameter_mm", "Dişli taksimat çapı [mm]")
        number(a, "pressure_angle_deg", "Kavrama açısı [°]")
        number(b, "mesh_angle_deg", "Kavrama yeri [°]")
        helix = number(a, "helix_angle_deg", "Helis açısı [°]")
        if fd.is_positive(helix):
            f.select(b, fd.element_field(slot, "hand"), "Helis yönü", list(fd.HAND_CHOICES))
            st.caption("Helis dişlide kavrama açısı normal kesittedir (α_n).")
        else:
            f.keep_last(fd.element_field(slot, "hand"))
    elif kind == "pulley":
        number(b, "diameter_mm", "Kasnak çapı [mm]")
        number(a, "force_factor", "Mil kuvveti katsayısı k")
        number(b, "pull_angle_deg", "Kayışın çekme yönü [°]")
        st.caption(BELT_HELP)


def render_joint(f: Form, loc: str, name: str) -> None:
    """Elemanın mile bağlantısı: yalnız seçilenin alanları görünür, öbürlerinin yazılanları saklanır."""
    f.select(st, f"{loc}_joint", f"{name} bağlantısı", list(fd.JOINT_CHOICES))
    joint = f.values[f"{loc}_joint"]
    for kind, fields in ((fd.KEY_JOINT, fd.key_fields(loc)), (fd.PRESS_JOINT, fd.press_fields(loc)),
                         (fd.SPLINE_JOINT, fd.spline_fields(loc))):
        if joint != kind:
            for field in fields:
                f.keep_last(field)
    if joint == fd.KEY_JOINT:
        a, b = st.columns(2)
        f.text(a, f"{loc}_key_name", "Ad")
        f.select(b, f"{loc}_key_form", "Form", list(fd.KEY_FORMS))
        f.number(a, f"{loc}_key_hub_width_mm", "Göbek genişliği [mm]")
        f.number(b, f"{loc}_key_p_shaft_allow_mpa", "p_mil [MPa]")
        f.number(a, f"{loc}_key_p_hub_allow_mpa", "p_göbek [MPa]")
        f.number(b, f"{loc}_key_tau_allow_mpa", "τ [MPa]")
    elif joint == fd.PRESS_JOINT:
        a, b = st.columns(2)
        f.text(a, f"{loc}_press_name", "Ad")
        f.select(b, f"{loc}_press_fit", "Geçme", list(fd.FIT_CHOICES))
        f.number(a, f"{loc}_press_hub_width_mm", "Göbek genişliği [mm]")
        f.number(b, f"{loc}_press_hub_outer_mm", "Göbek dış çapı [mm]")
        f.number(a, f"{loc}_press_friction", "Sürtünme katsayısı μ")
        f.number(b, f"{loc}_press_slip_safety", "Kaymaya karşı emniyet k")
        f.number(a, f"{loc}_press_hub_yield_mpa", "Göbek akma sınırı [MPa]")
        st.caption("Göbek dış çapı: çıkıntılı göbekte göbeğin, düz dişlide diş dibinin çapı. Dökme demir göbekte akma "
                   "sınırı yerine çekme dayanımını yazın.")
        with st.expander("Malzeme ve pürüzler"):
            a, b = st.columns(2)
            f.number(a, f"{loc}_press_yield_safety", "İstenen akma emniyeti")
            f.number(b, f"{loc}_press_hub_e_gpa", "Göbek E [GPa]")
            f.number(a, f"{loc}_press_rz_shaft_um", "Rz, mil [µm]")
            f.number(b, f"{loc}_press_rz_hub_um", "Rz, göbek [µm]")
            f.number(a, f"{loc}_press_hub_poisson", "Göbek Poisson oranı ν")
            f.number(b, f"{loc}_press_hub_density_kg_m3", "Göbek yoğunluğu [kg/m³]")
            f.number(a, f"{loc}_press_hub_expansion_um_m_k", "Göbek ısıl genleşmesi [µm/(m·K)]")
    elif joint == fd.SPLINE_JOINT:
        a, b = st.columns(2)
        f.text(a, f"{loc}_spline_name", "Ad")
        f.number(b, f"{loc}_spline_hub_width_mm", "Göbek genişliği [mm]")
        f.select(a, f"{loc}_spline_centering", "Merkezleme", list(fd.CENTERING_CHOICES))
        f.number(b, f"{loc}_spline_p_allow_mpa", "p_em [MPa]")
        st.caption("Kademe çapı kamaların dış çapıdır (D); program ISO 14 profilini buna göre seçer. Dayanım ve rijitlik "
                   "iç çapla (d) hesaplanır. Dış çapa göre verilmiş bir βk'yi elle girerken (d/D)³ ile çarpın.")


def render_loads(f: Form, names: tuple[str, str], kinds: tuple[str, str]) -> None:
    a, b = st.columns(2)
    f.number(a, "power_kw", "Güç [kW]")
    f.number(b, "speed_rpm", "Devir [d/dk]")
    f.number(a, "bearing_a_mm", "A yatağı x [mm]")
    f.number(b, "bearing_b_mm", "B yatağı x [mm]")
    f.select(a, "locating", "Sabit yatak", ["A", "B"])
    f.number(b, "safety_factor", "Emniyet katsayısı S")
    f.select(a, "element1", "1. eleman", list(fd.KIND_CHOICES))
    f.select(b, "element2", "2. eleman", list(fd.KIND_CHOICES))
    f.select(a, "power_input", "Güç girişi", list(fd.POWER_CHOICES))
    f.select(b, "rotation", "Dönüş yönü (sol uçtan bakınca)", list(fd.ROTATION_CHOICES))
    st.caption("Güç girişi, gücü mile veren elemandır. Eksenel kuvveti yalnız sabit yatak alır.")
    if set(kinds) != {"coupling"}:
        st.caption(f"Kavrama yeri: karşı dişlinin dokunduğu yer. {ANGLE_HELP}" if "gear" in kinds else ANGLE_HELP)
    for slot in (0, 1):
        render_element(f, slot, kinds[slot], names[slot])
    st.markdown("**Ek kuvvetler**")
    f.table(st, "extra_loads", {"name": "Ad", "x_mm": "x", "fy_n": "Düşey [N]", "fz_n": "Yatay [N]",
                                "fa_n": "Eksenel [N]"}, False)
    st.caption("x mm cinsindendir. Artı yönler: düşey yukarı, yatay sağa (sol uçtan bakınca), eksenel sağ uca doğru. "
               "Örneğin 40 N ağırlık için düşey −40 yazın.")


def render_form() -> dict[str, Any]:
    f = Form(STATE.form, STATE.rev)
    kinds = fd.form_kinds(STATE.form)       # tür değişirse main formu yeni alanlarla yeniden çizer
    names = names_for_kinds(kinds)
    tabs = st.tabs(["Yük ve konumlar", "Malzeme ve yüzey", "Kademeler", "Kritik kesitler", "Rulman ve göbek",
                    "Yuvarlatma ve rapor", "Rijitlik"])

    with tabs[0]:
        render_loads(f, names, kinds)

    with tabs[1]:
        f.number(st, "yield_strength_mpa", "Akma dayanımı Re [MPa]")
        on = f.toggle(st, "fatigue_on", "Kademeli mil ve yorulma hesabı")
        st.caption("Kapalıyken yalnızca 1. aşama (sabit çaplı mil) hesaplanır.")
        a, b = st.columns(2)
        f.number(a, "fatigue_strength_mpa", "Sürekli mukavemet σ_eD [MPa]", not on)
        f.number(b, "bending_yield_mpa", "Eğilme akma sınırı σ_eAk [MPa]", not on)
        f.number(a, "tensile_strength_mpa", "Çekme dayanımı Rm [MPa]", not on)
        f.number(b, "shear_allowable_mpa", "Ön çap için τ_em [MPa]", not on)
        f.select(st, "surface", "Yüzey kalitesi", list(SURFACE_NAMES.values()), not on)
        f.select(st, "torsion", "Burulma türü", list(fd.TORSION_CHOICES), not on)
        if f.values["torsion"] == fd.CUSTOM_TORSION:
            f.number(st, "torque_ratio", "Tmin/Tmax (−1 ile 1 arası)", not on)
        else:
            f.values["torque_ratio"] = None

    with tabs[2]:
        st.caption("Ölçüler mm. Satır eklemek için tablonun altındaki boş satıra yazın; silmek için satırı seçip "
                   "çöp kutusuna basın.")
        f.table(st, "steps", {"start_mm": "Başlangıç", "end_mm": "Bitiş", "diameter_mm": "Çap"}, not on)

    with tabs[3]:
        st.caption("Her kesitte ya βk ya da αk ile ηk doldurulur. x mm cinsindendir.")
        st.caption("βk yerine otomatik yazarsanız program DIN 743'e göre hesaplar. Çentik türü kademe, feder yuvası, sıkı "
                   "geçme ya da kamalı mil olmalı; kademenin yarıçapı Yuvarlatma ve rapor sekmesinden alınır.")
        f.table(st, "sections", {"name": "Ad", "x_mm": "x", "notch": "Çentik türü", "beta_k": "βk", "alpha_k": "αk",
                                 "eta_k": "ηk"}, not on)

    with tabs[4]:
        on_b = f.toggle(st, "bearings_on", "Rulman seçimi")
        f.number(st, "life_hours", "Hedef ömür Lh [saat]", not on_b)
        f.select(st, "free_bearing", "Serbest yatağın rulmanı", list(fd.FREE_BEARING_CHOICES), not on_b)
        st.caption("Serbest yatak yalnız radyal kuvvet taşır. NU tipinde mil ısınıp uzadıkça rulmanın içinde kayar.")
        for loc, name in zip(fd.KEY_LOCATIONS, names):
            render_joint(f, loc, name)
        f.keep("keep_listed")

    with tabs[5]:
        f.text(st, "author", "Hazırlayan")
        f.text(st, "project", "Proje adı")
        on_g = f.toggle(st, "geometry_on", "Yuvarlatma ve pah")
        f.table(st, "fillets", {"x_mm": "Kademe geçişi x [mm]", "r_mm": "Yarıçap r [mm]"}, not on_g)
        a, b = st.columns(2)
        f.number(a, "chamfer_mm", "Uç pahı [mm × 45°]", not on_g)
        f.number(b, "density_kg_m3", "Yoğunluk [kg/m³]", not on_g)
        f.area(st, "sources", "Kaynaklar (her satır bir madde)")
        f.area(st, "assumptions", "Kullanıcı kabulleri (her satır bir madde)")

    with tabs[6]:
        on_s = f.toggle(st, "stiffness_on", "Sehim, eğim, kritik devir ve burulma hesabı")
        a, b = st.columns(2)
        for box, field, name in zip((a, b), fd.MASS_SLOTS, names):
            f.number(box, field, f"{name} kütlesi [kg]", not on_s)
        f.number(a, "e_gpa", "Elastisite modülü E [GPa]", not on_s)
        f.number(b, "g_gpa", "Kayma modülü G [GPa]", not on_s)
        f.number(a, "stiffness_density", "Yoğunluk [kg/m³]", not on_s or on_g)
        b.caption("Yuvarlatma ve pah açıksa oradaki yoğunluk kullanılır. İkisi de boşsa 7850 alınır.")
        f.toggle(st, "shear_deformation", "Kayma etkisini hesaba kat", not on_s)
        st.caption("Kapalıyken ders kitaplarındaki basit kiriş teorisi kullanılır.")
        st.caption("Sınırlar")
        a, b = st.columns(2)
        f.number(a, "deflection_ratio", "Sehim sınırı / yataklar arası uzaklık", not on_s)
        f.number(b, "slope_rad", "Eğim sınırı [rad]", not on_s)
        f.number(a, "critical_low", "Yasak n/n_kr bölgesi, alt", not on_s)
        f.number(b, "critical_high", "Yasak n/n_kr bölgesi, üst", not on_s)
        f.number(a, "twist_rad_per_m", "Önerilen burulma sınırı [rad/m]", not on_s)
    return f.values


# --------------------------------------------------------------------------- hesap

def digest_of(data: dict[str, Any], pending: bool) -> str:
    text = json.dumps([data, pending, STATE.stem], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def discard_results() -> None:
    """Eski girdinin sonuçlarını ve dosyalarını siler."""
    STATE.outdated = STATE.outdated or bool(STATE.files)
    STATE.result, STATE.files = None, {}
    for item in Path(STATE.tmp.name).iterdir():
        shutil.rmtree(item, ignore_errors=True)


def compute(form: dict[str, Any]) -> dict[str, Any]:
    """Güncel girdinin sonucu. Girdi değişmediyse saklanan sonucu döndürür."""
    data = fd.form_to_data(form)
    pending = fd.stiffness_pending(form)
    digest = digest_of(data, pending)
    if STATE.result is not None and STATE.result["digest"] == digest:
        return STATE.result
    discard_results()
    analysis = Analysis(parse_input(data), stiffness_pending=pending).run()
    folder = Path(STATE.tmp.name) / digest[:16]
    STATE.result = {"digest": digest, "data": data, "analysis": analysis, "folder": folder, "stem": STATE.stem,
                    "images": create_plots(analysis, folder, STATE.stem)}
    return STATE.result


def current_file(result: dict[str, Any], kind: str) -> dict[str, Any] | None:
    item = STATE.files.get(kind)
    return item if item is not None and item["digest"] == result["digest"] else None


def make_step(result: dict[str, Any]) -> None:
    STATE.files.pop("step", None)
    model = step_worker.generate_step(result["data"], result["folder"] / f"{result['stem']}_mil.step")
    STATE.files["step"] = {"digest": result["digest"], "path": model.path, "model": model}


def make_pdf(result: dict[str, Any]) -> None:
    STATE.files.pop("pdf", None)
    step = current_file(result, "step")
    model = step["model"] if step else None
    path = write_pdf(result["analysis"], result["images"], result["folder"] / f"{result['stem']}_rapor.pdf", model)
    STATE.files["pdf"] = {"digest": result["digest"], "path": path, "model": model}


# --------------------------------------------------------------------------- sonuç ekranı

def render_header(a: Analysis, model) -> None:
    if a.overall is None:
        st.info("**Uygunluk kontrolü yapılmadı** (yalnızca 1. aşama)")
    elif a.overall.startswith(STATUS_FAIL):
        st.error(f"### GENEL SONUÇ: {a.overall}")
    elif "eksik" in a.overall or NOT_COMPUTED in a.overall:
        st.warning(f"### GENEL SONUÇ: {a.overall}")
    else:
        st.success(f"### GENEL SONUÇ: {a.overall}")

    lowest, notices = a.lowest_fatigue(), a.notices(model)
    warnings = sum(n.kind == KIND_WARNING for n in notices)
    names = [f"{b.selected.name if b.selected else 'yok'}" for b in a.sres.bearings] if a.sres is not None else []
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("d_min (1. aşama)", f"{fmt(a.res.min_diameter * 1e3)} mm")
    if lowest is None:
        c2.metric("En düşük S_yorulma", "–")
    else:
        g = lowest.governing
        c2.metric("En düşük S_yorulma", fmt_safety(g.stress.safety_fatigue))
        side = side_label(g.side) if len(lowest.sides) > 1 else ""
        c2.caption(f"{plain(lowest.section.name)}, x = {fmt(lowest.section.x * 1e3, 1)}{side} mm")
    c3.metric("Rulmanlar (A / B)", " / ".join(names) or "–")
    c4.metric("Uyarı sayısı", str(warnings))
    c4.caption(f"ayrıca {len(notices) - warnings} not")


def render_files(result: dict[str, Any]) -> None:
    a: Analysis = result["analysis"]
    reason = None
    if not step_worker.cadquery_available():
        reason = "STEP üretilemiyor: cadquery kurulu değil. Kurulum: pip install -r requirements-cad.txt"
    elif a.fres is None:
        reason = "STEP üretilemiyor: kademeli mil tanımı kapalı ('Malzeme ve yüzey' sekmesi)."

    both, pdf, step = st.columns(3)
    jobs: list = []
    if both.button("PDF + STEP üret", key="make_both", type="primary", disabled=reason is not None, width="stretch"):
        jobs = [make_step, make_pdf]
    if pdf.button("PDF üret", key="make_pdf", width="stretch"):
        jobs = [make_pdf]
    if step.button("STEP üret", key="make_step", disabled=reason is not None, width="stretch"):
        jobs = [make_step]
    if reason is not None:
        st.caption(reason)

    if jobs:
        STATE.outdated = False
        try:
            with st.spinner("Dosyalar hazırlanıyor…"):
                for job in jobs:
                    job(result)
        except ValueError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Dosya üretilirken beklenmeyen bir hata oluştu ({type(exc).__name__}).")

    pdf_file, step_file = current_file(result, "pdf"), current_file(result, "step")
    if STATE.outdated:
        st.info("Girdi değişti; önceki PDF ve STEP dosyaları geçersiz. Dosyaları yeniden üretin.")
    _, pdf, step = st.columns(3)
    if pdf_file:
        pdf.download_button("PDF indir", pdf_file["path"].read_bytes(), pdf_file["path"].name, "application/pdf",
                            key="get_pdf", width="stretch", on_click="ignore")
        if pdf_file["model"] is None:
            pdf.caption("Bu PDF'te hacim ve kütle yok. Eklemek için “PDF + STEP üret”i kullanın.")
    if step_file:
        m = step_file["model"]
        step.download_button("STEP indir", step_file["path"].read_bytes(), step_file["path"].name, "model/step",
                             key="get_step", width="stretch", on_click="ignore")
        step.caption(f"V = {fmt(m.volume * 1e9, 1)} mm³, m = {fmt(m.mass, 4)} kg")


def plain(text: str) -> str:
    """Biçimsiz metin: '2. dişli …' liste, addaki $ ya da * işareti formül ya da vurgu sayılmasın."""
    return re.sub(r"^(\d+)\.", r"\1\\.", re.sub(r"([\\`*$~\[\]])", r"\\\1", text))


def report_text(print_function, *args, **kwargs) -> str:
    lines: list[str] = []
    print_function(*args, out=lines.append, **kwargs)
    return "\n".join(lines).strip("\n")


def render_stiffness(a: Analysis, images: list[tuple[str, Path]]) -> None:
    r = a.stiff
    text = f"**Rijitlik sonucu: {r.status}**"
    (st.error if r.status == STATUS_FAIL else st.success)(
        "\n".join([text, "", *(f"- {reason}" for reason in r.reasons)]) if r.reasons else text)
    if not r.twist_ok:
        st.warning(r.twist_text)
    positive = "sehim ve eğim: iki düzlemin bileşkesi" if r.two_planes else "sehimde artı: yük yönü"
    st.markdown(f"**Sehim, eğim ve burulma** ({positive})")
    st.dataframe(pd.DataFrame(stiffness_rows(r), columns=list(STIFFNESS_COLUMNS)), hide_index=True)
    st.caption(f"Burulma sınırını sağlayan düz mil çapı: {fmt(r.twist_diameter * 1e3)} mm")
    st.markdown(f"**Kritik devirler** (n = {fmt(r.speed, 1)} d/dk)")
    st.dataframe(pd.DataFrame(critical_rows(r), columns=list(CRITICAL_COLUMNS)), hide_index=True)
    if r.hand_speed is not None:
        st.caption(f"El kontrolü, yalnız {r.names[r.hand_index].lower()} kütlesiyle: n = {tr_int(r.hand_speed)} d/dk (karara katılmaz)")
    caption, path = next(i for i in images if i[1].name.endswith("_sehim.png"))
    st.image(path.read_bytes(), caption=caption, width="stretch", alt=caption)


def render_tabs(result: dict[str, Any], model) -> None:
    a: Analysis = result["analysis"]
    names = ["Özet", "Grafikler", "Hesap adımları", "Parça listesi", "Uyarılar"]
    if a.stiff is not None:
        names.insert(4, "Rijitlik")
    tabs = dict(zip(names, st.tabs(names)))
    summary, charts, steps, parts, notes = (tabs[n] for n in names if n != "Rijitlik")

    with summary:
        reasons = failure_reasons(a.fres, a.sres, a.stiff)
        if reasons:
            st.markdown("**YETERSİZ gerekçeleri**\n" + "\n".join(f"- {plain(r)}" for r in reasons))
        if not a.inp.basic:
            st.markdown("**Kuvvetler** (tam torkta; artı yönler: yukarı, sağa, mil boyunca sağ uca)")
            st.dataframe(pd.DataFrame(force_rows(a.inp, a.res), columns=list(FORCE_COLUMNS)), hide_index=True,
                         column_config={FORCE_COLUMNS[0]: st.column_config.TextColumn(width="medium")})
        st.markdown("**1. aşama**")
        columns, row = stage1_table(a.inp, a.res)
        st.dataframe(pd.DataFrame([row], columns=list(columns)), hide_index=True)
        if a.fres is not None:
            st.markdown("**Kritik kesitler** (gerilmeler MPa, x ve çaplar mm)")
            st.dataframe(pd.DataFrame(section_rows(a.fres), columns=list(SECTION_COLUMNS)), hide_index=True,
                         column_config={"βk": st.column_config.TextColumn(width=80),       # "1,57/1,22" sığsın
                                        "Durum": st.column_config.TextColumn(pinned=True)})
            for note in (diameter_note(a.inp), governing_note(a.fres)):
                if note is not None:
                    st.caption(note)
            st.caption(f"Not: {torsion_note(a.inp.fatigue.torque_ratio)}")

    with charts:
        for caption, path in result["images"]:
            st.image(path.read_bytes(), caption=caption, width="stretch", alt=caption)

    with steps:
        with st.expander("1. aşama: statik hesap", expanded=True):
            st.code(report_text(print_report, a.inp, a.res), language=None)
        if a.fres is not None:
            with st.expander("2. aşama: yorulma"):
                st.code(report_text(print_fatigue_report, a.inp, a.fres, details_only=True), language=None)
        if a.sres is not None:
            with st.expander(f"3. aşama: rulman, {'feder' if only_keys(a.sres) else 'mil-göbek bağlantısı'}, montaj"):
                st.code(report_text(print_selection_report, a.inp, a.sres, details_only=True), language=None)
        if (a.cad is not None and a.cad.fillets) or model is not None:
            with st.expander("4. aşama: mil geometrisi"):
                st.code(report_text(print_cad_report, a.cad, model, details_only=True), language=None)
        if a.stiff is not None:
            with st.expander("5. aşama: rijitlik"):
                st.code(report_text(print_stiffness_report, a.inp, a.stiff, a.overall, details_only=True),
                        language=None)

    with parts:
        rows = part_rows(a.sres) if a.sres is not None else []
        if rows:
            st.dataframe(pd.DataFrame(rows, columns=list(PART_COLUMNS)), hide_index=True)
        else:
            st.info("Parça listesi için rulman seçimini açın ya da bir elemanın bağlantısını seçin.")

    if a.stiff is not None:
        with tabs["Rijitlik"]:
            render_stiffness(a, result["images"])

    with notes:
        notices = a.notices(model)
        if not notices:
            st.info("Uyarı yok.")
        for n in notices:
            (st.warning if n.kind == KIND_WARNING else st.info)(f"**{n.kind}:** {n.text}")


# --------------------------------------------------------------------------- sayfa

def main() -> None:
    st.set_page_config(page_title="Mil boyutlandırma", layout="wide", initial_sidebar_state=620)
    st.html(CSS)
    init_state()

    with st.sidebar:
        st.subheader("Girdiler")
        st.caption("Ondalık ayırıcı virgül ya da noktadır (7,5 = 7.5). Binlik ayırıcı yazmayın.")
        st.selectbox("Örnek", sorted(p.stem for p in EXAMPLES.glob("*.yaml")), key="example", on_change=on_example,
                     index=None, placeholder="Örnek seçin")
        st.file_uploader("Kayıtlı tasarımı aç (.yaml)", type=["yaml", "yml"], key=f"upload_{STATE.upload_rev}",
                         on_change=on_upload, help="En fazla 1 MB, UTF-8 kodlamalı tasarım dosyası.")
        save_slot = st.container()
        form = render_form()
        if fd.form_kinds(form) != fd.form_kinds(STATE.form):
            STATE.form, STATE.rev = fd.change_kinds(STATE.form, form), STATE.rev + 1
            st.rerun()

    st.title("Mil boyutlandırma")
    if STATE.load_error:
        st.error(f"Tasarım dosyası açılamadı. {STATE.load_error}")
        st.caption("Soldaki form önceki girdiyi gösteriyor. Dosyayı düzeltip yeniden açın, dosyayı kaldırın "
                   "ya da bir örnek seçin.")
        return
    if STATE.catalog_ignored:
        st.warning(CATALOG_WARNING)
    try:
        result = compute(form)
    except Exception as exc:
        discard_results()
        known = isinstance(exc, ValueError)     # InputError, DesignError
        st.error(f"Girdi hatası: {exc}" if known
                 else f"Hesap beklenmeyen bir hatayla durdu ({type(exc).__name__}). Girdileri kontrol edin.")
        return

    save_slot.download_button("Tasarımı kaydet", fd.dump_yaml(result["data"]), f"{result['stem']}.yaml",
                              "application/yaml", key="get_yaml", on_click="ignore", width="stretch")
    if result["analysis"].stiffness_pending:
        st.info(fd.masses_needed(element_names(result["analysis"].inp)))
        if result["analysis"].inp.press_fits:
            st.info(fd.SHAFT_VALUES_UNUSED)
    if (order := bearing_order_note(result["analysis"].inp)) is not None:
        st.info(order)
    # Üst bölüm ve sekmeler, yeni üretilen STEP'in uyarılarını da göstersin diye dosyalardan sonra dolar
    header = st.container()
    render_files(result)
    step = current_file(result, "step")
    model = step["model"] if step else None
    with header:
        render_header(result["analysis"], model)
    render_tabs(result, model)


main()

"""Arayüz formu ile YAML sözlüğü arasındaki dönüşüm. Streamlit'e bağlı değildir, hesap yapmaz.

Form, düz bir sözlüktür: tablolar satır sözlüklerinin listesidir. YAML'dan gelen sayılar float ya da
None (boş), kullanıcının yazdıkları metindir. Burada boş alanlar ve sayı yazımı denetlenir; diğer
doğrulamalar `input_loader.parse_input` ile yapılır.
"""

from __future__ import annotations

import copy
import math
import re
from decimal import Decimal
from typing import Any

import yaml

from .elements import KIND_NAMES, names_for_kinds
from .fatigue import TORSION_TYPES
from .fatigue_tables import SURFACE_NAMES, ascii_key, normalize_surface
from .input_loader import AUTO, BEARING_NAMES, MASS_FIELDS, MASS_LIST, InputError, is_auto, parse_input
from .press_fit import FITS
from .spline import CENTERING_INNER, CENTERING_SIDE

MAX_YAML_BYTES = 1024 * 1024
KEY_LOCATIONS = ("gear", "coupling")     # formda 1. ve 2. elemanın bağlantı alanlarının ön eki
NO_JOINT, KEY_JOINT, PRESS_JOINT, SPLINE_JOINT = JOINT_CHOICES = ("Yok", "Feder", "Sıkı geçme", "Kamalı mil")
KEY_FORMS = ("A", "B")
CUSTOM_TORSION = "Özel oran"
TORSION_CHOICES = (*TORSION_TYPES, CUSTOM_TORSION)

# form alanı → (YAML yolu, hata mesajındaki ad)
BASE_FIELDS: dict[str, tuple[str, str]] = {
    "power_kw": ("power_kw", "Güç"),
    "speed_rpm": ("speed_rpm", "Devir"),
    "bearing_a_mm": ("bearings.a_mm", "A yatağı konumu"),
    "bearing_b_mm": ("bearings.b_mm", "B yatağı konumu"),
    "yield_strength_mpa": ("material.yield_strength_mpa", "Akma dayanımı Re"),
    "safety_factor": ("safety_factor", "Emniyet katsayısı S"),
}
# Seçim listeleri: formdaki yazı → dosyadaki değer
KIND_CHOICES: dict[str, str] = {name: kind for kind, name in KIND_NAMES.items()}
POWER_CHOICES: dict[str, int] = {"1. eleman": 1, "2. eleman": 2}
ROTATION_CHOICES: dict[str, str] = {"Saat yönü": "cw", "Saat yönünün tersi": "ccw"}
HAND_CHOICES: dict[str, str] = {"Sağ": "right", "Sol": "left"}
FREE_BEARING_CHOICES: dict[str, str] = {"Bilyalı": "ball", "Silindirik makaralı (NU)": "roller"}
DEFAULT_KINDS = ("gear", "coupling")
DEFAULT_OPTIONS = {"rotation": "cw", "power_input": 2}
# tür → dosyadaki alan → (hata mesajındaki ad, varsayılan); varsayılanı None olan alan zorunludur
ELEMENT_FIELDS: dict[str, dict[str, tuple[str, float | None]]] = {
    "gear": {"x_mm": ("konumu", None), "pitch_diameter_mm": ("Taksimat çapı", None),
             "pressure_angle_deg": ("Kavrama açısı", None), "helix_angle_deg": ("Helis açısı", 0.0),
             "mesh_angle_deg": ("Kavrama yeri", 0.0)},
    "pulley": {"x_mm": ("konumu", None), "diameter_mm": ("Kasnak çapı", None),
               "force_factor": ("Mil kuvveti katsayısı k", None), "pull_angle_deg": ("Kayışın çekme yönü", 0.0)},
    "coupling": {"x_mm": ("konumu", None)},
}
FATIGUE_FIELDS: dict[str, str] = {
    "fatigue_strength_mpa": "Sürekli mukavemet σ_eD",
    "bending_yield_mpa": "Eğilme akma sınırı σ_eAk",
    "tensile_strength_mpa": "Çekme dayanımı Rm",
    "shear_allowable_mpa": "Emniyetli kayma gerilmesi τ_em",
}
KEY_FIELDS: dict[str, str] = {
    "hub_width_mm": "göbek genişliği",
    "p_shaft_allow_mpa": "p_mil",
    "p_hub_allow_mpa": "p_göbek",
    "tau_allow_mpa": "τ",
}
# Sıkı geçme: alan → (hata mesajındaki ad, formdaki ilk değer)
PRESS_FIELDS: dict[str, tuple[str, float | None]] = {
    "hub_width_mm": ("göbek genişliği", None),
    "hub_outer_mm": ("göbek dış çapı", None),
    "friction": ("sürtünme katsayısı μ", 0.12),
    "slip_safety": ("kaymaya karşı emniyet k", 2.0),
    "hub_yield_mpa": ("göbek akma sınırı", None),
}
# İsteğe bağlı alanlar: alan → (hata mesajındaki ad, varsayılan); yalnız varsayılandan farklıysa yazılır
PRESS_OPTIONS: dict[str, tuple[str, float]] = {
    "yield_safety": ("akma emniyeti", 1.2),
    "rz_shaft_um": ("Rz, mil", 6.3),
    "rz_hub_um": ("Rz, göbek", 10.0),
    "hub_e_gpa": ("göbeğin elastisite modülü", 210.0),
    "hub_poisson": ("göbeğin Poisson oranı", 0.3),
    "hub_density_kg_m3": ("göbeğin yoğunluğu", 7850.0),
    "hub_expansion_um_m_k": ("göbeğin ısıl genleşmesi", 12.0),
}
FIT_CHOICES: dict[str, str] = {"Otomatik": AUTO, **{fit: fit for fit in FITS}}
# Kamalı mil: alan → hata mesajındaki ad; varsayılanları yoktur
SPLINE_FIELDS: dict[str, str] = {"hub_width_mm": "göbek genişliği", "p_allow_mpa": "p_em"}
CENTERING_CHOICES: dict[str, str] = {"İçten": CENTERING_INNER, "Yandan": CENTERING_SIDE}
MASS_SLOTS = tuple(MASS_FIELDS)          # formda 1. ve 2. elemanın kütle alanları; varsayılanları yoktur
# alan → (hata mesajındaki ad, varsayılan)
STIFFNESS_FIELDS: dict[str, tuple[str, float]] = {
    "e_gpa": ("Elastisite modülü E", 210.0),
    "g_gpa": ("Kayma modülü G", 81.0),
}
STIFFNESS_LIMITS: dict[str, tuple[str, float]] = {
    "deflection_ratio": ("Sehim sınırı oranı", 0.0005),
    "slope_rad": ("Eğim sınırı", 0.001),
    "twist_rad_per_m": ("Burulma sınırı", 0.005),
    "critical_low": ("Kritik bölgenin alt sınırı", 0.85),
    "critical_high": ("Kritik bölgenin üst sınırı", 1.25),
}

# Tablolar: sütun → mesajdaki ad
STEP_COLUMNS = {"start_mm": "başlangıç", "end_mm": "bitiş", "diameter_mm": "çap"}
SECTION_COLUMNS = {"name": "ad", "x_mm": "x", "notch": "çentik türü", "beta_k": "βk", "alpha_k": "αk", "eta_k": "ηk"}
FILLET_COLUMNS = {"x_mm": "x", "r_mm": "r"}
LOAD_COLUMNS = {"name": "ad", "x_mm": "x", "fy_n": "düşey", "fz_n": "yatay", "fa_n": "eksenel"}
TEXT_COLUMNS = ("name", "notch")
AUTO_TEXT = "otomatik"                   # βk hücresinde; dosyada 'auto'


def element_field(slot: int, name: str) -> str:
    """Elemanın (0 ya da 1) dosyadaki alan adı → formdaki alan adı."""
    if name == "x_mm":
        return ("gear_x_mm", "coupling_x_mm")[slot]
    name = "pulley_diameter_mm" if name == "diameter_mm" else name
    return name if slot == 0 else f"{name}_2"


def form_kinds(form: dict[str, Any]) -> tuple[str, str]:
    return KIND_CHOICES[form["element1"]], KIND_CHOICES[form["element2"]]


def key_titles(names: tuple[str, str]) -> dict[str, str]:
    """Feder alanlarının ön eki → federin varsayılan adı: 'Dişli federi', '2. kasnak federi'."""
    return {loc: f"{name} federi" for loc, name in zip(KEY_LOCATIONS, names)}


def press_titles(names: tuple[str, str]) -> dict[str, str]:
    """Sıkı geçme alanlarının ön eki → geçmenin varsayılan adı: 'Dişli sıkı geçmesi'."""
    return {loc: f"{name} sıkı geçmesi" for loc, name in zip(KEY_LOCATIONS, names)}


def spline_titles(names: tuple[str, str]) -> dict[str, str]:
    """Kamalı mil alanlarının ön eki → bağlantının varsayılan adı: 'Dişli kamaları'."""
    return {loc: f"{name} kamaları" for loc, name in zip(KEY_LOCATIONS, names)}


def key_fields(loc: str) -> list[str]:
    return [f"{loc}_key_{f}" for f in ("name", "form", *KEY_FIELDS)]


def press_fields(loc: str) -> list[str]:
    return [f"{loc}_press_{f}" for f in ("name", *PRESS_FIELDS, "fit", *PRESS_OPTIONS)]


def spline_fields(loc: str) -> list[str]:
    return [f"{loc}_spline_{f}" for f in ("name", *SPLINE_FIELDS, "centering")]


def masses_needed(names: tuple[str, str]) -> str:
    return f"Rijitlik hesabı için {names[0].lower()} ve {names[1].lower()} kütlesini girin (yoksa 0 yazın)."


def change_kinds(old: dict[str, Any], form: dict[str, Any]) -> dict[str, Any]:
    """Eleman türü değişince yeni form: yazılanlar durur, adı değiştirilmemiş bağlantılar yeni türün adını alır."""
    result = dict(form)
    for joint, titles in (("key", key_titles), ("press", press_titles), ("spline", spline_titles)):
        before, after = (titles(names_for_kinds(form_kinds(f))) for f in (old, form))
        for loc in KEY_LOCATIONS:
            if (form[f"{loc}_{joint}_name"] or "").strip() in ("", before[loc]):
                result[f"{loc}_{joint}_name"] = after[loc]
    return result


def place_gear(form: dict[str, Any], slot: int, values: dict[str, Any], drives: bool) -> dict[str, Any]:
    """Dişli hesabının sonucu mil formunun bir elemanına (0 ya da 1) yazılmış yeni form; verilen form değişmez.

    values: gear_sizing.transfer.shaft_values. drives: dişli bu mili döndürüyor (çark); değilse gücü öteki eleman verir.
    Elemanın yeri, kavrama yeri, bağlantısı, milin dönüş yönü ve öteki eleman olduğu gibi kalır."""
    result = copy.deepcopy(form)
    result[f"element{slot + 1}"] = KIND_NAMES["gear"]
    result = change_kinds(form, result)
    result |= {name: values[name] for name in ("power_kw", "speed_rpm")}
    result |= {element_field(slot, name): values[name] for name in ("pitch_diameter_mm", "pressure_angle_deg",
                                                                    "helix_angle_deg")}
    if values["hand"] is not None:
        result[element_field(slot, "hand")] = _chosen(values["hand"], HAND_CHOICES)
    if values["mass_kg"] is not None:
        result[MASS_SLOTS[slot]] = values["mass_kg"]
    result["power_input"] = tuple(POWER_CHOICES)[slot if drives else 1 - slot]
    return result


def is_positive(value: Any) -> bool:
    """Alandaki yazı sıfırdan büyük bir sayı mı?"""
    try:
        return not is_blank(value) and (parse_number(value, "") if isinstance(value, str) else value) > 0
    except InputError:
        return False


# --------------------------------------------------------------------------- sayı yazımı

# Virgül ya da nokta, ikisi de ondalık ayırıcıdır. Binlik ayırıcı yoktur.
_NUMBER = re.compile(r"[+-]?([0-9]+([.,][0-9]*)?|[.,][0-9]+)([eE][+-]?[0-9]+)?")
_GROUPED = re.compile(r"[+-]?[1-9][0-9]{0,2}[.,][0-9]{3}")


def parse_number(text: str, label: str) -> float:
    """Kullanıcının yazdığı sayı: "7,5" ve "7.5" aynıdır. Okunamayan yazımda değer tahmin edilmez."""
    cleaned = text.strip().replace("−", "-")
    shown = cleaned if len(cleaned) <= 30 else f"{cleaned[:30]}…"
    if "," in cleaned and "." in cleaned:
        raise InputError(f"{label}: “{shown}” hem nokta hem virgül içeriyor. Ondalık için yalnız birini kullanın, "
                         "binlik ayırıcı yazmayın (ör. 1500,5).")
    if not _NUMBER.fullmatch(cleaned):
        raise InputError(f"{label}: “{shown}” bir sayı değil. Birim ya da boşluk eklemeden yalnız sayı yazın (ör. 7,5).")
    value = float(cleaned.replace(",", "."))
    if not math.isfinite(value):
        raise InputError(f"{label}: “{shown}” çok büyük.")
    return value


def number_text(value: float | None) -> str:
    """Sayının formdaki yazılışı (7.5 → "7,5", 2.0 → "2"). parse_number aynı sayıyı geri verir."""
    if value is None:
        return ""
    return format(Decimal(repr(float(value))), "f").removesuffix(".0").replace(".", ",")


def looks_grouped(text: str | None) -> bool:
    """"20.000" gibi, binlik ayırıcı sanılabilecek yazım. Ondalık okunur; kullanıcıya bildirilir.

    Okunan sayı yazıldığı gibi görünüyorsa ("1,125") bildirilecek bir şey yoktur.
    """
    cleaned = (text or "").strip()
    return _GROUPED.fullmatch(cleaned) is not None and number_text(parse_number(cleaned, "")) != cleaned


class _NotRepresentable(Exception):
    """Girdi forma aktarılamıyor (bilinmeyen alan ya da yanlış tür)."""


# --------------------------------------------------------------------------- YAML okuma

def read_yaml(raw: bytes) -> Any:
    """Yüklenen dosyayı okur; sorunları Türkçe InputError ile bildirir."""
    if len(raw) > MAX_YAML_BYTES:
        raise InputError("Dosya 1 MB'tan büyük. Tasarım dosyası en fazla 1 MB olabilir.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("Dosya UTF-8 olarak okunamadı. Dosyayı UTF-8 kodlamasıyla kaydedin.") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" Sorunlu yer: {mark.line + 1}. satır, {mark.column + 1}. sütun." if mark is not None else ""
        raise InputError(f"Tasarım dosyası okunamadı, biçim hatası var.{where}") from exc
    except (ValueError, RecursionError) as exc:     # geçersiz tarih, aşırı iç içe yapı
        raise InputError("Tasarım dosyası okunamadı, içinde geçersiz bir değer var.") from exc
    if data is None:
        raise InputError("Tasarım dosyası boş.")
    return data


def strip_catalog(data: Any) -> tuple[Any, bool]:
    """Katalog yolunu çıkarır. Arayüz, YAML'dan gelen hiçbir dosya yolunu açmaz."""
    block = data.get("bearings_design") if isinstance(data, dict) else None
    if not isinstance(block, dict) or "catalog" not in block:
        return data, False
    data = copy.deepcopy(data)
    return data, data["bearings_design"].pop("catalog") is not None


# --------------------------------------------------------------------------- YAML → form

def _dict(value: Any, allowed: set[str]) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - allowed:
        raise _NotRepresentable
    return value


def _list(value: Any) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise _NotRepresentable
    return value


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _NotRepresentable
    try:
        number = float(value)
    except OverflowError as exc:
        raise _NotRepresentable from exc
    if not math.isfinite(number):
        raise _NotRepresentable
    return number


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        raise _NotRepresentable
    return " ".join(str(value).split())


def _cell(column: str, value: Any) -> str | float | None:
    if column in TEXT_COLUMNS:
        return _text(value) or None
    return AUTO_TEXT if column == "beta_k" and is_auto(value) else _number(value)


def _rows(value: Any, columns: dict[str, str]) -> list[dict[str, Any]]:
    rows = []
    for item in _list(value):
        if not isinstance(item, dict):
            raise _NotRepresentable
        item = _dict(item, set(columns))
        rows.append({c: _cell(c, item.get(c)) for c in columns})
    return rows


def _chosen(value: Any, choices: dict[str, Any]) -> str:
    """Dosyadaki değerin seçim listesindeki yazısı."""
    for text, known in choices.items():
        if type(value) is type(known) and value == known:
            return text
    raise _NotRepresentable


def _convert_elements(top: dict[str, Any], listed: bool) -> dict[str, Any]:
    form: dict[str, Any] = {}
    if listed:
        items = _list(top["elements"])
        if len(items) != 2 or not all(isinstance(item, dict) for item in items):
            raise _NotRepresentable
        items = [dict(item) for item in items]
        kinds = tuple(_chosen(item.pop("type", None), KIND_CHOICES) for item in items)
    else:
        items = [_dict(top.get(kind), {"x_mm", "pitch_diameter_mm", "pressure_angle_deg"} if kind == "gear"
                       else {"x_mm"}) for kind in DEFAULT_KINDS]
        kinds = tuple(KIND_NAMES[kind] for kind in DEFAULT_KINDS)
    form["element1"], form["element2"] = kinds
    for slot, item in enumerate(items):
        own = ELEMENT_FIELDS[KIND_CHOICES[kinds[slot]]]
        _dict(item, set(own) | ({"hand"} if "helix_angle_deg" in own else set()))
        for fields in ELEMENT_FIELDS.values():
            for name, (_, default) in fields.items():
                form.setdefault(element_field(slot, name), default)
        for name, (_, default) in own.items():
            form[element_field(slot, name)] = _number(item.get(name, default))
        hand = item.get("hand")
        form[element_field(slot, "hand")] = None if hand is None else _chosen(hand, HAND_CHOICES)
    form["power_input"] = _chosen(top.get("power_input", 2), POWER_CHOICES)
    form["rotation"] = _chosen(top.get("rotation", "cw"), ROTATION_CHOICES)
    form["extra_loads"] = _rows(top.get("extra_loads"), LOAD_COLUMNS)
    return form


def _by_location(value: Any, fields: set[str], listed: bool) -> dict[str, dict[str, Any]]:
    """Feder, sıkı geçme ya da kamalı mil listesi: elemanın ön eki (KEY_LOCATIONS) → bağlantının alanları."""
    result: dict[str, dict[str, Any]] = {}
    for item in _list(value):
        if not isinstance(item, dict):
            raise _NotRepresentable
        item = _dict(item, {"name", "location", *fields})
        location = _chosen(item.get("location"), {loc: i + 1 if listed else loc for i, loc in enumerate(KEY_LOCATIONS)})
        if location in result:
            raise _NotRepresentable
        result[location] = item
    return result


def _convert(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise _NotRepresentable
    listed = "elements" in data
    top = _dict(data, {p.split(".")[0] for p, _ in BASE_FIELDS.values()}
                | {"elements" if listed else kind for kind in DEFAULT_KINDS}
                | {"rotation", "power_input", "extra_loads"}
                | {"fatigue", "bearings_design", "keys", "press_fits", "splines", "cad", "stiffness"})
    form = _convert_elements(top, listed)
    names = names_for_kinds(form_kinds(form))
    for block, optional in (("bearings", {"locating"}), ("material", set())):
        _dict(top.get(block), {p.split(".")[1] for p, _ in BASE_FIELDS.values() if p.startswith(block + ".")} | optional)
    form["locating"] = _chosen((top.get("bearings") or {}).get("locating", "A"), {name: name for name in BEARING_NAMES})
    for field, (path, _) in BASE_FIELDS.items():
        head, _, tail = path.partition(".")
        value = top.get(head)
        form[field] = _number((value or {}).get(tail) if tail else value)

    fat = _dict(top.get("fatigue"), {"material", "surface", "steps", "sections", "torque_ratio"})
    form["fatigue_on"] = top.get("fatigue") is not None
    material = _dict(fat.get("material"), set(FATIGUE_FIELDS))
    for field in FATIGUE_FIELDS:
        form[field] = _number(material.get(field))
    surface = fat.get("surface")
    form["surface"] = None
    if surface is not None:
        key = normalize_surface(surface) if isinstance(surface, str) else None
        if key is None:
            raise _NotRepresentable
        form["surface"] = SURFACE_NAMES[key]
    ratio = _number(fat.get("torque_ratio", 1))
    form["torsion"] = next((name for name, value in TORSION_TYPES.items() if value == ratio), CUSTOM_TORSION)
    form["torque_ratio"] = ratio if form["torsion"] == CUSTOM_TORSION else None
    form["steps"] = _rows(fat.get("steps"), STEP_COLUMNS)
    form["sections"] = _rows(fat.get("sections"), SECTION_COLUMNS)

    bearings = _dict(top.get("bearings_design"), {"life_hours", "free_bearing"})
    form["bearings_on"] = top.get("bearings_design") is not None
    form["life_hours"] = _number(bearings.get("life_hours"))
    form["free_bearing"] = _chosen(bearings.get("free_bearing", "ball"), FREE_BEARING_CHOICES)

    keys = _by_location(top.get("keys"), {"form", *KEY_FIELDS}, listed)
    presses = _by_location(top.get("press_fits"), {"fit", *PRESS_FIELDS, *PRESS_OPTIONS}, listed)
    splines = _by_location(top.get("splines"), {"centering", *SPLINE_FIELDS}, listed)
    if len({*keys, *presses, *splines}) < len(keys) + len(presses) + len(splines):       # bir elemanda iki bağlantı
        raise _NotRepresentable
    form["keep_listed"] = listed and bool(splines)       # form_to_data: 'elements' ile açılan kamalı milli dosya
    titles, press_names, spline_names = key_titles(names), press_titles(names), spline_titles(names)
    for loc in KEY_LOCATIONS:
        form[f"{loc}_joint"] = next((joint for joint, items in ((KEY_JOINT, keys), (PRESS_JOINT, presses),
                                                                (SPLINE_JOINT, splines)) if loc in items), NO_JOINT)
        item = splines.get(loc, {})
        form[f"{loc}_spline_name"] = _text(item.get("name")) if loc in splines else spline_names[loc]
        form[f"{loc}_spline_centering"] = _chosen(item.get("centering", CENTERING_INNER), CENTERING_CHOICES)
        for field in SPLINE_FIELDS:
            form[f"{loc}_spline_{field}"] = _number(item.get(field))
        item = presses.get(loc, {})
        form[f"{loc}_press_name"] = _text(item.get("name")) if loc in presses else press_names[loc]
        form[f"{loc}_press_fit"] = _chosen(AUTO if is_auto(item.get("fit", AUTO)) else item["fit"], FIT_CHOICES)
        for field, (_, default) in (PRESS_FIELDS | PRESS_OPTIONS).items():
            missing = default if loc not in presses or field in PRESS_OPTIONS else None
            form[f"{loc}_press_{field}"] = _number(item.get(field, missing))
        item = keys.get(loc, {})
        form[f"{loc}_key_name"] = _text(item.get("name")) if loc in keys else titles[loc]
        shape = _text(item.get("form", "A")).upper()
        if shape not in KEY_FORMS:
            raise _NotRepresentable
        form[f"{loc}_key_form"] = shape
        for field in KEY_FIELDS:
            form[f"{loc}_key_{field}"] = _number(item.get(field))

    mass_fields = {MASS_LIST} if listed else set(MASS_SLOTS)
    stiff = _dict(top.get("stiffness"), {*mass_fields, *STIFFNESS_FIELDS, "density_kg_m3", "limits", "shear_deformation"})
    form["stiffness_density"] = _number(stiff.get("density_kg_m3"))
    cad = _dict(top.get("cad"), {"fillets", "chamfer_mm", "density_kg_m3", "report"})
    report = _dict(cad.get("report"), {"project", "author", "sources", "assumptions"})
    form["geometry_on"] = top.get("cad") is not None and (bool(set(cad) - {"report"}) or not report)
    form["fillets"] = _rows(cad.get("fillets"), FILLET_COLUMNS)
    form["chamfer_mm"] = _number(cad.get("chamfer_mm", 0))
    form["density_kg_m3"] = _number(cad.get("density_kg_m3", 7850 if form["stiffness_density"] is None
                                            else form["stiffness_density"]))
    form["project"], form["author"] = _text(report.get("project")), _text(report.get("author"))
    for field in ("sources", "assumptions"):
        form[field] = "\n".join(_text(v) for v in _list(report.get(field)))

    limits = _dict(stiff.get("limits"), set(STIFFNESS_LIMITS))
    form["stiffness_on"] = top.get("stiffness") is not None
    masses = _list(stiff.get(MASS_LIST)) if listed else [stiff.get(f) for f in MASS_SLOTS]
    if len(masses) not in (0, 2):
        raise _NotRepresentable
    for field, value in zip(MASS_SLOTS, masses or (None, None)):
        form[field] = _number(value)
    for source, fields in ((stiff, STIFFNESS_FIELDS), (limits, STIFFNESS_LIMITS)):
        for field, (_, default) in fields.items():
            form[field] = _number(source.get(field, default))
    form["shear_deformation"] = stiff.get("shear_deformation", True)
    if not isinstance(form["shear_deformation"], bool):
        raise _NotRepresentable
    return form


def form_from_data(data: Any) -> dict[str, Any]:
    """YAML sözlüğünü forma çevirir (katalog yolu önceden çıkarılmış olmalı).

    Sayı olarak okunabilen ama hesaba uygun olmayan değerler (ör. güç 0) ve eksik alanlar forma
    aktarılır; kullanıcı formda düzeltir. Forma sığmayan girdide doğrulama hatası yükseltilir.
    """
    if isinstance(data, dict) and "gear_pair" in data:
        raise InputError("Bu bir dişli tasarımı; Dişli çifti sayfasında açın.")
    data, _ = strip_catalog(data)
    problem = InputError("Tasarım dosyasının yapısı mil girdisine uymuyor.")
    try:
        parse_input(data)
    except InputError as exc:
        problem = exc
    except (OverflowError, TypeError, RecursionError):
        problem = InputError("Dosyada kabul edilmeyen bir değer var (ör. çok büyük sayı).")
    try:
        return _convert(data)
    except _NotRepresentable:
        raise problem from None


# --------------------------------------------------------------------------- form → YAML

def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) \
        or (isinstance(value, str) and not value.strip())


def _required(value: Any, label: str) -> int | float:
    """Formdaki metin ya da sayı → YAML sayısı (2.0 → 2; dosya okunaklı kalsın)."""
    if is_blank(value):
        raise InputError(f"{label} boş. Bir değer girin.")
    number = parse_number(value, label) if isinstance(value, str) else float(value)
    return int(number) if number.is_integer() and abs(number) < 1e15 else number


def _table_value(column: str, value: Any, label: str) -> str | int | float:
    if column in TEXT_COLUMNS:
        return value.strip()
    if column == "beta_k" and isinstance(value, str) and ascii_key(value) in (AUTO_TEXT, AUTO):
        return AUTO
    return _required(value, label)


def _table(rows: list[dict[str, Any]], title: str, columns: dict[str, str],
           optional: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """Tamamen boş satırları atlar; yarım kalan satırı satır numarasıyla bildirir."""
    result = []
    for number, row in enumerate(rows, start=1):
        filled = {c: row.get(c) for c in columns if not is_blank(row.get(c))}
        if not filled:
            continue
        missing = [columns[c] for c in columns if c not in filled and c not in optional]
        if "beta_k" in columns and "beta_k" not in filled:
            if "alpha_k" not in filled and "eta_k" not in filled:
                missing.append("βk (ya da αk ile ηk)")
            else:
                missing += [columns[c] for c in ("alpha_k", "eta_k") if c not in filled]
        if missing:
            raise InputError(f"{title}, {number}. satır: {', '.join(missing)} boş.")
        result.append({c: _table_value(c, v, f"{title}, {number}. satır, {columns[c]}") for c, v in filled.items()})
    return result


# Kütleler eksikken 'stiffness' bloğu yazılmadığı için milin E'si ve yoğunluğu sıkı geçmeye de ulaşmaz
SHAFT_VALUES_UNUSED = ("Kütleler girilene kadar sıkı geçme hesabında mil için yazdığınız E ve yoğunluk kullanılmaz; "
                       "210 GPa ve 7850 kg/m³ alınır.")


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def stiffness_pending(form: dict[str, Any]) -> bool:
    """Rijitlik hesabı açık ama kütlelerden biri henüz girilmemiş."""
    return bool(form["stiffness_on"]) and any(is_blank(form[f]) for f in MASS_SLOTS)


def _element_items(form: dict[str, Any], names: tuple[str, str]) -> list[dict[str, Any]]:
    """Elemanların dosyadaki karşılığı. Varsayılanında duran isteğe bağlı alanlar yazılmaz."""
    kinds = form_kinds(form)
    items = []
    for slot, (kind, element) in enumerate(zip(kinds, names)):
        item: dict[str, Any] = {"type": kind}
        for name, (label, default) in ELEMENT_FIELDS[kind].items():
            if name == "x_mm":
                label = f"{element} {label}"
            elif kinds[0] == kinds[1]:
                label = f"{element}, {label[0].lower()}{label[1:]}"
            value = _required(form[element_field(slot, name)], label)
            if value != default:
                item[name] = value
        if item.get("helix_angle_deg"):
            hand = form[element_field(slot, "hand")]
            if is_blank(hand):
                raise InputError(f"{element}: helis yönü boş. Helis açısı 0'dan büyükse 'Sağ' ya da 'Sol' seçin.")
            item["hand"] = HAND_CHOICES[hand]
        items.append(item)
    return items


def _press_item(form: dict[str, Any], loc: str, title: str, location: str | int) -> dict[str, Any]:
    """Sıkı geçmenin dosyadaki karşılığı. Varsayılanında duran isteğe bağlı alanlar yazılmaz."""
    def number(field: str, label: str) -> int | float:
        return _required(form[f"{loc}_press_{field}"], f"{title}, {label}")
    item = {"name": (form[f"{loc}_press_name"] or "").strip() or title, "location": location,
            **{field: number(field, label) for field, (label, _) in PRESS_FIELDS.items()}}
    if (fit := FIT_CHOICES[form[f"{loc}_press_fit"]]) != AUTO:
        item["fit"] = fit
    for field, (label, default) in PRESS_OPTIONS.items():
        if (value := number(field, label)) != default:
            item[field] = value
    return item


def _spline_item(form: dict[str, Any], loc: str, title: str, location: str | int) -> dict[str, Any]:
    """Kamalı milin dosyadaki karşılığı. Merkezleme yalnız yandan ise yazılır."""
    item = {"name": (form[f"{loc}_spline_name"] or "").strip() or title, "location": location,
            **{f: _required(form[f"{loc}_spline_{f}"], f"{title}, {label}") for f, label in SPLINE_FIELDS.items()}}
    if (centering := CENTERING_CHOICES[form[f"{loc}_spline_centering"]]) != CENTERING_INNER:
        item["centering"] = centering
    return item


def form_to_data(form: dict[str, Any]) -> dict[str, Any]:
    """Formu parse_input'a verilecek YAML sözlüğüne çevirir. Boş zorunlu alanda InputError verir.

    Tek düz dişli ve kaplinden oluşan, yeni seçeneklerin hepsi varsayılanında duran tasarım eski biçimde
    ('gear' ve 'coupling'), öbürleri 'elements' listesiyle yazılır. 'elements' ile açılmış kamalı milli tasarımın
    biçimi değişmez.
    Rijitlik kütleleri eksikse 'stiffness' bloğu yazılmaz (bkz. stiffness_pending)."""
    data: dict[str, Any] = {}
    names = names_for_kinds(form_kinds(form))
    extra = [{c: v for c, v in row.items() if v != 0 or c not in ("fy_n", "fz_n", "fa_n")}
             for row in _table(form["extra_loads"], "Ek kuvvetler", LOAD_COLUMNS, optional=("name", "fy_n", "fz_n", "fa_n"))]
    options = {"rotation": ROTATION_CHOICES[form["rotation"]], "power_input": POWER_CHOICES[form["power_input"]]}
    for field, (path, label) in BASE_FIELDS.items():
        if field == "yield_strength_mpa":        # dosyada elemanlar yatakların arkasından gelir
            items = _element_items(form, names)
            splined = any(form[f"{loc}_joint"] == SPLINE_JOINT for loc in KEY_LOCATIONS)
            old = (form_kinds(form) == DEFAULT_KINDS and options == DEFAULT_OPTIONS and form["locating"] == "A"
                   and not extra and not {"helix_angle_deg", "mesh_angle_deg"} & set(items[0])
                   and not (form["keep_listed"] and splined))
            if old:
                data.update({item.pop("type"): item for item in items})
            else:
                data.update({k: v for k, v in options.items() if v != DEFAULT_OPTIONS[k]})
                if form["locating"] != "A":
                    data["bearings"]["locating"] = form["locating"]
                data["elements"] = items
            if extra:
                data["extra_loads"] = extra
        head, _, tail = path.partition(".")
        value = _required(form[field], label)
        if tail:
            data.setdefault(head, {})[tail] = value
        else:
            data[head] = value

    if form["fatigue_on"]:
        material = {f: _required(form[f], label) for f, label in FATIGUE_FIELDS.items()}
        if is_blank(form["surface"]):
            raise InputError("Yüzey kalitesi boş. Listeden bir yüzey seçin.")
        ratio = _required(TORSION_TYPES.get(form["torsion"], form["torque_ratio"]), "Burulma oranı Tmin/Tmax")
        data["fatigue"] = {
            "material": material,
            "surface": form["surface"],
            "steps": _table(form["steps"], "Kademeler", STEP_COLUMNS),
            "sections": _table(form["sections"], "Kritik kesitler", SECTION_COLUMNS,
                               optional=("beta_k", "alpha_k", "eta_k")),
        }
        if ratio != 1:
            data["fatigue"]["torque_ratio"] = ratio
    if form["bearings_on"]:
        data["bearings_design"] = {"life_hours": _required(form["life_hours"], "Hedef rulman ömrü")}
        if (kind := FREE_BEARING_CHOICES[form["free_bearing"]]) != "ball":
            data["bearings_design"]["free_bearing"] = kind
    keys = []
    for number, (loc, title) in enumerate(key_titles(names).items(), start=1):
        if form[f"{loc}_joint"] == KEY_JOINT:
            keys.append({
                "name": (form[f"{loc}_key_name"] or "").strip() or title,
                "location": loc if old else number,
                "form": form[f"{loc}_key_form"],
                **{f: _required(form[f"{loc}_key_{f}"], f"{title}, {label}") for f, label in KEY_FIELDS.items()},
            })
    if keys:
        data["keys"] = keys
    presses = [_press_item(form, loc, title, loc if old else number)
               for number, (loc, title) in enumerate(press_titles(names).items(), start=1)
               if form[f"{loc}_joint"] == PRESS_JOINT]
    if presses:
        data["press_fits"] = presses
    splines = [_spline_item(form, loc, title, loc if old else number)
               for number, (loc, title) in enumerate(spline_titles(names).items(), start=1)
               if form[f"{loc}_joint"] == SPLINE_JOINT]
    if splines:
        data["splines"] = splines

    cad: dict[str, Any] = {}
    if form["geometry_on"]:
        cad["fillets"] = _table(form["fillets"], "Yuvarlatmalar", FILLET_COLUMNS)
        cad["chamfer_mm"] = _required(form["chamfer_mm"], "Uç pahı")
        cad["density_kg_m3"] = _required(form["density_kg_m3"], "Yoğunluk")
    report: dict[str, Any] = {f: form[f].strip() for f in ("project", "author") if (form[f] or "").strip()}
    report.update({f: _lines(form[f]) for f in ("sources", "assumptions") if _lines(form[f])})
    if report:
        cad["report"] = report
    if cad:
        data["cad"] = cad

    if form["stiffness_on"] and not stiffness_pending(form):
        masses = [_required(form[f], f"{name} kütlesi") for f, name in zip(MASS_SLOTS, names)]
        block: dict[str, Any] = dict(zip(MASS_SLOTS, masses)) if old else {MASS_LIST: masses}
        block.update({f: _required(form[f], label) for f, (label, _) in STIFFNESS_FIELDS.items()})
        if not is_blank(form["stiffness_density"]):
            block["density_kg_m3"] = _required(form["stiffness_density"], "Yoğunluk")
        if not form["shear_deformation"]:
            block["shear_deformation"] = False
        block["limits"] = {f: _required(form[f], label) for f, (label, _) in STIFFNESS_LIMITS.items()}
        data["stiffness"] = block
    return data


def dump_yaml(data: dict[str, Any]) -> bytes:
    """İndirilecek YAML (UTF-8, Türkçe karakterler olduğu gibi)."""
    header = "# Mil boyutlandırma girdisi – arayüzden kaydedildi\n"
    return (header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)).encode("utf-8")

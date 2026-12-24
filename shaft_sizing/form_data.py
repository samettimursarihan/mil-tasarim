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

from .fatigue import TORSION_TYPES
from .fatigue_tables import SURFACE_NAMES, normalize_surface
from .input_loader import MASS_FIELDS, InputError, parse_input

MAX_YAML_BYTES = 1024 * 1024
KEY_LOCATIONS = ("gear", "coupling")
KEY_FORMS = ("A", "B")
CUSTOM_TORSION = "Özel oran"
TORSION_CHOICES = (*TORSION_TYPES, CUSTOM_TORSION)

# form alanı → (YAML yolu, hata mesajındaki ad)
BASE_FIELDS: dict[str, tuple[str, str]] = {
    "power_kw": ("power_kw", "Güç"),
    "speed_rpm": ("speed_rpm", "Devir"),
    "bearing_a_mm": ("bearings.a_mm", "A yatağı konumu"),
    "bearing_b_mm": ("bearings.b_mm", "B yatağı konumu"),
    "gear_x_mm": ("gear.x_mm", "Dişli konumu"),
    "pitch_diameter_mm": ("gear.pitch_diameter_mm", "Taksimat çapı"),
    "pressure_angle_deg": ("gear.pressure_angle_deg", "Kavrama açısı"),
    "coupling_x_mm": ("coupling.x_mm", "Kaplin konumu"),
    "yield_strength_mpa": ("material.yield_strength_mpa", "Akma dayanımı Re"),
    "safety_factor": ("safety_factor", "Emniyet katsayısı S"),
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
# alan → (hata mesajındaki ad, varsayılan); kütlelerin varsayılanı yoktur
STIFFNESS_FIELDS: dict[str, tuple[str, float | None]] = {
    "gear_mass_kg": ("Dişli kütlesi", None),
    "coupling_mass_kg": ("Kaplin kütlesi", None),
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
KEY_TITLES = {"gear": "Dişli federi", "coupling": "Kaplin federi"}

# Tablolar: sütun → mesajdaki ad
STEP_COLUMNS = {"start_mm": "başlangıç", "end_mm": "bitiş", "diameter_mm": "çap"}
SECTION_COLUMNS = {"name": "ad", "x_mm": "x", "notch": "çentik türü", "beta_k": "βk", "alpha_k": "αk", "eta_k": "ηk"}
FILLET_COLUMNS = {"x_mm": "x", "r_mm": "r"}
TEXT_COLUMNS = ("name", "notch")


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


def _rows(value: Any, columns: dict[str, str]) -> list[dict[str, Any]]:
    rows = []
    for item in _list(value):
        if not isinstance(item, dict):
            raise _NotRepresentable
        item = _dict(item, set(columns))
        rows.append({c: (_text(item.get(c)) or None) if c in TEXT_COLUMNS else _number(item.get(c))
                     for c in columns})
    return rows


def _convert(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise _NotRepresentable
    top = _dict(data, {p.split(".")[0] for p, _ in BASE_FIELDS.values()}
                | {"fatigue", "bearings_design", "keys", "cad", "stiffness"})
    form: dict[str, Any] = {}
    for block in ("bearings", "gear", "coupling", "material"):
        _dict(top.get(block), {p.split(".")[1] for p, _ in BASE_FIELDS.values() if p.startswith(block + ".")})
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

    bearings = _dict(top.get("bearings_design"), {"life_hours"})
    form["bearings_on"] = top.get("bearings_design") is not None
    form["life_hours"] = _number(bearings.get("life_hours"))

    keys: dict[str, dict[str, Any]] = {}
    for item in _list(top.get("keys")):
        if not isinstance(item, dict):
            raise _NotRepresentable
        item = _dict(item, {"name", "location", "form", *KEY_FIELDS})
        location = item.get("location")
        if location not in KEY_LOCATIONS or location in keys:
            raise _NotRepresentable
        keys[location] = item
    for loc in KEY_LOCATIONS:
        item = keys.get(loc, {})
        form[f"{loc}_key_on"] = loc in keys
        form[f"{loc}_key_name"] = _text(item.get("name")) if loc in keys else KEY_TITLES[loc]
        shape = _text(item.get("form", "A")).upper()
        if shape not in KEY_FORMS:
            raise _NotRepresentable
        form[f"{loc}_key_form"] = shape
        for field in KEY_FIELDS:
            form[f"{loc}_key_{field}"] = _number(item.get(field))

    cad = _dict(top.get("cad"), {"fillets", "chamfer_mm", "density_kg_m3", "report"})
    report = _dict(cad.get("report"), {"project", "author", "sources", "assumptions"})
    form["geometry_on"] = top.get("cad") is not None and (bool(set(cad) - {"report"}) or not report)
    form["fillets"] = _rows(cad.get("fillets"), FILLET_COLUMNS)
    form["chamfer_mm"] = _number(cad.get("chamfer_mm", 0))
    form["density_kg_m3"] = _number(cad.get("density_kg_m3", 7850))
    form["project"], form["author"] = _text(report.get("project")), _text(report.get("author"))
    for field in ("sources", "assumptions"):
        form[field] = "\n".join(_text(v) for v in _list(report.get(field)))

    stiff = _dict(top.get("stiffness"), {*STIFFNESS_FIELDS, "density_kg_m3", "limits", "shear_deformation"})
    limits = _dict(stiff.get("limits"), set(STIFFNESS_LIMITS))
    form["stiffness_on"] = top.get("stiffness") is not None
    for source, fields in ((stiff, STIFFNESS_FIELDS), (limits, STIFFNESS_LIMITS)):
        for field, (_, default) in fields.items():
            form[field] = _number(source.get(field, default))
    form["stiffness_density"] = _number(stiff.get("density_kg_m3"))
    form["shear_deformation"] = stiff.get("shear_deformation", True)
    if not isinstance(form["shear_deformation"], bool):
        raise _NotRepresentable
    return form


def form_from_data(data: Any) -> dict[str, Any]:
    """YAML sözlüğünü forma çevirir (katalog yolu önceden çıkarılmış olmalı).

    Sayı olarak okunabilen ama hesaba uygun olmayan değerler (ör. güç 0) ve eksik alanlar forma
    aktarılır; kullanıcı formda düzeltir. Forma sığmayan girdide doğrulama hatası yükseltilir.
    """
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
        result.append({c: v.strip() if c in TEXT_COLUMNS else _required(v, f"{title}, {number}. satır, {columns[c]}")
                       for c, v in filled.items()})
    return result


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def stiffness_pending(form: dict[str, Any]) -> bool:
    """Rijitlik hesabı açık ama kütlelerden biri henüz girilmemiş."""
    return bool(form["stiffness_on"]) and any(is_blank(form[f]) for f in MASS_FIELDS)


def form_to_data(form: dict[str, Any]) -> dict[str, Any]:
    """Formu parse_input'a verilecek YAML sözlüğüne çevirir. Boş zorunlu alanda InputError verir.

    Rijitlik kütleleri eksikse 'stiffness' bloğu yazılmaz (bkz. stiffness_pending)."""
    data: dict[str, Any] = {}
    for field, (path, label) in BASE_FIELDS.items():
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
    keys = []
    for loc in KEY_LOCATIONS:
        if form[f"{loc}_key_on"]:
            title = KEY_TITLES[loc]
            keys.append({
                "name": (form[f"{loc}_key_name"] or "").strip() or title,
                "location": loc,
                "form": form[f"{loc}_key_form"],
                **{f: _required(form[f"{loc}_key_{f}"], f"{title}, {label}") for f, label in KEY_FIELDS.items()},
            })
    if keys:
        data["keys"] = keys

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
        block = {f: _required(form[f], label) for f, (label, _) in STIFFNESS_FIELDS.items()}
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

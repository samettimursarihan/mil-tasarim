"""YAML girdisini okur, doğrular ve SI birimlerine çevirir."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from .assembly import DesignError, InputError, num_mm
from .cad_checks import validate_cad_geometry
from .calculations import angular_velocity
from .elements import KIND_NAMES, genitive, names_for_kinds
from .fatigue import POSITION_TOL, beta_from_alpha_eta, step_transitions
from .fatigue_tables import SURFACE_NAMES, normalize_surface
from .models import (
    BearingDesignInput,
    BearingSpec,
    CadInput,
    CouplingInput,
    ElementInput,
    ExtraLoadInput,
    FatigueInput,
    FatigueMaterial,
    FilletInput,
    GearInput,
    KeyInput,
    NotchSection,
    PressFitInput,
    PulleyInput,
    ShaftInput,
    ShaftStep,
    SplineInput,
    StiffnessInput,
)
from .notch import KIND_SPLINE, KIND_STEP, NOTCH_KINDS, normalize_notch
from .press_fit import FITS
from .spline import LOAD_SHARES
from .stiffness import poisson_ratio, tr_g

POSITION_TOL_MM = 1e-9
POISSON_RANGE = (0.0, 0.5)

SCHEMA: dict[str, Any] = {        # eski biçim: 1. eleman dişli, 2. eleman kaplin
    "power_kw": None,
    "speed_rpm": None,
    "bearings": {"a_mm": None, "b_mm": None},
    "gear": {"x_mm": None, "pitch_diameter_mm": None, "pressure_angle_deg": None},
    "coupling": {"x_mm": None},
    "material": {"yield_strength_mpa": None},
    "safety_factor": None,
}
ELEMENTS_SCHEMA: dict[str, Any] = {k: v for k, v in SCHEMA.items() if k not in ("gear", "coupling")} | {"elements": None}

# eleman türü → (zorunlu alanlar, isteğe bağlı alanlar)
ELEMENT_FIELDS: dict[str, tuple[set[str], set[str]]] = {
    "gear": ({"x_mm", "pitch_diameter_mm", "pressure_angle_deg"}, {"helix_angle_deg", "hand", "mesh_angle_deg"}),
    "pulley": ({"x_mm", "diameter_mm", "force_factor"}, {"pull_angle_deg"}),
    "coupling": ({"x_mm"}, set()),
}
HANDS = ("right", "left")
ROTATIONS = {"cw": 1, "ccw": -1}
BEARING_NAMES = ("A", "B")
BEARING_KINDS = ("ball", "roller")
MAX_HELIX_DEG = 45.0
AUTO = "auto"                     # beta_k: βk'yi, fit: geçmeyi program seçer

OPTIONAL_TOP_LEVEL = {"fatigue", "bearings_design", "keys", "press_fits", "splines", "cad", "stiffness", "rotation",
                      "power_input", "extra_loads"}
DEFAULT_CATALOG = Path(__file__).resolve().parent / "data" / "bearing_catalog.yaml"

FATIGUE_SCHEMA: dict[str, Any] = {
    "material": {
        "fatigue_strength_mpa": None,
        "bending_yield_mpa": None,
        "tensile_strength_mpa": None,
        "shear_allowable_mpa": None,
    },
    "surface": None,
    "steps": None,
    "sections": None,
}


def _check_keys(data: Any, schema: dict[str, Any], prefix: str = "", optional: set[str] = frozenset(),
                nested_optional: dict[str, set[str]] | None = None) -> None:
    """nested_optional: alt blok → o blokta verilmesi zorunlu olmayan alanlar."""
    where = f"'{prefix}'" if prefix else "dosyanın en üst seviyesi"
    if not isinstance(data, dict):
        raise InputError(f"{where} bir anahtar-değer listesi olmalı.")
    for key, sub in schema.items():
        path = f"{prefix}.{key}" if prefix else key
        if key not in data:
            raise InputError(f"Zorunlu alan eksik: '{path}'.")
        if isinstance(sub, dict):
            _check_keys(data[key], sub, path, (nested_optional or {}).get(key, frozenset()))
    unknown = sorted(set(data) - set(schema) - set(optional))
    if unknown:
        names = ", ".join(f"'{prefix + '.' if prefix else ''}{k}'" for k in unknown)
        raise InputError(f"Bilinmeyen alan(lar): {names}. Yazım hatası olabilir.")


def _number(data: dict[str, Any], path: str) -> float:
    value: Any = data
    for part in path.split("."):
        value = value[part]
    return _as_number(value, path)


def _as_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"'{path}' bir sayı olmalı (girilen: {value!r}).")
    if not math.isfinite(value):
        raise InputError(f"'{path}' sonlu bir sayı olmalı (girilen: {value!r}).")
    return float(value)


def _positive(data: dict[str, Any], path: str, label: str) -> float:
    v = _number(data, path)
    if v <= 0:
        raise InputError(f"{label} ('{path}') sıfırdan büyük olmalı (girilen: {v:g}).")
    return v


def _choice(value: Any, path: str, label: str, options: tuple) -> Any:
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value not in options:
        listed = " ya da ".join(str(o) for o in options)
        raise InputError(f"{label} ('{path}') {listed} olmalı (girilen: {value!r}).")
    return value


def _parse_element(item: Any, path: str) -> ElementInput:
    """Yeni biçimdeki bir eleman (uzunluklar m, açılar rad)."""
    if not isinstance(item, dict):
        raise InputError(f"'{path}' bir anahtar-değer listesi olmalı.")
    if "type" not in item:
        raise InputError(f"Zorunlu alan eksik: '{path}.type'.")
    kind = item["type"]
    if not isinstance(kind, str) or kind not in ELEMENT_FIELDS:
        raise InputError(f"Bilinmeyen eleman türü ('{path}.type'): {kind!r}. Geçerli türler: "
                         + ", ".join(f"{k} ({n.lower()})" for k, n in KIND_NAMES.items()) + ".")
    required, optional = ELEMENT_FIELDS[kind]
    _check_item(item, required | {"type"}, optional, path)

    def number(field: str, default: float | None = None) -> float:
        return _as_number(item.get(field, default), f"{path}.{field}")

    def positive(field: str, label: str) -> float:
        value = number(field)
        if value <= 0:
            raise InputError(f"{label} ('{path}.{field}') sıfırdan büyük olmalı (girilen: {value:g}).")
        return value

    x = number("x_mm") * 1e-3
    if kind == "coupling":
        return CouplingInput(x)
    if kind == "pulley":
        factor = number("force_factor")
        if factor < 1:
            raise InputError(f"Mil kuvveti katsayısı k ('{path}.force_factor') en az 1 olmalı (girilen: {factor:g}).")
        return PulleyInput(x, positive("diameter_mm", "Kasnak çapı") * 1e-3, factor,
                           math.radians(number("pull_angle_deg", 0.0)))
    diameter = positive("pitch_diameter_mm", "Taksimat çapı")
    alpha, beta = number("pressure_angle_deg"), number("helix_angle_deg", 0.0)
    if not 0 < alpha < 45:
        raise InputError(f"Kavrama açısı ('{path}.pressure_angle_deg') 0° ile 45° arasında olmalı "
                         f"(girilen: {alpha:g}°). Standart değer genellikle 20°'dir.")
    if not 0 <= beta <= MAX_HELIX_DEG:
        raise InputError(f"Helis açısı ('{path}.helix_angle_deg') 0° ile {MAX_HELIX_DEG:g}° arasında olmalı "
                         f"(girilen: {beta:g}°).")
    if beta > 0 and "hand" not in item:
        raise InputError(f"Zorunlu alan eksik: '{path}.hand'. Helis açısı 0'dan büyükse helis yönü "
                         "(right: sağ, left: sol) gerekir.")
    hand = _choice(item.get("hand", "right"), f"{path}.hand", "Helis yönü", HANDS)
    return GearInput(x, diameter * 1e-3, math.radians(alpha), math.radians(beta), hand,
                     math.radians(number("mesh_angle_deg", 0.0)))


def _parse_elements(data: Any, bearings_mm: tuple[tuple[str, float], ...]) -> tuple[ElementInput, ElementInput]:
    if not isinstance(data, list) or len(data) != 2:
        count = f"{len(data)} eleman" if isinstance(data, list) else repr(data)
        raise InputError(f"'elements' tam iki elemandan oluşan bir liste olmalı (girilen: {count}).")
    paths = [f"elements[{i}]" for i in (1, 2)]
    elements = tuple(_parse_element(item, path) for item, path in zip(data, paths))
    names = names_for_kinds(tuple(e.kind for e in elements))
    positions = [float(item["x_mm"]) for item in data]
    for element, name, x, path in zip(elements, names, positions, paths):
        for label, xb in bearings_mm:
            if element.kind != "coupling" and abs(x - xb) <= POSITION_TOL_MM:
                raise InputError(f"{name} ('{path}.x_mm'), {label} yatağıyla aynı konumda (x = {x:g} mm). "
                                 "Dişli ya da kasnak bir yatağın üzerine yerleştirilemez.")
    if abs(positions[0] - positions[1]) <= POSITION_TOL_MM:
        raise InputError(f"{names[0]} ve {names[1].lower()} aynı konumda olamaz ('elements[1].x_mm' ve "
                         f"'elements[2].x_mm': {positions[0]:g} mm).")
    return elements


def _parse_extra_loads(data: Any) -> tuple[ExtraLoadInput, ...]:
    if data is None:
        return ()
    if not isinstance(data, list):
        raise InputError("'extra_loads' bir liste olmalı.")
    loads = []
    for i, item in enumerate(data, start=1):
        path = f"extra_loads[{i}]"
        _check_item(item, {"x_mm"}, {"name", "fy_n", "fz_n", "fa_n"}, path)
        fy, fz, fa = (_as_number(item.get(k, 0), f"{path}.{k}") for k in ("fy_n", "fz_n", "fa_n"))
        if fy == fz == fa == 0:
            raise InputError(f"Ek kuvvetin ('{path}') üç bileşeni de 0. 'fy_n', 'fz_n' ya da 'fa_n' değerlerinden "
                             "en az birini girin.")
        name = str(item.get("name") or "").strip() or f"Ek kuvvet {i}"
        loads.append(ExtraLoadInput(name, _as_number(item["x_mm"], f"{path}.x_mm") * 1e-3, fy, fz, fa))
    return tuple(loads)


# Başka programların dosyaları: üst düzeydeki alan → (tasarımın adı, programı)
DESIGN_KINDS = {"gear_pair": ("dişli", "gear_sizing"), "belt_drive": ("kayış-kasnak", "belt_sizing"),
                "bearings": ("mil", "shaft_sizing"), "elements": ("mil", "shaft_sizing")}


def refuse_other_design(data: Any, *fields: str) -> None:
    """Dosyada başka bir programın alanlarından (fields) biri varsa doğru programı yazan hata."""
    for field in fields:
        if isinstance(data, dict) and field in data:
            name, program = DESIGN_KINDS[field]
            raise InputError(f"Bu bir {name} tasarımı; python -m {program} ile açın.")


def parse_input(data: Any, base_dir: str | Path | None = None) -> ShaftInput:
    """YAML'dan okunmuş sözlüğü doğrular ve SI birimli ShaftInput döndürür.

    Elemanlar 'elements' listesiyle ya da eski biçimde 'gear' ve 'coupling' ile verilir; ikisi de aynı
    modele çevrilir. base_dir: göreli katalog yolları bu klasöre göre çözülür (varsayılan: çalışma klasörü).
    """
    refuse_other_design(data, "gear_pair", "belt_drive")
    listed = isinstance(data, dict) and "elements" in data
    if listed and (old := [k for k in ("gear", "coupling") if k in data]):
        raise InputError(f"'elements' ile {' ve '.join(repr(k) for k in old)} birlikte kullanılamaz. "
                         "Elemanları tek biçimde verin.")
    _check_keys(data, ELEMENTS_SCHEMA if listed else SCHEMA, optional=OPTIONAL_TOP_LEVEL,
                nested_optional={"bearings": {"locating"}})

    power_kw = _positive(data, "power_kw", "Güç")
    speed_rpm = _positive(data, "speed_rpm", "Devir")
    xa = _number(data, "bearings.a_mm")
    xb = _number(data, "bearings.b_mm")
    if not listed:
        xg = _number(data, "gear.x_mm")
        d_mm = _positive(data, "gear.pitch_diameter_mm", "Taksimat çapı")
        alpha_deg = _number(data, "gear.pressure_angle_deg")
        xc = _number(data, "coupling.x_mm")
    re_mpa = _positive(data, "material.yield_strength_mpa", "Akma dayanımı")
    s = _positive(data, "safety_factor", "Emniyet katsayısı")
    rotation = ROTATIONS[_choice(data.get("rotation", "cw"), "rotation", "Dönüş yönü", tuple(ROTATIONS))]
    power_input = _choice(data.get("power_input", 2), "power_input", "Gücü mile veren eleman", (1, 2))
    locating = _choice(data["bearings"].get("locating", "A"), "bearings.locating", "Sabit yatak", BEARING_NAMES)

    if not listed and not 0 < alpha_deg < 45:
        raise InputError(
            f"Kavrama açısı 0° ile 45° arasında olmalı (girilen: {alpha_deg:g}°). "
            "Standart değer genellikle 20°'dir."
        )
    if abs(xa - xb) <= POSITION_TOL_MM:
        raise InputError(f"İki yatak aynı konumda olamaz (ikisi de x = {xa:g} mm).")
    mm = 1e-3
    if listed:
        elements = _parse_elements(data["elements"], (("A", xa), ("B", xb)))
    else:
        for name, xbearing in (("A", xa), ("B", xb)):
            if abs(xg - xbearing) <= POSITION_TOL_MM:
                raise InputError(
                    f"Dişli, {name} yatağıyla aynı konumda (x = {xg:g} mm). "
                    "Dişli bir yatağın üzerine yerleştirilemez."
                )
        if abs(xg - xc) <= POSITION_TOL_MM:
            raise InputError(f"Dişli ve kaplin aynı konumda olamaz (x = {xg:g} mm).")
        elements = (GearInput(x=xg * mm, pitch_diameter=d_mm * mm, pressure_angle=math.radians(alpha_deg)),
                    CouplingInput(x=xc * mm))
    extra_loads = _parse_extra_loads(data.get("extra_loads"))
    if all(e.kind == "coupling" for e in elements) and not extra_loads:
        raise InputError("Mile hiç kuvvet etkimiyor: iki eleman da kaplin ('elements') ve ek kuvvet ('extra_loads') "
                         "yok. Bir dişli, kasnak ya da ek kuvvet girin.")
    if s < 1:
        raise InputError(f"Emniyet katsayısı en az 1 olmalı (girilen: {s:g}).")

    swapped = xa > xb
    if swapped:
        xa, xb = xb, xa  # A her zaman soldaki yatak; sabit yatak seçimi konumuyla taşınır
        locating = "B" if locating == "A" else "A"

    fatigue = None
    if data.get("fatigue") is not None:
        xs = [float(item["x_mm"]) for item in data["elements"]] if listed else [xg, xc]
        names = names_for_kinds(tuple(e.kind for e in elements))
        fatigue = _parse_fatigue(data["fatigue"], re_mpa, [
            ("A yatağı", xa), ("B yatağı", xb), *zip(names, xs),
            *((f"Ek kuvvet '{e.name}' ('extra_loads[{i}].x_mm')", float(data["extra_loads"][i - 1]["x_mm"]))
              for i, e in enumerate(extra_loads, start=1))])

    bearing_design = None
    keys: tuple[KeyInput, ...] = ()
    wants_stage3 = data.get("bearings_design") is not None or data.get("keys") is not None
    if wants_stage3 and fatigue is None:
        raise InputError("Rulman/feder seçimi ('bearings_design' veya 'keys') için 'fatigue.steps' "
                         "(kademeler) gerekli. 'fatigue' bloğunu ekleyin.")
    if data.get("bearings_design") is not None:
        bearing_design = _parse_bearing_design(data["bearings_design"], base_dir)
    if data.get("keys") is not None:
        keys = _parse_keys(data["keys"], listed)
    press_fits: tuple[PressFitInput, ...] = ()
    if data.get("press_fits") is not None:
        if fatigue is None:
            raise InputError("Sıkı geçme ('press_fits') için 'fatigue.steps' (kademeler) gerekli. "
                             "'fatigue' bloğunu ekleyin.")
        press_fits = _parse_press_fits(data["press_fits"], listed, elements, keys)
    splines: tuple[SplineInput, ...] = ()
    if data.get("splines") is not None:
        if fatigue is None:
            raise InputError("Kamalı mil ('splines') için 'fatigue.steps' (kademeler) gerekli. "
                             "'fatigue' bloğunu ekleyin.")
        splines = _parse_splines(data["splines"], listed, elements, keys, press_fits)
    if fatigue is not None:
        _check_spline_sections(fatigue, tuple(elements[s.element_index].x for s in splines))
    cad = _parse_cad(data["cad"], fatigue) if data.get("cad") is not None else None
    if fatigue is not None:
        fatigue = _with_fillet_radii(fatigue, cad)
    stiffness = None
    if data.get("stiffness") is not None:
        if fatigue is None:
            raise InputError("Rijitlik hesabı ('stiffness') için 'fatigue.steps' (kademeler) gerekli. "
                             "'fatigue' bloğunu ekleyin.")
        cad_density = cad.density if cad is not None and data["cad"].get("density_kg_m3") is not None else None
        stiffness = _parse_stiffness(data["stiffness"], cad_density, listed)
        if cad is not None and cad_density is None:         # yoğunluk yalnız 'stiffness'ta yazılıysa mil kütlesi de onunla
            cad = replace(cad, density=stiffness.density)

    return ShaftInput(
        power=power_kw * 1e3,
        omega=angular_velocity(speed_rpm),
        bearing_a_x=xa * mm,
        bearing_b_x=xb * mm,
        elements=elements,
        yield_strength=re_mpa * 1e6,
        safety_factor=s,
        fatigue=fatigue,
        bearing_design=bearing_design,
        keys=keys,
        press_fits=press_fits,
        splines=splines,
        cad=cad,
        stiffness=stiffness,
        bearings_swapped=swapped,
        rotation=rotation,
        power_input=power_input,
        locating=locating,
        extra_loads=extra_loads,
    )


# alan → (StiffnessInput alanı, SI çarpanı, mesajdaki ad)
STIFFNESS_FIELDS: dict[str, tuple[str, float, str]] = {
    "e_gpa": ("e_modulus", 1e9, "Elastisite modülü E"),
    "g_gpa": ("g_modulus", 1e9, "Kayma modülü G"),
    "density_kg_m3": ("density", 1.0, "Yoğunluk"),
}
STIFFNESS_LIMITS: dict[str, tuple[str, str]] = {
    "deflection_ratio": ("deflection_ratio", "Sehim sınırı oranı"),
    "slope_rad": ("slope_limit", "Eğim sınırı"),
    "twist_rad_per_m": ("twist_limit", "Burulma sınırı"),
    "critical_low": ("critical_low", "Kritik bölgenin alt sınırı"),
    "critical_high": ("critical_high", "Kritik bölgenin üst sınırı"),
}
MASS_FIELDS = {"gear_mass_kg": "Dişli kütlesi", "coupling_mass_kg": "Kaplin kütlesi"}     # eski biçim
MASS_LIST = "masses_kg"                                                                    # yeni biçim


def _wrong_format(data: Any, fields: tuple[str, ...], path: str, expected: str) -> None:
    """Öbür biçimin alan adı kullanılmışsa nedenini söyleyerek hata verir."""
    found = [f for f in fields if isinstance(data, dict) and f in data]
    if found:
        raise InputError(f"'{path}.{found[0]}' bu biçimde kullanılamaz: {expected}")


def _parse_stiffness(data: Any, cad_density: float | None, listed: bool) -> StiffnessInput:
    if listed:
        _wrong_format(data, tuple(MASS_FIELDS), "stiffness",
                      f"elemanlar 'elements' ile verildiyse kütleler '{MASS_LIST}: [1. eleman, 2. eleman]' yazılır.")
    else:
        _wrong_format(data, (MASS_LIST,), "stiffness", "elemanlar 'gear' ve 'coupling' ile verildiyse kütleler "
                      "'gear_mass_kg' ve 'coupling_mass_kg' yazılır.")
    _check_item(data, {MASS_LIST} if listed else set(MASS_FIELDS),
                set(STIFFNESS_FIELDS) | {"limits", "shear_deformation"}, "stiffness")
    values: dict[str, Any] = {}

    def read(value: Any, path: str, label: str, zero_ok: bool = False) -> float:
        number = _as_number(value, path)
        if number < 0 or (number == 0 and not zero_ok):
            rule = "negatif olamaz" if zero_ok else "sıfırdan büyük olmalı"
            raise InputError(f"{label} ('{path}') {rule} (girilen: {number:g}).")
        return number

    if listed:
        masses = data[MASS_LIST]
        if not isinstance(masses, list) or len(masses) != 2:
            raise InputError(f"'stiffness.{MASS_LIST}' iki sayıdan oluşan bir liste olmalı: [1. eleman, 2. eleman].")
        values["masses"] = tuple(read(m, f"stiffness.{MASS_LIST}[{i}]", f"{i}. elemanın kütlesi", zero_ok=True)
                                 for i, m in enumerate(masses, start=1))
    else:
        values["masses"] = tuple(read(data[key], f"stiffness.{key}", label, zero_ok=True)
                                 for key, label in MASS_FIELDS.items())
    for key, (field, factor, label) in STIFFNESS_FIELDS.items():
        if key in data:
            values[field] = read(data[key], f"stiffness.{key}", label) * factor
    if "density" in values:
        values["density_source"] = "stiffness bloğundan"
    if cad_density is not None:
        values["density"], values["density_source"] = cad_density, "cad bloğundan"
    values["shear_deformation"] = data.get("shear_deformation", True)
    if not isinstance(values["shear_deformation"], bool):
        raise InputError("Kayma etkisi ('stiffness.shear_deformation') true ya da false olmalı "
                         f"(girilen: {values['shear_deformation']!r}).")

    limits = data.get("limits") or {}
    _check_item(limits, set(), set(STIFFNESS_LIMITS), "stiffness.limits")
    for key, (field, label) in STIFFNESS_LIMITS.items():
        if key in limits:
            values[field] = read(limits[key], f"stiffness.limits.{key}", label)
    result = StiffnessInput(**values)
    if not result.critical_low < 1 < result.critical_high:
        raise InputError("Kritik bölge 1'i içermeli: 'stiffness.limits.critical_low' < 1 < 'critical_high' "
                         f"(girilen: {result.critical_low:g}–{result.critical_high:g}).")
    if result.shear_deformation:
        nu, (low, high) = poisson_ratio(result.e_modulus, result.g_modulus), POISSON_RANGE
        if not low - 1e-9 <= nu <= high + 1e-9:
            raise InputError(f"E ({tr_g(result.e_modulus / 1e9)} GPa) ve G ({tr_g(result.g_modulus / 1e9)} GPa) birbiriyle "
                             f"uyumsuz: ν = E/(2G) − 1 = {tr_g(nu)}, {tr_g(low)} ile {tr_g(high)} arasında olmalı. "
                             "Değerleri düzeltin ya da kayma etkisini kapatın.")
    return result


def _text_list(value: Any, path: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise InputError(f"'{path}' metinlerden oluşan bir liste olmalı.")
    return tuple(v.strip() for v in value)


def _parse_cad(data: Any, fatigue: FatigueInput | None) -> CadInput:
    _check_item(data, set(), {"fillets", "chamfer_mm", "density_kg_m3", "report"}, "cad")

    fillets_raw = data.get("fillets") or []
    if not isinstance(fillets_raw, list):
        raise InputError("'cad.fillets' bir liste olmalı.")
    fillets = []
    for i, item in enumerate(fillets_raw, start=1):
        path = f"cad.fillets[{i}]"
        _check_item(item, {"x_mm", "r_mm"}, set(), path)
        r = _as_number(item["r_mm"], f"{path}.r_mm")
        if r <= 0:
            raise InputError(f"Yuvarlatma yarıçapı ('{path}.r_mm') sıfırdan büyük olmalı (girilen: {r:g}).")
        fillets.append(FilletInput(x=_as_number(item["x_mm"], f"{path}.x_mm") * 1e-3, radius=r * 1e-3))

    chamfer = _as_number(data.get("chamfer_mm", 0), "cad.chamfer_mm")
    if chamfer < 0:
        raise InputError(f"Pah ('cad.chamfer_mm') negatif olamaz (girilen: {chamfer:g}).")
    density = _as_number(data.get("density_kg_m3", 7850), "cad.density_kg_m3")
    if density <= 0:
        raise InputError(f"Yoğunluk ('cad.density_kg_m3') sıfırdan büyük olmalı (girilen: {density:g}).")

    if fillets or chamfer:
        if fatigue is None:
            raise InputError("Yuvarlatma ve pah için 'fatigue.steps' (kademeler) gerekli. 'fatigue' bloğunu ekleyin.")
        try:
            validate_cad_geometry(fatigue.steps, tuple(fillets), chamfer * 1e-3)
        except DesignError as exc:
            raise InputError(str(exc)) from exc

    report = data.get("report") or {}
    _check_item(report, set(), {"project", "author", "sources", "assumptions"}, "cad.report")
    return CadInput(
        fillets=tuple(fillets),
        chamfer=chamfer * 1e-3,
        density=density,
        project=str(report.get("project") or ""),
        author=str(report.get("author") or ""),
        sources=_text_list(report.get("sources"), "cad.report.sources"),
        assumptions=_text_list(report.get("assumptions"), "cad.report.assumptions"),
    )


def _parse_bearing_design(data: Any, base_dir: str | Path | None) -> BearingDesignInput:
    _check_item(data, {"life_hours"}, {"catalog", "free_bearing"}, "bearings_design")
    life = _as_number(data["life_hours"], "bearings_design.life_hours")
    if life <= 0:
        raise InputError(f"Hedef ömür ('bearings_design.life_hours') sıfırdan büyük olmalı (girilen: {life:g}).")
    free = _choice(data.get("free_bearing", "ball"), "bearings_design.free_bearing", "Serbest yatağın rulmanı",
                   BEARING_KINDS)
    if data.get("catalog") is None:
        path = DEFAULT_CATALOG
    else:
        if not isinstance(data["catalog"], str):
            raise InputError("'bearings_design.catalog' bir dosya yolu olmalı.")
        path = Path(data["catalog"])
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
    balls, rollers = load_catalog(path)
    if free == "roller" and not rollers:
        raise InputError("Serbest yatak için silindirik makaralı rulman seçildi ('bearings_design.free_bearing') ama "
                         f"katalogda 'roller_bearings' listesi yok: {path}")
    return BearingDesignInput(life_hours=life, catalog=balls, catalog_path=str(path), free_bearing=free,
                              roller_catalog=rollers)


def load_bearing_catalog(path: str | Path) -> tuple[BearingSpec, ...]:
    """Katalogdaki bilyalı rulmanlar."""
    return load_catalog(path)[0]


def load_catalog(path: str | Path) -> tuple[tuple[BearingSpec, ...], tuple[BearingSpec, ...]]:
    """Rulman kataloğunu okur ve doğrular (mm, kN → m, N): (bilyalılar, silindirik makaralılar).

    Makaralı liste isteğe bağlıdır. Bir ad iki listede birden bulunamaz.
    """
    p = Path(path)
    if not p.is_file():
        raise InputError(f"Rulman kataloğu bulunamadı: {p}")
    try:
        with p.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise InputError(f"Rulman kataloğu okunamadı, biçim hatası var: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("bearings"), list) or not data["bearings"]:
        raise InputError(f"Rulman kataloğunda 'bearings' listesi bulunamadı: {p}")
    names: set[str] = set()
    balls = _catalog_list(data["bearings"], "bearings", "ball", names)
    rollers = data.get("roller_bearings")
    if rollers is None:
        return balls, ()
    if not isinstance(rollers, list):
        raise InputError(f"Rulman kataloğundaki 'roller_bearings' bir liste olmalı: {p}")
    return balls, _catalog_list(rollers, "roller_bearings", "roller", names)


def _catalog_list(items: list[Any], block: str, kind: str, names: set[str]) -> tuple[BearingSpec, ...]:
    """Katalogdaki bir liste. names: o ana kadar okunan adlar; yenileri eklenir."""
    specs = []
    for i, item in enumerate(items, start=1):
        path_label = f"katalog {block}[{i}]"
        _check_item(item, {"name", "d_mm", "D_mm", "B_mm", "C_kn", "C0_kn"}, {"f0"} if kind == "ball" else set(),
                    path_label)
        name = str(item["name"])
        vals = {k: _as_number(item[k], f"{path_label}.{k}")
                for k in ("d_mm", "D_mm", "B_mm", "C_kn", "C0_kn", "f0") if k in item}
        if any(v <= 0 for v in vals.values()):
            raise InputError(f"Katalogdaki {name} rulmanının tüm değerleri sıfırdan büyük olmalı.")
        if vals["D_mm"] <= vals["d_mm"]:
            raise InputError(f"Katalogdaki {name} rulmanında dış çap iç çaptan büyük olmalı.")
        if name in names:
            raise InputError(f"Katalogda {name} rulmanı birden fazla kez var.")
        names.add(name)
        specs.append(BearingSpec(name=name, bore=vals["d_mm"] * 1e-3, outer=vals["D_mm"] * 1e-3,
                                 width=vals["B_mm"] * 1e-3, dynamic_load=vals["C_kn"] * 1e3,
                                 static_load=vals["C0_kn"] * 1e3, f0=vals.get("f0"), kind=kind))
    return tuple(specs)


def _location(item: dict[str, Any], path: str, owner: str, listed: bool) -> str | int:
    """Bağlantının oturduğu eleman. owner: mesajdaki ad, "'Dişli federi' federinin" gibi."""
    loc = item["location"]
    if listed and (isinstance(loc, bool) or loc not in (1, 2)):
        raise InputError(f"{owner} yeri ('{path}.location') elemanın sırası, 1 ya da 2 olmalı "
                         f"(girilen: {loc!r}). 'gear' ve 'coupling' yalnız eski biçimde kullanılır.")
    if not listed and loc not in ("gear", "coupling"):
        raise InputError(f"{owner} yeri 'gear' (dişli) ya da 'coupling' (kaplin) olmalı "
                         f"('{path}.location', girilen: {loc!r}).")
    return loc


def _parse_keys(data: Any, listed: bool) -> tuple[KeyInput, ...]:
    if not isinstance(data, list) or not data:
        raise InputError("'keys' en az bir feder içeren bir liste olmalı.")
    keys = []
    seen = set()
    required = {"name", "location", "hub_width_mm", "form", "p_shaft_allow_mpa", "p_hub_allow_mpa",
                "tau_allow_mpa"}
    for i, item in enumerate(data, start=1):
        path = f"keys[{i}]"
        _check_item(item, required, set(), path)
        name = str(item["name"])
        loc = _location(item, path, f"'{name}' federinin", listed)
        if loc in seen:
            raise InputError(f"Aynı yere ({loc}) birden fazla feder tanımlanmış.")
        seen.add(loc)
        form = str(item["form"]).strip().upper()
        if form not in ("A", "B"):
            raise InputError(f"'{name}' federinin formu A ya da B olmalı (girilen: {item['form']!r}).")
        root = {"keys": {str(i): item}}
        hub = _positive(root, f"keys.{i}.hub_width_mm", "Göbek genişliği")
        p_shaft = _positive(root, f"keys.{i}.p_shaft_allow_mpa", "Milde emniyetli yüzey basıncı")
        p_hub = _positive(root, f"keys.{i}.p_hub_allow_mpa", "Göbekte emniyetli yüzey basıncı")
        tau = _positive(root, f"keys.{i}.tau_allow_mpa", "Federde emniyetli kayma gerilmesi")
        keys.append(KeyInput(name=name, location=loc, hub_width=hub * 1e-3, form=form,
                             p_shaft_allow=p_shaft * 1e6, p_hub_allow=p_hub * 1e6, tau_allow=tau * 1e6))
    return tuple(keys)


# alan → (PressFitInput alanı, SI çarpanı, mesajdaki ad); hepsi sıfırdan büyük olmalı
PRESS_REQUIRED: dict[str, tuple[str, float, str]] = {
    "hub_width_mm": ("hub_width", 1e-3, "Göbek genişliği"),
    "hub_outer_mm": ("hub_outer", 1e-3, "Göbek dış çapı"),
    "friction": ("friction", 1.0, "Sürtünme katsayısı μ"),
    "slip_safety": ("slip_safety", 1.0, "Kaymaya karşı emniyet k"),
    "hub_yield_mpa": ("hub_yield", 1e6, "Göbek akma sınırı"),
}
PRESS_OPTIONAL: dict[str, tuple[str, float, str]] = {
    "yield_safety": ("yield_safety", 1.0, "Akma emniyeti"),
    "rz_shaft_um": ("rz_shaft", 1e-6, "Milin pürüzlülüğü Rz"),
    "rz_hub_um": ("rz_hub", 1e-6, "Göbeğin pürüzlülüğü Rz"),
    "hub_e_gpa": ("hub_e", 1e9, "Göbeğin elastisite modülü"),
    "hub_poisson": ("hub_poisson", 1.0, "Göbeğin Poisson oranı ν"),
    "hub_density_kg_m3": ("hub_density", 1.0, "Göbeğin yoğunluğu"),
    "hub_expansion_um_m_k": ("hub_expansion", 1e-6, "Göbeğin ısıl genleşme katsayısı"),
}
PRESS_ZERO_OK = ("rz_shaft_um", "rz_hub_um", "hub_poisson")


def _parse_press_fits(data: Any, listed: bool, elements: tuple[ElementInput, ElementInput],
                      keys: tuple[KeyInput, ...]) -> tuple[PressFitInput, ...]:
    if not isinstance(data, list) or not data:
        raise InputError("'press_fits' en az bir sıkı geçme içeren bir liste olmalı.")
    names = names_for_kinds(tuple(e.kind for e in elements))
    result: list[PressFitInput] = []
    for i, item in enumerate(data, start=1):
        path = f"press_fits[{i}]"
        _check_item(item, {"name", "location", *PRESS_REQUIRED}, {"fit", *PRESS_OPTIONAL}, path)
        name = str(item["name"])
        loc = _location(item, path, f"'{name}' sıkı geçmesinin", listed)
        values: dict[str, float] = {}
        for key, (field, factor, label) in (PRESS_REQUIRED | PRESS_OPTIONAL).items():
            if key not in item:
                continue
            value = _as_number(item[key], f"{path}.{key}")
            if key == "friction" and not 0 < value < 1:
                raise InputError(f"{label} ('{path}.{key}') 0 ile 1 arasında olmalı (girilen: {value:g}).")
            if key == "hub_poisson" and not POISSON_RANGE[0] <= value <= POISSON_RANGE[1]:
                raise InputError(f"{label} ('{path}.{key}') {tr_g(POISSON_RANGE[0])} ile {tr_g(POISSON_RANGE[1])} "
                                 f"arasında olmalı (girilen: {value:g}).")
            if value < 0 or (value == 0 and key not in PRESS_ZERO_OK):
                rule = "negatif olamaz" if key in PRESS_ZERO_OK else "sıfırdan büyük olmalı"
                raise InputError(f"{label} ('{path}.{key}') {rule} (girilen: {value:g}).")
            if key in ("slip_safety", "yield_safety") and value < 1:
                raise InputError(f"{label} ('{path}.{key}') en az 1 olmalı (girilen: {value:g}).")
            values[field] = value * factor
        fit = item.get("fit", AUTO)
        if not is_auto(fit) and fit not in FITS:
            raise InputError(f"Bilinmeyen geçme ('{path}.fit'): {fit!r}. Geçerli adlar: {AUTO}, {', '.join(FITS)}.")
        spec = PressFitInput(name=name, location=loc, fit=None if is_auto(fit) else fit, **values)

        element, owner = elements[spec.element_index], names[spec.element_index]
        if any(p.element_index == spec.element_index for p in result):
            raise InputError(f"Aynı yere ({loc}) birden fazla sıkı geçme tanımlanmış.")
        if any(k.element_index == spec.element_index for k in keys):
            raise InputError(f"{owner} için hem feder ('keys') hem sıkı geçme ('press_fits') tanımlanmış; "
                             "bir elemanda yalnız biri olabilir.")
        limit = {"gear": lambda e: e.pitch_diameter, "pulley": lambda e: e.diameter}.get(element.kind)
        if limit is not None and spec.hub_outer >= limit(element) - 1e-9:
            what = "taksimat çapından" if element.kind == "gear" else "çapından"
            raise InputError(f"Göbek dış çapı ('{path}.hub_outer_mm', {num_mm(spec.hub_outer)} mm) {genitive(owner)} "
                             f"{what} ({num_mm(limit(element))} mm) küçük olmalı.")
        result.append(spec)
    return tuple(result)


def _parse_splines(data: Any, listed: bool, elements: tuple[ElementInput, ElementInput], keys: tuple[KeyInput, ...],
                   press_fits: tuple[PressFitInput, ...]) -> tuple[SplineInput, ...]:
    if not isinstance(data, list) or not data:
        raise InputError("'splines' en az bir kamalı mil içeren bir liste olmalı.")
    names = names_for_kinds(tuple(e.kind for e in elements))
    result: list[SplineInput] = []
    for i, item in enumerate(data, start=1):
        path = f"splines[{i}]"
        _check_item(item, {"name", "location", "hub_width_mm", "p_allow_mpa"}, {"centering"}, path)
        name = str(item["name"])
        loc = _location(item, path, f"'{name}' kamalı milinin", listed)
        root = {"splines": {str(i): item}}
        hub = _positive(root, f"splines.{i}.hub_width_mm", "Göbek genişliği")
        p_allow = _positive(root, f"splines.{i}.p_allow_mpa", "İzin verilen yan yüzey basıncı p_em")
        centering = _choice(item.get("centering", "inner"), f"{path}.centering", "Merkezleme", tuple(LOAD_SHARES))
        spec = SplineInput(name=name, location=loc, hub_width=hub * 1e-3, p_allow=p_allow * 1e6, centering=centering)
        if any(s.element_index == spec.element_index for s in result):
            raise InputError(f"Aynı yere ({loc}) birden fazla kamalı mil tanımlanmış.")
        for others, what in ((keys, "feder ('keys')"), (press_fits, "sıkı geçme ('press_fits')")):
            if any(o.element_index == spec.element_index for o in others):
                raise InputError(f"{names[spec.element_index]} için hem {what} hem kamalı mil ('splines') tanımlanmış; "
                                 "bir elemanda yalnız biri olabilir.")
        result.append(spec)
    return tuple(result)


def _check_spline_sections(fatigue: FatigueInput, places: tuple[float, ...]) -> None:
    """βk'si otomatik 'kamalı mil' kesitleri kamalı bir kademede olmalı. places: kamalı elemanların konumları."""
    splined = [s for s in fatigue.steps if any(s.start - POSITION_TOL <= x <= s.end + POSITION_TOL for x in places)]
    for s in fatigue.sections:
        if s.auto and s.notch == KIND_SPLINE and \
                not any(step.start - POSITION_TOL <= s.x <= step.end + POSITION_TOL for step in splined):
            listed = ", ".join(f"{num_mm(step.start)}–{num_mm(step.end)} mm" for step in splined) or "yok"
            raise InputError(f"'{s.name}' kesitinin çentiği kamalı mil ama x = {num_mm(s.x)} mm kamalı bir kademede değil. "
                             f"Kamalı kademeler: {listed}.")


def _check_item(item: Any, required: set[str], optional: set[str], path: str) -> None:
    if not isinstance(item, dict):
        raise InputError(f"'{path}' bir anahtar-değer listesi olmalı.")
    for key in sorted(required):
        if key not in item:
            raise InputError(f"Zorunlu alan eksik: '{path}.{key}'.")
    unknown = sorted(set(item) - required - optional)
    if unknown:
        names = ", ".join(f"'{path}.{k}'" for k in unknown)
        raise InputError(f"Bilinmeyen alan(lar): {names}. Yazım hatası olabilir.")


def is_auto(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() == AUTO


def _auto_notch(notch: Any, name: str, x: float, path: str, steps: tuple[ShaftStep, ...]) -> str:
    """βk'si otomatik olan kesitin çentik türü (NOTCH_KINDS'teki yazılışıyla)."""
    kind = normalize_notch(notch) if isinstance(notch, str) else None
    if kind is None:
        raise InputError(f"'{name}' kesitinde βk otomatik; çentik türü ('{path}.notch') {', '.join(NOTCH_KINDS[:-1])} "
                         f"ya da {NOTCH_KINDS[-1]} olmalı (girilen: {notch!r}).")
    places = [xt for xt, _, _ in step_transitions(steps)]
    if kind == KIND_STEP and not any(abs(xt - x * 1e-3) <= POSITION_TOL for xt in places):
        raise InputError(f"'{name}' kesitinin çentiği kademe ama x = {num_mm(x * 1e-3)} mm'de kademe geçişi yok. "
                         f"Kademe geçişleri: {', '.join(map(num_mm, places)) or 'yok'}.")
    return kind


def _with_fillet_radii(fatigue: FatigueInput, cad: CadInput | None) -> FatigueInput:
    """βk'si otomatik olan kademelere, aynı geçişe 'cad.fillets' ile verilen yarıçapı yazar."""
    sections = []
    for s in fatigue.sections:
        if s.auto and s.notch == KIND_STEP:
            radius = next((f.radius for f in (cad.fillets if cad is not None else ())
                           if abs(f.x - s.x) <= POSITION_TOL), None)
            if radius is None:
                raise InputError(f"'{s.name}' kesitinde βk otomatik ama x = {num_mm(s.x)} mm'deki kademe geçişinin "
                                 "yuvarlatma yarıçapı yok. Yarıçapı 'cad.fillets' listesine (arayüzde “Yuvarlatma ve "
                                 "rapor” sekmesine) ekleyin.")
            s = replace(s, radius=radius)
        sections.append(s)
    return replace(fatigue, sections=tuple(sections))


def _parse_fatigue(data: Any, re_mpa: float, positions_mm: list[tuple[str, float]]) -> FatigueInput:
    """positions_mm: kademelerin kapsaması gereken (ad, konum) çiftleri."""
    _check_keys(data, FATIGUE_SCHEMA, "fatigue", optional={"torque_ratio"})

    root = {"fatigue": data}  # hata mesajlarında tam alan yolu görünsün
    sigma_ed = _positive(root, "fatigue.material.fatigue_strength_mpa", "Sürekli mukavemet σ_eD")
    sigma_eak = _positive(root, "fatigue.material.bending_yield_mpa", "Eğilme akma sınırı σ_eAk")
    rm = _positive(root, "fatigue.material.tensile_strength_mpa", "Çekme dayanımı Rm")
    tau_em = _positive(root, "fatigue.material.shear_allowable_mpa", "Emniyetli kayma gerilmesi τ_em")
    if not sigma_ed < sigma_eak:
        raise InputError(f"σ_eD ({sigma_ed:g} MPa), σ_eAk'den ({sigma_eak:g} MPa) küçük olmalı.")
    if not re_mpa <= rm:
        raise InputError(f"Re ({re_mpa:g} MPa), Rm'den ({rm:g} MPa) büyük olamaz.")

    surface_raw = data["surface"]
    surface = normalize_surface(surface_raw) if isinstance(surface_raw, str) else None
    if surface is None:
        valid = ", ".join(f"'{n}'" for n in SURFACE_NAMES.values())
        raise InputError(f"Bilinmeyen yüzey kalitesi: {surface_raw!r}. Geçerli adlar: {valid}.")

    torque_ratio = _as_number(data.get("torque_ratio", 1), "fatigue.torque_ratio")
    if not -1 <= torque_ratio <= 1:
        raise InputError("Burulma oranı Tmin/Tmax ('fatigue.torque_ratio') −1 ile 1 arasında olmalı "
                         f"(girilen: {torque_ratio:g}).")

    # Kademeler
    steps_raw = data["steps"]
    if not isinstance(steps_raw, list) or not steps_raw:
        raise InputError("'fatigue.steps' en az bir kademe içeren bir liste olmalı.")
    steps_mm = []
    for i, item in enumerate(steps_raw, start=1):
        path = f"fatigue.steps[{i}]"
        _check_item(item, {"start_mm", "end_mm", "diameter_mm"}, set(), path)
        start = _as_number(item["start_mm"], f"{path}.start_mm")
        end = _as_number(item["end_mm"], f"{path}.end_mm")
        dia = _as_number(item["diameter_mm"], f"{path}.diameter_mm")
        if dia <= 0:
            raise InputError(f"Kademe çapı ('{path}.diameter_mm') sıfırdan büyük olmalı (girilen: {dia:g}).")
        if end <= start:
            raise InputError(f"{i}. kademede bitiş ({end:g} mm) başlangıçtan ({start:g} mm) büyük olmalı.")
        steps_mm.append((start, end, dia))
    steps_mm.sort()
    for (s1, e1, _), (s2, e2, _) in zip(steps_mm, steps_mm[1:]):
        if s2 > e1 + POSITION_TOL_MM:
            raise InputError(f"Kademeler arasında boşluk var: {e1:g} mm ile {s2:g} mm arası tanımsız.")
        if s2 < e1 - POSITION_TOL_MM:
            raise InputError(f"Kademeler çakışıyor: [{s1:g}, {e1:g}] ve [{s2:g}, {e2:g}] mm.")
    shaft_start, shaft_end = steps_mm[0][0], steps_mm[-1][1]
    mm = 1e-3
    steps = tuple(ShaftStep(s * mm, e * mm, d * mm) for s, e, d in steps_mm)

    # Kritik kesitler
    sections_raw = data["sections"]
    if not isinstance(sections_raw, list) or not sections_raw:
        raise InputError("'fatigue.sections' en az bir kesit içeren bir liste olmalı.")
    sections = []
    for i, item in enumerate(sections_raw, start=1):
        path = f"fatigue.sections[{i}]"
        _check_item(item, {"name", "x_mm", "notch"}, {"beta_k", "alpha_k", "eta_k"}, path)
        name = str(item["name"])
        x = _as_number(item["x_mm"], f"{path}.x_mm")
        has_beta = "beta_k" in item
        has_alpha_eta = "alpha_k" in item or "eta_k" in item
        if has_beta and has_alpha_eta:
            raise InputError(f"'{name}' kesitinde ya beta_k ya da alpha_k ile eta_k verilmeli, ikisi birden değil.")
        alpha = eta = None
        beta: float | None
        if has_beta and is_auto(item["beta_k"]):
            beta = None
        elif isinstance(item.get("beta_k"), str):
            raise InputError(f"'{path}.beta_k' bir sayı ya da {AUTO} olmalı (girilen: {item['beta_k']!r}).")
        elif has_beta:
            beta = _as_number(item["beta_k"], f"{path}.beta_k")
        elif "alpha_k" in item and "eta_k" in item:
            alpha = _as_number(item["alpha_k"], f"{path}.alpha_k")
            eta = _as_number(item["eta_k"], f"{path}.eta_k")
            if alpha < 1:
                raise InputError(f"'{name}' kesitinde αk en az 1 olmalı (girilen: {alpha:g}).")
            if not 0 <= eta <= 1:
                raise InputError(f"'{name}' kesitinde ηk 0 ile 1 arasında olmalı (girilen: {eta:g}).")
            beta = beta_from_alpha_eta(alpha, eta)
        else:
            raise InputError(f"'{name}' kesitinde beta_k veya alpha_k ile eta_k birlikte verilmeli.")
        if beta is not None and beta < 1:
            raise InputError(f"'{name}' kesitinde βk en az 1 olmalı (girilen: {beta:g}).")
        if not shaft_start - POSITION_TOL_MM <= x <= shaft_end + POSITION_TOL_MM:
            raise InputError(f"'{name}' kesiti (x = {x:g} mm) mil kademelerinin dışında "
                             f"({shaft_start:g}–{shaft_end:g} mm).")
        notch = str(item["notch"]) if beta is not None else _auto_notch(item["notch"], name, x, path, steps)
        sections.append(NotchSection(name=name, x=x * 1e-3, notch=notch, beta_k=beta, alpha_k=alpha, eta_k=eta))

    for label, xe in positions_mm:
        if not shaft_start - POSITION_TOL_MM <= xe <= shaft_end + POSITION_TOL_MM:
            raise InputError(f"{label} (x = {xe:g} mm) mil kademelerinin dışında "
                             f"({shaft_start:g}–{shaft_end:g} mm). Kademeler tüm elemanları kapsamalı.")

    return FatigueInput(
        material=FatigueMaterial(
            fatigue_strength=sigma_ed * 1e6,
            bending_yield=sigma_eak * 1e6,
            tensile_strength=rm * 1e6,
            shear_allowable=tau_em * 1e6,
        ),
        surface=surface,
        steps=steps,
        sections=tuple(sections),
        torque_ratio=torque_ratio,
    )


def load_input(path: str | Path) -> ShaftInput:
    """YAML dosyasını okur ve doğrular."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"Girdi dosyası bulunamadı: {p}")
    try:
        with p.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise InputError(f"YAML dosyası okunamadı, biçim hatası var: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise InputError("Dosya UTF-8 olarak okunamadı. Dosyayı UTF-8 kodlamasıyla kaydedin.") from exc
    if data is None:
        raise InputError("Girdi dosyası boş.")
    return parse_input(data, base_dir=p.parent)

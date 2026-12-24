"""YAML girdisini okur, doğrular ve SI birimlerine çevirir."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from .assembly import DesignError
from .cad_checks import validate_cad_geometry
from .calculations import angular_velocity
from .fatigue import beta_from_alpha_eta
from .fatigue_tables import SURFACE_NAMES, normalize_surface
from .models import (
    BearingDesignInput,
    BearingSpec,
    CadInput,
    CouplingInput,
    KeyInput,
    FatigueInput,
    FatigueMaterial,
    FilletInput,
    GearInput,
    NotchSection,
    ShaftInput,
    ShaftStep,
    StiffnessInput,
)
from .stiffness import poisson_ratio, tr_g

POSITION_TOL_MM = 1e-9
POISSON_RANGE = (0.0, 0.5)

SCHEMA: dict[str, Any] = {
    "power_kw": None,
    "speed_rpm": None,
    "bearings": {"a_mm": None, "b_mm": None},
    "gear": {"x_mm": None, "pitch_diameter_mm": None, "pressure_angle_deg": None},
    "coupling": {"x_mm": None},
    "material": {"yield_strength_mpa": None},
    "safety_factor": None,
}


class InputError(ValueError):
    """Kullanıcıya gösterilecek Türkçe girdi hatası."""


OPTIONAL_TOP_LEVEL = {"fatigue", "bearings_design", "keys", "cad", "stiffness"}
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


def _check_keys(data: Any, schema: dict[str, Any], prefix: str = "", optional: set[str] = frozenset()) -> None:
    where = f"'{prefix}'" if prefix else "dosyanın en üst seviyesi"
    if not isinstance(data, dict):
        raise InputError(f"{where} bir anahtar-değer listesi olmalı.")
    for key, sub in schema.items():
        path = f"{prefix}.{key}" if prefix else key
        if key not in data:
            raise InputError(f"Zorunlu alan eksik: '{path}'.")
        if isinstance(sub, dict):
            _check_keys(data[key], sub, path)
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


def parse_input(data: Any, base_dir: str | Path | None = None) -> ShaftInput:
    """YAML'dan okunmuş sözlüğü doğrular ve SI birimli ShaftInput döndürür.

    base_dir: göreli katalog yolları bu klasöre göre çözülür (varsayılan: çalışma klasörü).
    """
    _check_keys(data, SCHEMA, optional=OPTIONAL_TOP_LEVEL)

    power_kw = _positive(data, "power_kw", "Güç")
    speed_rpm = _positive(data, "speed_rpm", "Devir")
    xa = _number(data, "bearings.a_mm")
    xb = _number(data, "bearings.b_mm")
    xg = _number(data, "gear.x_mm")
    d_mm = _positive(data, "gear.pitch_diameter_mm", "Taksimat çapı")
    alpha_deg = _number(data, "gear.pressure_angle_deg")
    xc = _number(data, "coupling.x_mm")
    re_mpa = _positive(data, "material.yield_strength_mpa", "Akma dayanımı")
    s = _positive(data, "safety_factor", "Emniyet katsayısı")

    if not 0 < alpha_deg < 45:
        raise InputError(
            f"Kavrama açısı 0° ile 45° arasında olmalı (girilen: {alpha_deg:g}°). "
            "Standart değer genellikle 20°'dir."
        )
    if abs(xa - xb) <= POSITION_TOL_MM:
        raise InputError(f"İki yatak aynı konumda olamaz (ikisi de x = {xa:g} mm).")
    for name, xbearing in (("A", xa), ("B", xb)):
        if abs(xg - xbearing) <= POSITION_TOL_MM:
            raise InputError(
                f"Dişli, {name} yatağıyla aynı konumda (x = {xg:g} mm). "
                "Dişli bir yatağın üzerine yerleştirilemez."
            )
    if abs(xg - xc) <= POSITION_TOL_MM:
        raise InputError(f"Dişli ve kaplin aynı konumda olamaz (x = {xg:g} mm).")
    if s < 1:
        raise InputError(f"Emniyet katsayısı en az 1 olmalı (girilen: {s:g}).")

    swapped = xa > xb
    if swapped:
        xa, xb = xb, xa  # A her zaman soldaki yatak

    fatigue = None
    if data.get("fatigue") is not None:
        fatigue = _parse_fatigue(data["fatigue"], re_mpa, element_positions_mm=[xa, xb, xg, xc])

    bearing_design = None
    keys: tuple[KeyInput, ...] = ()
    wants_stage3 = data.get("bearings_design") is not None or data.get("keys") is not None
    if wants_stage3 and fatigue is None:
        raise InputError("Rulman/feder seçimi ('bearings_design' veya 'keys') için 'fatigue.steps' "
                         "(kademeler) gerekli. 'fatigue' bloğunu ekleyin.")
    if data.get("bearings_design") is not None:
        bearing_design = _parse_bearing_design(data["bearings_design"], base_dir)
    if data.get("keys") is not None:
        keys = _parse_keys(data["keys"])
    cad = _parse_cad(data["cad"], fatigue) if data.get("cad") is not None else None
    stiffness = None
    if data.get("stiffness") is not None:
        if fatigue is None:
            raise InputError("Rijitlik hesabı ('stiffness') için 'fatigue.steps' (kademeler) gerekli. "
                             "'fatigue' bloğunu ekleyin.")
        cad_density = cad.density if cad is not None and data["cad"].get("density_kg_m3") is not None else None
        stiffness = _parse_stiffness(data["stiffness"], cad_density)

    mm = 1e-3
    return ShaftInput(
        power=power_kw * 1e3,
        omega=angular_velocity(speed_rpm),
        bearing_a_x=xa * mm,
        bearing_b_x=xb * mm,
        gear=GearInput(x=xg * mm, pitch_diameter=d_mm * mm, pressure_angle=math.radians(alpha_deg)),
        coupling=CouplingInput(x=xc * mm),
        yield_strength=re_mpa * 1e6,
        safety_factor=s,
        fatigue=fatigue,
        bearing_design=bearing_design,
        keys=keys,
        cad=cad,
        stiffness=stiffness,
        bearings_swapped=swapped,
    )


# alan → (StiffnessInput alanı, SI çarpanı, mesajdaki ad)
STIFFNESS_FIELDS: dict[str, tuple[str, float, str]] = {
    "gear_mass_kg": ("gear_mass", 1.0, "Dişli kütlesi"),
    "coupling_mass_kg": ("coupling_mass", 1.0, "Kaplin kütlesi"),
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
MASS_FIELDS = ("gear_mass_kg", "coupling_mass_kg")


def _parse_stiffness(data: Any, cad_density: float | None) -> StiffnessInput:
    _check_item(data, set(MASS_FIELDS), set(STIFFNESS_FIELDS) - set(MASS_FIELDS) | {"limits", "shear_deformation"},
                "stiffness")
    values: dict[str, Any] = {}

    def read(value: Any, path: str, label: str, zero_ok: bool = False) -> float:
        number = _as_number(value, path)
        if number < 0 or (number == 0 and not zero_ok):
            rule = "negatif olamaz" if zero_ok else "sıfırdan büyük olmalı"
            raise InputError(f"{label} ('{path}') {rule} (girilen: {number:g}).")
        return number

    for key, (field, factor, label) in STIFFNESS_FIELDS.items():
        if key in data:
            values[field] = read(data[key], f"stiffness.{key}", label, key in MASS_FIELDS) * factor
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
    _check_item(data, {"life_hours"}, {"catalog"}, "bearings_design")
    life = _as_number(data["life_hours"], "bearings_design.life_hours")
    if life <= 0:
        raise InputError(f"Hedef ömür ('bearings_design.life_hours') sıfırdan büyük olmalı (girilen: {life:g}).")
    if data.get("catalog") is None:
        path = DEFAULT_CATALOG
    else:
        if not isinstance(data["catalog"], str):
            raise InputError("'bearings_design.catalog' bir dosya yolu olmalı.")
        path = Path(data["catalog"])
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
    return BearingDesignInput(life_hours=life, catalog=load_bearing_catalog(path), catalog_path=str(path))


def load_bearing_catalog(path: str | Path) -> tuple[BearingSpec, ...]:
    """Rulman kataloğu YAML'ını okur ve doğrular (mm, kN → m, N)."""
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
    specs = []
    names = set()
    for i, item in enumerate(data["bearings"], start=1):
        path_label = f"katalog bearings[{i}]"
        _check_item(item, {"name", "d_mm", "D_mm", "B_mm", "C_kn", "C0_kn"}, set(), path_label)
        name = str(item["name"])
        vals = {k: _as_number(item[k], f"{path_label}.{k}") for k in ("d_mm", "D_mm", "B_mm", "C_kn", "C0_kn")}
        if any(v <= 0 for v in vals.values()):
            raise InputError(f"Katalogdaki {name} rulmanının tüm değerleri sıfırdan büyük olmalı.")
        if vals["D_mm"] <= vals["d_mm"]:
            raise InputError(f"Katalogdaki {name} rulmanında dış çap iç çaptan büyük olmalı.")
        if name in names:
            raise InputError(f"Katalogda {name} rulmanı birden fazla kez var.")
        names.add(name)
        specs.append(BearingSpec(name=name, bore=vals["d_mm"] * 1e-3, outer=vals["D_mm"] * 1e-3,
                                 width=vals["B_mm"] * 1e-3, dynamic_load=vals["C_kn"] * 1e3,
                                 static_load=vals["C0_kn"] * 1e3))
    return tuple(specs)


def _parse_keys(data: Any) -> tuple[KeyInput, ...]:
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
        loc = item["location"]
        if loc not in ("gear", "coupling"):
            raise InputError(f"'{name}' federinin yeri 'gear' (dişli) ya da 'coupling' (kaplin) olmalı "
                             f"(girilen: {loc!r}).")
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


def _parse_fatigue(data: Any, re_mpa: float, element_positions_mm: list[float]) -> FatigueInput:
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
        if has_beta:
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
        if beta < 1:
            raise InputError(f"'{name}' kesitinde βk en az 1 olmalı (girilen: {beta:g}).")
        if not shaft_start - POSITION_TOL_MM <= x <= shaft_end + POSITION_TOL_MM:
            raise InputError(f"'{name}' kesiti (x = {x:g} mm) mil kademelerinin dışında "
                             f"({shaft_start:g}–{shaft_end:g} mm).")
        sections.append(NotchSection(name=name, x=x * 1e-3, notch=str(item["notch"]),
                                     beta_k=beta, alpha_k=alpha, eta_k=eta))

    labels = ("A yatağı", "B yatağı", "Dişli", "Kaplin")
    for label, xe in zip(labels, element_positions_mm):
        if not shaft_start - POSITION_TOL_MM <= xe <= shaft_end + POSITION_TOL_MM:
            raise InputError(f"{label} (x = {xe:g} mm) mil kademelerinin dışında "
                             f"({shaft_start:g}–{shaft_end:g} mm). Kademeler tüm elemanları kapsamalı.")

    mm = 1e-3
    return FatigueInput(
        material=FatigueMaterial(
            fatigue_strength=sigma_ed * 1e6,
            bending_yield=sigma_eak * 1e6,
            tensile_strength=rm * 1e6,
            shear_allowable=tau_em * 1e6,
        ),
        surface=surface,
        steps=tuple(ShaftStep(s * mm, e * mm, d * mm) for s, e, d in steps_mm),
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

"""Dişli tasarım dosyasını okur, doğrular ve GearPairInput'a çevirir (mm, N·mm, MPa, rad)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from shaft_sizing.input_loader import (
    AUTO,
    DesignError,
    InputError,
    _as_number,
    _check_keys,
    _positive,
    is_auto,
)
from shaft_sizing.report import fmt

from .body import keyway_size
from .formatting import plain
from .geometry import tool_tip_half_width
from .models import GearFactors, GearMaterial, GearPairInput, Lubrication, Pair, Tool
from .tables import DRIVERS, MACHINES, application_factor, find_name, materials

ROOT = "gear_pair"
REQUIRED = ("speed_rpm", "teeth", "module_mm", "quality", "materials")
OPTIONAL = {"power_kw", "torque_nm", "width_mm", "width_ratio", "application_factor", "application", "helix_angle_deg",
            "pinion_hand", "pressure_angle_deg", "profile_shift", "center_distance_mm", "pinion_shift", "tool", "reversing", "safety",
            "lubrication", "factors", "bore_mm", "keyway"}
REPORT_FIELDS = ("project", "author")
HANDS = ("right", "left")
SHIFT_RANGE = (-1.0, 1.5)
REVERSING_ROOT_SAFETY = 2.0
STEEL_E_GPA, STEEL_DENSITY, CAST_DENSITY = 206, 7850, 7200      # elle girilen malzemenin varsayılanları
AT_LEAST_ONE = ("kv", "kh_beta", "kf_beta", "kh_alpha", "kf_alpha")
POSITIVE = ("z_l", "z_v", "z_r")
POSITIVE_PAIRS = ("y_nt", "y_delta_rel", "y_r_rel", "y_x", "z_nt", "z_w", "z_x", "z_bd")


def _in_range(value: Any, path: str, label: str, low: float, high: float, unit: str = "") -> float:
    number = _as_number(value, path)
    if not low <= number <= high:
        raise InputError(f"{label} ('{path}') {plain(low)}…{plain(high)}{unit} arasında olmalı (girilen: {plain(number)}).")
    return number


def _above_zero(value: Any, path: str, label: str, high: float | None = None) -> float:
    number = _as_number(value, path)
    if number <= 0 or high is not None and number > high:
        limit = "sıfırdan büyük" + (f" ve en çok {plain(high)}" if high is not None else "")
        raise InputError(f"{label} ('{path}') {limit} olmalı (girilen: {plain(number)}).")
    return number


def _at_least(value: Any, path: str, label: str, low: float) -> float:
    number = _as_number(value, path)
    if number < low:
        raise InputError(f"{label} ('{path}') en az {plain(low)} olmalı (girilen: {plain(number)}).")
    return number


def _integer(value: Any, path: str, label: str, low: int, high: int) -> int:
    number = _as_number(value, path)
    if number != int(number) or not low <= number <= high:
        raise InputError(f"{label} ('{path}') {low}…{high} arasında bir tam sayı olmalı (girilen: {plain(number)}).")
    return int(number)


def _boolean(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        raise InputError(f"'{path}' true ya da false olmalı (girilen: {value!r}).")
    return value


def _two(value: Any, path: str) -> list:
    if not isinstance(value, list) or len(value) != 2:
        raise InputError(f"'{path}' iki öğeli bir liste olmalı: [pinyon, çark] (girilen: {value!r}).")
    return value


def _exactly_one(gear: dict[str, Any], names: tuple[str, str]) -> str:
    """İki alandan verileni; ikisi de varsa ya da ikisi de yoksa hata."""
    given = [n for n in names if n in gear]
    both = f"'{ROOT}.{names[0]}' ya da '{ROOT}.{names[1]}'"
    if not given:
        raise InputError(f"Zorunlu alan eksik: {both}. Birini girin.")
    if len(given) == 2:
        raise InputError(f"{both} alanlarından yalnız biri verilmeli, ikisi birden değil.")
    return given[0]


def _block(gear: dict[str, Any], name: str, required: tuple[str, ...], optional: tuple[str, ...]) -> dict[str, Any]:
    """İsteğe bağlı alt blok; yoksa boş sözlük."""
    if gear.get(name) is None:
        return {}
    _check_keys(gear[name], dict.fromkeys(required), f"{ROOT}.{name}", set(optional))
    return gear[name]


def _parse_material(item: Any, path: str) -> GearMaterial:
    if isinstance(item, dict):
        _check_keys(item, dict.fromkeys(("root_strength_mpa", "contact_strength_mpa")), path,
                    {"hardened", "cast_iron", "e_gpa", "poisson", "density_kg_m3"})
        hardened = _boolean(item.get("hardened", False), f"{path}.hardened")
        cast = _boolean(item.get("cast_iron", False), f"{path}.cast_iron")
        if cast and hardened:
            raise InputError(f"'{path}.cast_iron: true' ile '{path}.hardened: true' birlikte verilemez: YX, dökme demirde ve "
                             "sertleştirilmiş çelikte ayrı kurala göre alınır.")
        if cast and "e_gpa" not in item:
            raise InputError(f"Zorunlu alan eksik: '{path}.e_gpa'. Varsayılan {STEEL_E_GPA} GPa çeliktir; dökme demirin "
                             "elastiklik modülünü girin: kır dökme demirde yaklaşık 118, temperde 170, küresel grafitlide "
                             "173 GPa.")
        return GearMaterial(
            name="elle girildi",
            root_strength=_above_zero(item["root_strength_mpa"], f"{path}.root_strength_mpa", "Diş dibi mukavemeti"),
            contact_strength=_above_zero(item["contact_strength_mpa"], f"{path}.contact_strength_mpa",
                                         "Yüzey basıncı mukavemeti"),
            e_modulus=_above_zero(item.get("e_gpa", STEEL_E_GPA), f"{path}.e_gpa", "Elastiklik modülü") * 1e3,
            poisson=_in_range(item.get("poisson", 0.3), f"{path}.poisson", "Poisson oranı", 0, 0.5),
            hardened=hardened, size_class="cast" if cast else "hard" if hardened else "normal",
            density=_above_zero(item.get("density_kg_m3", CAST_DENSITY if cast else STEEL_DENSITY),
                                f"{path}.density_kg_m3", "Yoğunluk"))
    table = materials()
    name = find_name(item, tuple(table))
    if name is None:
        raise InputError(f"Bilinmeyen malzeme ('{path}'): {item!r}. Geçerli adlar: {', '.join(table)}. "
                         "Listede yoksa root_strength_mpa ve contact_strength_mpa değerlerini girin.")
    return table[name]


def _parse_application(gear: dict[str, Any]) -> tuple[float, tuple[str, str] | None]:
    """(KA, tablodan alındıysa (tahrik, iş makinesi))."""
    path = f"{ROOT}.application"
    if _exactly_one(gear, ("application_factor", "application")) == "application_factor":
        return _in_range(gear["application_factor"], f"{path}_factor", "Uygulama faktörü KA", 1, 3), None
    _check_keys(gear["application"], {"driver": None, "machine": None}, path)
    found = []
    for field, label, names in (("driver", "tahrik", DRIVERS), ("machine", "iş makinesi", MACHINES)):
        value = gear["application"][field]
        name = find_name(value, names)
        if name is None:
            raise InputError(f"Bilinmeyen {label} ('{path}.{field}'): {value!r}. Geçerli adlar: {', '.join(names)}.")
        found.append(name)
    return application_factor(*found), (found[0], found[1])


def _parse_tool(gear: dict[str, Any], alpha: float) -> Tool:
    path, given = f"{ROOT}.tool", _block(gear, "tool", (), ("dedendum", "tip_radius"))
    default = Tool()
    tool = Tool(_in_range(given.get("dedendum", default.dedendum), f"{path}.dedendum", "Takımın baş yüksekliği", 1.1, 1.5),
                _in_range(given.get("tip_radius", default.tip_radius), f"{path}.tip_radius", "Takımın uç yarıçapı", 0, 0.5))
    if tool_tip_half_width(alpha, tool.dedendum, tool.tip_radius) < 0:
        largest = (math.pi / 4 - tool.dedendum * math.tan(alpha)) * math.cos(alpha) / (1 - math.sin(alpha))
        raise InputError(f"Takımın uç yarıçapı ('{path}.tip_radius': {plain(tool.tip_radius)}) bu takıma sığmıyor. "
                         f"αn = {plain(round(math.degrees(alpha), 6))}° ve dedendum = {plain(tool.dedendum)} için tip_radius "
                         f"en çok {fmt(math.floor(largest * 1e3) / 1e3, 3)} olabilir.")
    return tool


def _parse_lubrication(gear: dict[str, Any]) -> Lubrication:
    path, given = f"{ROOT}.lubrication", _block(gear, "lubrication", (), ("viscosity_40_mm2s", "roughness_rz_um"))
    viscosity = roughness = None
    if "viscosity_40_mm2s" in given:
        viscosity = _in_range(given["viscosity_40_mm2s"], f"{path}.viscosity_40_mm2s", "Yağın 40 °C'deki viskozitesi",
                              10, 1000, " mm²/s")
    if "roughness_rz_um" in given:
        roughness = _pair(given["roughness_rz_um"], f"{path}.roughness_rz_um",
                          lambda v, p: _in_range(v, p, "Yüzey pürüzlülüğü Rz", 0.5, 50, " µm"))
    return Lubrication(viscosity, roughness)


def _pair(value: Any, path: str, check) -> Pair:
    """Sayı ya da [pinyon, çark]; tek sayı ikisi için de geçerlidir."""
    if not isinstance(value, list):
        number = check(value, path)
        return number, number
    first, second = _two(value, path)
    return check(first, f"{path}[1]"), check(second, f"{path}[2]")


def _parse_body(gear: dict[str, Any]) -> tuple[Pair, tuple[bool, bool]]:
    """(delik çapları, feder yuvaları)"""
    path = f"{ROOT}.keyway"
    bore = _pair(gear.get("bore_mm", 0), f"{ROOT}.bore_mm", lambda v, p: _at_least(v, p, "Göbek deliği", 0))
    keyway = _pair(gear.get("keyway", False), path, _boolean)
    for name, diameter, cut in zip(("pinyonun", "çarkın"), bore, keyway):
        if cut and diameter == 0:
            raise InputError(f"Feder yuvası ('{path}') için delik gerekir; {name} deliği yok. '{ROOT}.bore_mm' girin ya da "
                             "yuvayı dişli dişli yazın: [false, true] yalnız çarkta yuva açar.")
        if cut:
            try:
                keyway_size(diameter)
            except DesignError as exc:
                raise InputError(f"Feder yuvası ('{path}') {name} {plain(diameter)} mm çaplı deliğine açılamaz: DIN 6885 "
                                 "tablosu 12 < d ≤ 50 mm içindir. Çapı değiştirin ya da o dişliye false yazın.") from exc
    return bore, keyway


def _parse_report(data: dict[str, Any]) -> dict[str, str]:
    """PDF raporunun kapağı: proje adı ve hazırlayan."""
    report = data.get("report")
    if report is None:
        return {}
    _check_keys(report, {}, "report", set(REPORT_FIELDS))
    for name, value in report.items():
        if value is not None and not isinstance(value, str):
            raise InputError(f"'report.{name}' bir metin olmalı (girilen: {value!r}).")
    return {name: (value or "").strip() for name, value in report.items()}


def _parse_factors(gear: dict[str, Any]) -> GearFactors:
    given = _block(gear, "factors", (), (*AT_LEAST_ONE, *POSITIVE, *POSITIVE_PAIRS))
    values: dict[str, Any] = {}
    for name, value in given.items():
        path = f"{ROOT}.factors.{name}"
        if name in AT_LEAST_ONE:
            values[name] = _at_least(value, path, "Yük faktörü", 1)
        elif name in POSITIVE:
            values[name] = _above_zero(value, path, "Faktör")
        else:
            values[name] = _pair(value, path, lambda v, p: _above_zero(v, p, "Faktör"))
    return GearFactors(**values)


def parse_gear_input(data: Any) -> GearPairInput:
    """Tasarım dosyasından okunmuş sözlüğü (gear_pair dahil, dosyanın tamamı) doğrular."""
    if isinstance(data, dict) and ROOT not in data and ("bearings" in data or "elements" in data):
        raise InputError("Bu bir mil tasarımı; python -m shaft_sizing ile açın.")
    _check_keys(data, {ROOT: None}, optional={"report"})
    gear = data[ROOT]
    _check_keys(gear, dict.fromkeys(REQUIRED), ROOT, OPTIONAL)

    power = torque = width = width_ratio = None
    if _exactly_one(gear, ("power_kw", "torque_nm")) == "power_kw":
        power = _positive(data, f"{ROOT}.power_kw", "Güç")
    else:
        torque = _positive(data, f"{ROOT}.torque_nm", "Tork") * 1e3
    speed = _positive(data, f"{ROOT}.speed_rpm", "Devir")

    z1, z2 = (_integer(z, f"{ROOT}.teeth[{i}]", "Diş sayısı", 8, 1000)
              for i, z in enumerate(_two(gear["teeth"], f"{ROOT}.teeth"), start=1))
    if z1 > z2:
        raise InputError(f"'{ROOT}.teeth': önce küçük dişliyi yazın, z1 ≤ z2 olmalı (girilen: [{z1}, {z2}]).")

    module = gear["module_mm"]
    if is_auto(module):
        module = None
    elif isinstance(module, str):
        raise InputError(f"Modül ('{ROOT}.module_mm') 0,3…50 mm arasında bir sayı ya da {AUTO} olmalı "
                         f"(girilen: {module!r}).")
    else:
        module = _in_range(module, f"{ROOT}.module_mm", "Modül", 0.3, 50, " mm")

    if _exactly_one(gear, ("width_mm", "width_ratio")) == "width_mm":
        width = _positive(data, f"{ROOT}.width_mm", "Diş genişliği")
    else:
        width_ratio = _above_zero(gear["width_ratio"], f"{ROOT}.width_ratio", "Genişlik oranı ψ = b/(π·mn)", 30)

    ka, application = _parse_application(gear)
    helix = _in_range(gear.get("helix_angle_deg", 0), f"{ROOT}.helix_angle_deg", "Helis açısı", 0, 30, "°")
    hand = gear.get("pinion_hand", HANDS[0])
    if hand not in HANDS:
        raise InputError(f"Pinyonun helis yönü ('{ROOT}.pinion_hand') right (sağ) ya da left (sol) olmalı (girilen: {hand!r}). "
                         "Çarkın yönü hep tersidir.")
    alpha = math.radians(_in_range(gear.get("pressure_angle_deg", 20), f"{ROOT}.pressure_angle_deg", "Kavrama açısı",
                                   15, 25, "°"))

    distance = pinion_shift = None
    shift: Pair = (0.0, 0.0)
    if "center_distance_mm" in gear:
        distance = _positive(data, f"{ROOT}.center_distance_mm", "Eksen aralığı")
        if "profile_shift" in gear:
            raise InputError(f"'{ROOT}.center_distance_mm' ile '{ROOT}.profile_shift' birlikte verilemez: profil kaydırma "
                             f"eksen aralığından hesaplanır. x1'i seçmek için '{ROOT}.pinion_shift' yazın.")
        if module is None:
            raise InputError(f"'{ROOT}.center_distance_mm' ile '{ROOT}.module_mm: {AUTO}' birlikte verilemez. "
                             "Eksen aralığı verildiyse modülü de girin.")
        if "pinion_shift" in gear:
            pinion_shift = _in_range(gear["pinion_shift"], f"{ROOT}.pinion_shift", "Profil kaydırma x1", *SHIFT_RANGE)
    elif "pinion_shift" in gear:
        raise InputError(f"'{ROOT}.pinion_shift' yalnız '{ROOT}.center_distance_mm' ile birlikte verilebilir. "
                         f"Eksen aralığı verilmediyse '{ROOT}.profile_shift: [x1, x2]' yazın.")
    if "profile_shift" in gear:
        x1, x2 = (_in_range(x, f"{ROOT}.profile_shift[{i}]", f"Profil kaydırma x{i}", *SHIFT_RANGE)
                  for i, x in enumerate(_two(gear["profile_shift"], f"{ROOT}.profile_shift"), start=1))
        shift = (x1, x2)

    reversing = _boolean(gear.get("reversing", False), f"{ROOT}.reversing")
    safety = _block(gear, "safety", (), ("root", "flank"))
    bore, keyway = _parse_body(gear)
    return GearPairInput(
        speed_rpm=speed, teeth=(z1, z2),
        quality=_integer(gear["quality"], f"{ROOT}.quality", "Kalite", 4, 12),
        materials=tuple(_parse_material(m, f"{ROOT}.materials[{i}]")
                        for i, m in enumerate(_two(gear["materials"], f"{ROOT}.materials"), start=1)),
        application_factor=ka, power_kw=power, torque=torque, module=module, width=width, width_ratio=width_ratio,
        application=application, helix_angle=math.radians(helix), pinion_hand=hand, pressure_angle=alpha,
        profile_shift=shift,
        center_distance=distance, pinion_shift=pinion_shift, tool=_parse_tool(gear, alpha), reversing=reversing,
        root_safety=_at_least(safety.get("root", REVERSING_ROOT_SAFETY if reversing else 1.4), f"{ROOT}.safety.root",
                              "Diş dibi emniyeti SFmin", 1),
        flank_safety=_at_least(safety.get("flank", 1.2), f"{ROOT}.safety.flank", "Yüzey emniyeti SHmin", 1),
        lubrication=_parse_lubrication(gear), factors=_parse_factors(gear),
        bore=bore, keyway=keyway, **_parse_report(data))


def load_gear_input(path: str | Path) -> GearPairInput:
    """Dişli tasarım dosyasını okur ve doğrular."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"Tasarım dosyası bulunamadı: {p}")
    try:
        with p.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise InputError(f"Tasarım dosyası okunamadı, biçim hatası var: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise InputError("Tasarım dosyası UTF-8 olarak okunamadı. Dosyayı UTF-8 kodlamasıyla kaydedin.") from exc
    if data is None:
        raise InputError("Tasarım dosyası boş.")
    return parse_gear_input(data)

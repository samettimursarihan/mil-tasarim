"""Kayış-kasnak tasarım dosyasını okur, doğrular ve BeltInput'a çevirir (mm, N·mm, MPa, kW)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from shaft_sizing.input_checks import (
    _above_zero,
    _at_least,
    _boolean,
    _exactly_one,
    _in_range,
    _integer,
    _parse_report,
    find_name,
    read_design,
)
from shaft_sizing.input_loader import AUTO, InputError, _check_keys, _positive, is_auto, refuse_other_design
from shaft_sizing.text_report import plain

from .models import FLAT, TIMING, TYPE_NAMES, V, BeltInput, FlatInput, FlatMaterial, TimingInput, VInput
from .tables import DRIVERS, MACHINES, PITCHES, PROFILES, TIMING_SERVICE, flat_materials, service_factor

ROOT = "belt_drive"
COMMON = ("type", "power_kw", "torque_nm", "speed_rpm", "service_factor", "service", "center_distance_mm")
FIELDS = {                                   # kayış türü → yalnız onda yazılabilen alanlar da dahil
    FLAT: ("small_diameter_mm", "large_diameter_mm", "ratio", "material", "thickness_mm", "width_mm", "crossed", "friction"),
    V: ("profile", "small_diameter_mm", "large_diameter_mm", "ratio", "belts", "max_belts", "belt_length_mm"),
    TIMING: ("pitch", "teeth", "ratio", "width_mm", "belt_teeth"),
}
REQUIRED = {FLAT: ("type", "speed_rpm", "small_diameter_mm", "material", "thickness_mm"), V: ("type", "speed_rpm"),
            TIMING: ("type", "speed_rpm")}
MATERIAL_REQUIRED = {"allowable_stress_mpa": "Emniyetli gerilme σem", "bending_modulus_mpa": "Eğilmedeki elastiklik modülü Eb",
                     "density_kg_m3": "Yoğunluk"}
MATERIAL_OPTIONAL = {"modulus_mpa": "Çekmedeki elastiklik modülü E", "max_speed_ms": "En büyük hız",
                     "max_bend_frequency_hz": "En büyük eğilme frekansı"}
MAX_BELTS = 20
Check = Callable[[Any, str], Any]


def _path(name: str) -> str:
    return f"{ROOT}.{name}"


def _missing(name: str, why: str) -> InputError:
    return InputError(f"Zorunlu alan eksik: '{_path(name)}'. {why}")


def _or_auto(belt: dict[str, Any], name: str, limits: str, check: Check) -> Any:
    """Sayı ya da auto (yazılmazsa auto); auto ise None. limits: iletideki geçerli aralık."""
    value = belt.get(name, AUTO)
    if is_auto(value):
        return None
    if isinstance(value, str) or value is None:
        raise InputError(f"'{_path(name)}' {limits} ya da {AUTO} olmalı (girilen: {value!r}).")
    return check(value, _path(name))


def _name(value: Any, path: str, label: str, names: tuple[str, ...], hint: str = "") -> str:
    """Listedeki ad; büyük/küçük harf ve Türkçe harfsiz yazım fark etmez."""
    found = find_name(value, names)
    if found is None:
        raise InputError(f"Bilinmeyen {label} ('{path}'): {value!r}. Geçerli adlar: {', '.join(names)}.{hint}")
    return found


def _name_or_auto(belt: dict[str, Any], name: str, label: str, names: tuple[str, ...]) -> str | None:
    value = belt.get(name, AUTO)
    return None if is_auto(value) else _name(value, _path(name), label, (*names, AUTO))


def _ratio(belt: dict[str, Any]) -> float:
    return _in_range(belt["ratio"], _path("ratio"), "Oran (büyük / küçük)", 1, 20)


def _large_diameter(belt: dict[str, Any], small: float) -> float:
    value = _above_zero(belt["large_diameter_mm"], _path("large_diameter_mm"), "Büyük kasnağın çapı")
    return _at_least(value, _path("large_diameter_mm"), "Büyük kasnağın çapı küçük kasnağınkinden küçük olamaz; çap", small)


# ------------------------------------------------------------------ ortak alanlar

def _parse_type(belt: Any) -> str:
    listed = ", ".join(f"{kind} ({name})" for kind, name in TYPE_NAMES.items())
    if not isinstance(belt, dict):
        raise InputError(f"'{ROOT}' bir anahtar-değer listesi olmalı.")
    if "type" not in belt:
        raise _missing("type", f"Kayışın türünü yazın: {listed}.")
    kind = find_name(belt["type"], tuple(TYPE_NAMES))
    if kind is None:
        raise InputError(f"Bilinmeyen kayış türü ('{_path('type')}'): {belt['type']!r}. Geçerli türler: {listed}.")
    own = {*COMMON, *FIELDS[kind]}
    for name in belt:
        if name not in own and (owners := [t for t, names in FIELDS.items() if name in names]):
            raise InputError(f"'{_path(name)}' {TYPE_NAMES[kind]} tasarımında yazılamaz; bu alan "
                             f"{' ve '.join(f'{TYPE_NAMES[t]} ({t})' for t in owners)} içindir.")
    _check_keys(belt, dict.fromkeys(REQUIRED[kind]), ROOT, own)
    return kind


def _parse_service(belt: dict[str, Any], kind: str) -> tuple[float, tuple[str, str, float] | None]:
    """(C, tablodan alındıysa (tahrik, iş makinesi, günde saat))"""
    if _exactly_one(belt, ("service_factor", "service"), ROOT) == "service_factor":
        return _in_range(belt["service_factor"], _path("service_factor"), "İşletme faktörü C", 1, 3), None
    given, path = belt["service"], _path("service")
    _check_keys(given, dict.fromkeys(("driver", "machine", "hours_per_day")), path)
    driver = _name(given["driver"], f"{path}.driver", "tahrik", DRIVERS)
    machine = _name(given["machine"], f"{path}.machine", "iş makinesi", MACHINES)
    hours = _above_zero(given["hours_per_day"], f"{path}.hours_per_day", "Günlük çalışma süresi [saat]", 24)
    factor = service_factor(driver, machine, hours) * (TIMING_SERVICE if kind == TIMING else 1)
    return factor, (driver, machine, hours)


def _parse_common(data: dict[str, Any], kind: str) -> dict[str, Any]:
    belt = data[ROOT]
    power = torque = None
    if _exactly_one(belt, ("power_kw", "torque_nm"), ROOT) == "power_kw":
        power = _positive(data, _path("power_kw"), "Güç")
    else:
        torque = _positive(data, _path("torque_nm"), "Tork") * 1e3
    speed = _positive(data, _path("speed_rpm"), "Devir")
    factor, service = _parse_service(belt, kind)
    distance = _or_auto(belt, "center_distance_mm", "sıfırdan büyük bir sayı", lambda v, p: _above_zero(v, p, "Eksen aralığı"))
    return dict(speed_rpm=speed, power_kw=power, torque=torque, service_factor=factor, service=service,
                center_distance=distance, given=frozenset(belt), **_parse_report(data))


# ------------------------------------------------------------------ düz kayış

def _parse_material(item: Any) -> FlatMaterial:
    path = _path("material")
    if isinstance(item, dict):
        _check_keys(item, dict.fromkeys(MATERIAL_REQUIRED), path, set(MATERIAL_OPTIONAL))
        values = {name: _above_zero(item[name], f"{path}.{name}", label)
                  for name, label in (MATERIAL_REQUIRED | MATERIAL_OPTIONAL).items() if name in item}
        return FlatMaterial("elle girildi", values["allowable_stress_mpa"], values["bending_modulus_mpa"],
                            values["density_kg_m3"], values.get("modulus_mpa"), values.get("max_speed_ms"),
                            values.get("max_bend_frequency_hz"), given=True)
    table = flat_materials()
    return table[_name(item, path, "malzeme", tuple(table),
                       f" Listede yoksa {', '.join(MATERIAL_REQUIRED)} değerlerini girin.")]


def _parse_flat(belt: dict[str, Any], common: dict[str, Any]) -> FlatInput:
    small = _above_zero(belt["small_diameter_mm"], _path("small_diameter_mm"), "Küçük kasnağın çapı")
    large = ratio = None
    if _exactly_one(belt, ("large_diameter_mm", "ratio"), ROOT) == "ratio":
        ratio = _ratio(belt)
    else:
        large = _large_diameter(belt, small)
    material = _parse_material(belt["material"])
    if "friction" in belt:
        friction = _in_range(belt["friction"], _path("friction"), "Sürtünme katsayısı μ", 0.05, 1)
    elif material.friction is None:
        raise _missing("friction", "Elle girilen malzemede sürtünme katsayısı μ de yazılmalı (0,05…1).")
    else:
        friction = material.friction
    return FlatInput(
        **common, material=material, friction=friction, small_diameter=small, large_diameter=large, ratio=ratio,
        thickness=_above_zero(belt["thickness_mm"], _path("thickness_mm"), "Kayışın kalınlığı"),
        width=_or_auto(belt, "width_mm", "sıfırdan büyük bir sayı", lambda v, p: _above_zero(v, p, "Kayışın genişliği")),
        crossed=_boolean(belt.get("crossed", False), _path("crossed")))


# ------------------------------------------------------------------ dar V kayışı

def _parse_v(belt: dict[str, Any], common: dict[str, Any]) -> VInput:
    profile = _name_or_auto(belt, "profile", "kesit", tuple(PROFILES))
    smallest = min(p.diameters[0] for p in PROFILES.values()) if profile is None else PROFILES[profile].diameters[0]
    label = "Küçük kasnağın çapı" if profile is None else f"{profile} kesitinde küçük kasnağın çapı"
    small = _or_auto(belt, "small_diameter_mm", f"en az {smallest} mm olan bir sayı", lambda v, p: _at_least(v, p, label, smallest))

    large = ratio = None
    if _exactly_one(belt, ("large_diameter_mm", "ratio"), ROOT) == "ratio":
        ratio = _ratio(belt)
    elif small is None:
        raise InputError(f"'{_path('large_diameter_mm')}' yalnız '{_path('small_diameter_mm')}' sayı olarak yazıldıysa "
                         f"verilebilir. Küçük kasnağı program seçecekse '{_path('ratio')}' (1…20) yazın.")
    else:
        large = _large_diameter(belt, small)

    def count(value: Any, path: str) -> int:
        return _integer(value, path, "Kayış sayısı", 1, MAX_BELTS)
    belts = _or_auto(belt, "belts", f"1…{MAX_BELTS} arasında bir tam sayı", count)
    limit = {}
    if "max_belts" in belt:
        if belts is not None:
            raise InputError(f"'{_path('max_belts')}' yalnız '{_path('belts')}' {AUTO} iken yazılabilir (1…{MAX_BELTS}).")
        limit = {"max_belts": count(belt["max_belts"], _path("max_belts"))}

    length = None
    if "belt_length_mm" in belt:
        if profile is None or small is None:
            raise InputError(f"'{_path('belt_length_mm')}' için '{_path('profile')}' ad, '{_path('small_diameter_mm')}' sayı "
                             "olarak yazılmalı; ikisinde de auto olamaz.")
        _refuse_distance(common, "belt_length_mm")
        lengths = tuple(PROFILES[profile].lengths)
        length = _in_range(belt["belt_length_mm"], _path("belt_length_mm"), f"{profile} kayışının etken boyu", lengths[0],
                           lengths[-1], " mm")
    return VInput(**common, profile=profile, small_diameter=small, large_diameter=large, ratio=ratio, belts=belts,
                  belt_length=length, **limit)


def _refuse_distance(common: dict[str, Any], name: str) -> None:
    if common["center_distance"] is not None:
        raise InputError(f"'{_path(name)}' ile '{_path('center_distance_mm')}' birlikte verilemez: eksen aralığı eldeki "
                         "kayışın boyundan bulunur.")


# ------------------------------------------------------------------ dişli kayış

def _parse_teeth(value: Any, path: str) -> tuple[int, int]:
    if not isinstance(value, list) or len(value) != 2:
        raise InputError(f"'{path}' iki öğeli bir liste olmalı: [z1, z2], önce küçük kasnak, 10…300 (girilen: {value!r}).")
    z1, z2 = (_integer(z, f"{path}[{i}]", "Diş sayısı", 10, 300) for i, z in enumerate(value, start=1))
    if z1 > z2:
        raise InputError(f"'{path}': önce küçük kasnağı yazın, z1 ≤ z2 olmalı (girilen: [{z1}, {z2}]).")
    return z1, z2


def _parse_timing(belt: dict[str, Any], common: dict[str, Any]) -> TimingInput:
    pitch = _name_or_auto(belt, "pitch", "hatve", tuple(PITCHES))
    teeth = _or_auto(belt, "teeth", "[z1, z2] listesi (10…300, z1 ≤ z2)", _parse_teeth)
    ratio = None
    if teeth is None:
        if "ratio" not in belt:
            raise _missing("ratio", f"Diş sayılarını program seçerken oran (1…20) gerekir; ya da '{_path('teeth')}' yazın.")
        ratio = _ratio(belt)
    elif "ratio" in belt:
        raise InputError(f"'{_path('ratio')}' ile '{_path('teeth')}' birlikte verilemez: oran diş sayılarından bulunur.")

    widest = None if pitch is None else PITCHES[pitch].widths[-1]
    limits = "sıfırdan büyük bir sayı" if widest is None else f"sıfırdan büyük ve en çok {plain(widest)} olan bir sayı"
    width = _or_auto(belt, "width_mm", limits, lambda v, p: _above_zero(v, p, "Kayışın genişliği", widest))
    if width is not None and pitch is None:
        raise InputError(f"'{_path('width_mm')}' için '{_path('pitch')}' ad olarak yazılmalı ({', '.join(PITCHES)}).")

    belt_teeth = None
    if "belt_teeth" in belt:
        belt_teeth = _integer(belt["belt_teeth"], _path("belt_teeth"), "Kayışın diş sayısı", 10, 1000)
        if pitch is None or teeth is None:
            raise InputError(f"'{_path('belt_teeth')}' için '{_path('pitch')}' ad, '{_path('teeth')}' [z1, z2] olarak "
                             "yazılmalı; ikisinde de auto olamaz.")
        _refuse_distance(common, "belt_teeth")
    return TimingInput(**common, pitch=pitch, teeth=teeth, ratio=ratio, width=width, belt_teeth=belt_teeth)


# ------------------------------------------------------------------ dosya

PARSERS = {FLAT: _parse_flat, V: _parse_v, TIMING: _parse_timing}


def parse_belt_input(data: Any) -> BeltInput:
    """Tasarım dosyasından okunmuş sözlüğü (belt_drive dahil, dosyanın tamamı) doğrular."""
    if isinstance(data, dict) and ROOT not in data:
        refuse_other_design(data, "bearings", "elements", "gear_pair")
    _check_keys(data, {ROOT: None}, optional={"report"})
    kind = _parse_type(data[ROOT])
    return PARSERS[kind](data[ROOT], _parse_common(data, kind))


def load_belt_input(path: str | Path) -> BeltInput:
    """Kayış-kasnak tasarım dosyasını okur ve doğrular."""
    return parse_belt_input(read_design(path))

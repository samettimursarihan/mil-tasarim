"""Dişli çiftinin sonucundan mil hesabına girilecek değerler ve bunların mil formuna yazılışını anlatan metinler."""

from __future__ import annotations

import math
from typing import Any

from shaft_sizing.form_data import HAND_CHOICES, POWER_CHOICES, is_blank, number_text, parse_number
from shaft_sizing.input_loader import InputError

from .models import GEAR_NAMES, GearDesign

OPPOSITE = {"right": "left", "left": "right"}
SLOTS = tuple(POWER_CHOICES)                     # "1. eleman", "2. eleman"
HAND_NAMES = {hand: name for name, hand in HAND_CHOICES.items()}
# Pinyon çarkı döndürür: pinyonun mili gücü dişliye verir, çark kendi miline verir
DRIVES = (False, True)
ASSUMPTION = ("Pinyonun çarkı döndürdüğü kabul edilir: pinyon gücü milinden alır, çark miline verir. Güç girişi buna göre "
              "seçilir.")
UNCHANGED = ("Elemanın yeri, kavrama yeri, dönüş yönü ve bağlantısı değişmedi, denetleyin. KA aktarılmaz; mil hesabı anma "
             "torkuyla yapılır.")


def _significant(value: float, digits: int) -> float:
    return float(f"{value:.{digits}g}")


def gear_hand(design: GearDesign, i: int) -> str | None:
    """Dişlinin helis yönü (right | left); düz dişlide None. Çarkınki pinyonunkinin tersidir."""
    if design.inp.helix_angle == 0:
        return None
    return design.inp.pinion_hand if i == 0 else OPPOSITE[design.inp.pinion_hand]


def shaft_values(design: GearDesign, i: int) -> dict[str, Any]:
    """Mil hesabında dişliye (0 pinyon, 1 çark) ve mile girilecek değerler. Seçilmiş bir modül gerekir."""
    inp, r = design.inp, design.result
    power = inp.power_kw
    if power is None:                            # T1 [N·mm] ve n1'den [kW]
        power = _significant(r.torque / 1e3 * 2 * math.pi * inp.speed_rpm / 60000, 6)
    return {
        "power_kw": power,
        "speed_rpm": round(r.speed_rpm[i], 4),
        "hand": gear_hand(design, i),
        "pitch_diameter_mm": round(r.dw[i], 4),
        "pressure_angle_deg": round(math.degrees(r.alpha_wn), 4),
        "helix_angle_deg": round(math.degrees(r.beta_w), 4),
        "mass_kg": None if r.mass[i] is None else _significant(r.mass[i], 4),
    }


def _gear_text(values: dict[str, Any]) -> str:
    """'yuvarlanma dairesi çapı 201,0309 mm, …, kütle 8,188 kg'"""
    hand = "" if values["hand"] is None else f" ({HAND_NAMES[values['hand']]})"
    mass = "" if values["mass_kg"] is None else f", kütle {number_text(values['mass_kg'])} kg"
    return (f"yuvarlanma dairesi çapı {number_text(values['pitch_diameter_mm'])} mm, kavrama açısı "
            f"{number_text(values['pressure_angle_deg'])}°, helis açısı {number_text(values['helix_angle_deg'])}°{hand}{mass}")


def power_slot(i: int, slot: int) -> int:
    """Gücü mile veren eleman: aktarılan dişli çarksa kendisi, pinyonsa öteki eleman."""
    return slot if DRIVES[i] else 1 - slot


def preview_text(values: dict[str, Any], i: int, slot: int) -> str:
    """Aktarmadan önce: mil formuna ne yazılacağı."""
    mass = " Kütle hesaplanamadığı için yazılmaz." if values["mass_kg"] is None else ""
    return (f"Yazılacaklar: {SLOTS[slot]} Dişli; {_gear_text(values)}; güç {number_text(values['power_kw'])} kW, devir "
            f"{number_text(values['speed_rpm'])} d/dk; güç girişi {SLOTS[power_slot(i, slot)]}.{mass}")


def _change(old: Any, new: float) -> str:
    """'5 → 11'; eski değer aynıysa ya da okunamıyorsa yalnız yenisi."""
    try:
        before = None if is_blank(old) else parse_number(old, "") if isinstance(old, str) else float(old)
    except InputError:
        before = None
    return number_text(new) if before is None or before == new else f"{number_text(before)} → {number_text(new)}"


def transfer_text(before: dict[str, Any], values: dict[str, Any], i: int, slot: int) -> str:
    """Aktarmadan sonra mil sayfasındaki bilgi. before: mil formunun aktarmadan önceki hali."""
    mass = " Dişlinin kütlesi hesaplanamadı, kütle alanı değişmedi." if values["mass_kg"] is None else ""
    return (f"{GEAR_NAMES[i].capitalize()} {SLOTS[slot]}a yazıldı: {_gear_text(values)}; güç girişi "
            f"{SLOTS[power_slot(i, slot)]}. Milin gücü {_change(before['power_kw'], values['power_kw'])} kW, devri "
            f"{_change(before['speed_rpm'], values['speed_rpm'])} d/dk oldu.{mass} {UNCHANGED}")

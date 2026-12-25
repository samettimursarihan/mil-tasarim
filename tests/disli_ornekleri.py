"""Dişli testlerinin ortak verisi: örnek dosyalar ve beklenen değerleriyle hesap dallarını deneyen tasarımlar."""
import copy
from pathlib import Path

import yaml

from gear_sizing.design import design_pair
from gear_sizing.input_loader import parse_gear_input

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "disli"
EXAMPLE_NAMES = ("duz", "helis", "modul", "delikli")


def example(name):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def gear(text):
    """YAML akış biçimindeki gear_pair alanları → dosyanın tamamı."""
    return {"gear_pair": yaml.safe_load("{" + text + "}")}


def design(data):
    return design_pair(parse_gear_input(copy.deepcopy(data)))


def changed(data, **fields):
    """Alanları değiştirilmiş kopya; değeri None olan alan silinir."""
    data = copy.deepcopy(data)
    for name, value in fields.items():
        if value is None:
            data["gear_pair"].pop(name, None)
        else:
            data["gear_pair"][name] = value
    return data


CASES = {
    "D1": "power_kw: 1.1, speed_rpm: 940, teeth: [22, 75], module_mm: 3, width_mm: 40, quality: 10, "
          "materials: [St60, GG-25], application_factor: 1.25",
    "D2": "torque_nm: 1800, speed_rpm: 290, teeth: [23, 92], module_mm: 8, width_mm: 160, helix_angle_deg: 22, "
          "profile_shift: [0.25, 0.1], quality: 9, materials: [34CrNiMo6V, GGG-60], "
          "application: {driver: tek silindirli motor, machine: orta darbeli}",
    "D3": "torque_nm: 60, speed_rpm: 500, teeth: [12, 25], module_mm: 4, width_mm: 30, quality: 7, "
          "materials: [16MnCr5, 16MnCr5], application_factor: 1.1",
    "D4": "torque_nm: 150, speed_rpm: 1200, teeth: [21, 60], module_mm: 3, width_mm: 40, center_distance_mm: 123, "
          "pinion_shift: 0.4, quality: 6, materials: [42CrMo4V nitrürlü, "
          "{root_strength_mpa: 420, contact_strength_mpa: 700, e_gpa: 173, poisson: 0.28}], application_factor: 1.5, "
          "tool: {dedendum: 1.2, tip_radius: 0.3}, safety: {root: 1.5, flank: 1.1}, factors: {kv: 1.15, kh_beta: 1.4, "
          "kf_alpha: 1.3, y_nt: [1.1, 1], z_bd: 1, z_w: [1, 1.1]}, lubrication: {roughness_rz_um: [3, 6]}",
    "D5": "torque_nm: 900, speed_rpm: 60, teeth: [20, 44], module_mm: 10, width_mm: 100, quality: 12, "
          "materials: [GG-25, GG-20], application_factor: 1, reversing: true",
    "D6": "power_kw: 30, speed_rpm: 2900, teeth: [25, 50], module_mm: auto, width_mm: 50, helix_angle_deg: 12, "
          "quality: 6, materials: [31CrMoV9V, 42CrMo4V nitrürlü], application_factor: 1.25, "
          "lubrication: {viscosity_40_mm2s: 100}",
    "D7": "torque_nm: 40, speed_rpm: 1500, teeth: [13, 40], module_mm: 2.5, width_mm: 20, profile_shift: [0.6, 0.2], "
          "quality: 8, materials: [17CrNiMo6, 34Cr4V karbonitrürlü], application_factor: 1.25, "
          "lubrication: {viscosity_40_mm2s: 68, roughness_rz_um: 8}",
    "D8": "power_kw: 200, speed_rpm: 4500, teeth: [45, 60], module_mm: 4, width_mm: 60, helix_angle_deg: 8, quality: 5, "
          "materials: [17CrNiMo6, 17CrNiMo6], application_factor: 1.35",
    "D9": "torque_nm: 80, speed_rpm: 900, teeth: [20, 60], module_mm: 3, width_mm: 30, profile_shift: [0, -0.6], "
          "quality: 8, materials: [42CrMo4V, Ck45N], application_factor: 1.25",
    "D10": "torque_nm: 30, speed_rpm: 600, teeth: [10, 14], module_mm: 3, width_mm: 25, profile_shift: [0.5, 0.5], "
           "quality: 7, materials: [16MnCr5, 16MnCr5], application_factor: 1, reversing: true, safety: {root: 1.5}",
    "D11": "torque_nm: 90, speed_rpm: 600, teeth: [18, 20], module_mm: 3.5, width_mm: 25, profile_shift: [0.2, -0.5], "
           "quality: 7, materials: [16MnCr5, Alevle sertleştirilmiş (dip yumuşak)], application_factor: 1",
    "D12": "torque_nm: 300, speed_rpm: 400, teeth: [16, 47], module_mm: 6, width_mm: 50, helix_angle_deg: 10, "
           "pressure_angle_deg: 25, tool: {tip_radius: 0.3}, profile_shift: [0.2, 0], quality: 11, "
           "materials: [Alevle sertleştirilmiş (dip sert), GS-60.1], application_factor: 1.25",
    "D13": "power_kw: 55, speed_rpm: 1480, teeth: [20, 40], module_mm: 2, width_mm: 60, quality: 9, "
           "materials: [GG-25, GG-25], application_factor: 1.5",
    "D14": "torque_nm: 5000000, speed_rpm: 10, teeth: [20, 40], module_mm: auto, width_ratio: 5, quality: 9, "
           "materials: [GG-25, GG-25], application_factor: 1.5",
    "D15": "torque_nm: 100, speed_rpm: 300, teeth: [18, 60], module_mm: 4, width_mm: 40, profile_shift: [-0.6, 0.6], "
           "quality: 8, materials: [34CrMo4V, 34CrMo4V], application_factor: 1",
    "D16": "power_kw: 30, speed_rpm: 1500, teeth: [19, 23], module_mm: 3, width_ratio: 5, helix_angle_deg: 20, "
           "center_distance_mm: 68, quality: 7, materials: [16MnCr5, 15CrNi6], application_factor: 1.25",
    "D17": "torque_nm: 40, speed_rpm: 350, teeth: [9, 31], module_mm: 3, width_mm: 15, center_distance_mm: 61, "
           "quality: 8, materials: [17CrNiMo6, 17CrNiMo6], application_factor: 1.5",
    "D18": "torque_nm: 40, speed_rpm: 350, teeth: [8, 12], module_mm: 3, width_mm: 20, center_distance_mm: 31.6, "
           "quality: 8, materials: [17CrNiMo6, 17CrNiMo6], application_factor: 1.5",
}


# Gövdenin hesap dalları, duz.yaml'da değişen alanlarla: ince, yetersiz (sR ≤ 0,5·h) ve diş dibine ulaşan delik
BODY_CASES = {
    "G1": {"bore_mm": [30, 45], "keyway": [True, False]},
    "G2": {"power_kw": 8, "bore_mm": [42, 45], "keyway": [True, False]},
    "G3": {"bore_mm": [52.5, 0]},
    "G4": {"bore_mm": [0, 40], "keyway": [False, True]},
}


def case(name):
    if name in BODY_CASES:
        return changed(example("duz"), **BODY_CASES[name])
    return example(name) if name in EXAMPLE_NAMES else gear(CASES[name])

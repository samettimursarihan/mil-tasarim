"""Kayış testlerinin ortak verisi: örnek dosyalar ve hesap dallarını deneyen tasarımlar, beklenen değerleriyle.

Beklenen değerler programdan bağımsız iki ayrı hesapla bulunmuştur; tutmayan testte beklenen değer değiştirilmez.
"""
import copy
from pathlib import Path

import yaml

from belt_sizing.design import design_belt
from belt_sizing.input_loader import parse_belt_input

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "kayis"
EXAMPLE_NAMES = ("v", "v_secili", "duz", "disli_kayis")


def example(name):
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def belt(text):
    """YAML akış biçimindeki belt_drive alanları → dosyanın tamamı."""
    return {"belt_drive": yaml.safe_load("{" + text + "}")}


def design(data):
    return design_belt(parse_belt_input(copy.deepcopy(data)))


def changed(data, **fields):
    """Alanları değiştirilmiş kopya; değeri ... olan alan silinir."""
    data = copy.deepcopy(data)
    for name, value in fields.items():
        if value is ...:
            data["belt_drive"].pop(name, None)
        else:
            data["belt_drive"][name] = value
    return data


EXAMPLE_VALUES = {
    "v": "C 1.3 | Ph 14.3 | T 72.4429 / 181.107 | d1 / d2 112 / 280 | a 382.872 | β1 / β2 154.653 / 205.347 | L 1400 | "
         "V 8.50324 | n1/n2 2.5 | n2 580 | C1 0.936407 | C3 0.96 | P1 3.23126 | gerekli z 4.92298 | z 5 | B 64 | "
         "kapasite 14.5237 | Ft 1681.71 | F1 / F2 2244.9 / 563.188 | Fs 26.7529 | F0 1430.8 | Fr / Fr0 2764.4 / 2791.87 | "
         "δ 7.67002 | k 2.13695 / 2.13695 | Lt 373.544 | fkol 83.2371 | fb 12.1475",
    "v_secili": "C 1.5 | Ph 45 | T 194.884 / 487.209 | d1 / d2 200 / 500 | a 836.74 | β1 / β2 159.346 / 200.654 | L 2800 | "
                "V 15.3938 | n1/n2 2.5 | n2 588 | C1 0.949293 | C3 0.96 | P1 13.8729 | gerekli z 3.55937 | z 4 | B 82 | "
                "kapasite 50.5708 | Ft 2923.25 | F1 / F2 3849.25 / 925.998 | Fs 184.836 | F0 2572.46 | "
                "Fr / Fr0 4727.03 / 5061.58 | δ 6.36495 | k 2.42557 / 2.42557 | Lt 823.185 | fkol 34.8819 | fb 10.9956",
    "duz": "C 1.1 | Ph 20.35 | T 182.126 / 518.703 | d1 / d2 250 / 710 | a 1300 | β1 / β2 159.619 / 200.381 | L 4148.76 | "
           "V 12.6973 | n1/n2 2.84805 | n2 340.584 | σe 1.96 | σs 0.145099 | gerekli b 168.773 | b 180 | σ1 2.24552 | "
           "σtop 4.35062 | ψ 0.00282664 | Vopt / Vlim 30.6715 / 53.1246 | kapasite 21.7038 | Ft 1602.71 | "
           "F1 / F2 2829.36 / 1226.65 | Fs 182.824 | F0 2210.83 | Fr / Fr0 4002.08 / 4351.9 | δ 4.06293 | "
           "k 2.74678 / 2.73902 | Lt 1279.49 | fkol 17.2545 | fb 6.12099",
    "disli_kayis": "C 1.68 | Ph 6.72 | T 26.3429 / 52.6858 | z1 / z2 18 / 36 | zb 60 | d1 / d2 72.7656 / 145.531 | a 206.334 | "
                   "β1 / β2 159.688 / 200.312 | L 762 | V 5.5245 | n1/n2 2 | n2 725 | ze 7 | kz / kw 1 / 0.629877 | b 50.8 | "
                   "zmin 18 | kapasite 7.26009 | Ft 1216.4 | F1 / F2 1216.4 / 0 | Fs 9.11534 | F0 617.315 | "
                   "Fr / Fr0 1216.4 / 1215.29 | δ 10.1561 | k 1.68 / 1.68 | Lt 203.101 | fkol 111.923 | fb 14.5",
}

# ad → (belt_drive alanları, beklenenler): karar, YETERSİZ'in yanında sağlanmayan koşullar, sonunda uyarı ve not kodları
CASES = {
    "F1": ("type: flat, power_kw: 3.7, speed_rpm: 750, small_diameter_mm: 200, large_diameter_mm: 300, "
           "center_distance_mm: 750, crossed: true, material: Kauçuk-pamuk, thickness_mm: 6, service_factor: 1",
           "d2 300, L 2369.53, a 750, β1 218.942, V 7.85398, σe 1.5, σs 0.074022, gerekli b 43.8855, b 50, σtop 3.70333, "
           "kapasite 4.21551, F1 638.792, F0 425.449, Fr 776.407, δ -11.6689, k 1.64808/1.64068, fb 6.62915, UYGUN, "
           "nonstandard_diameter"),
    "F2": ("type: flat, torque_nm: 90, speed_rpm: 1450, small_diameter_mm: 180, ratio: 2.8, material: "
           "{allowable_stress_mpa: 6, bending_modulus_mpa: 40, modulus_mpa: 600, density_kg_m3: 1150}, friction: 0.4, "
           "thickness_mm: 5, width_mm: 100, service_factor: 1.3",
           "d2 500, L 2465.97, a 680, β1 152.782, V 13.6659, σe 1.11111, σs 0.214771, gerekli b 84.8169, b 100, "
           "σtop 5.29032, kapasite 20.946, F1 1982.22, F0 1439.61, Fr 2607.64, δ 6.73645, k 2.60764/2.59634, fb 11.0836, "
           "UYGUN"),
    "F3": ("type: flat, power_kw: 25, speed_rpm: 2900, small_diameter_mm: 250, ratio: 1.6, material: Balata-kordon, "
           "thickness_mm: 4, service_factor: 1.2",
           "d2 400, L 2329.68, a 650, β1 166.748, V 37.9609, σe 0.48, σs 1.80129, gerekli b 96.0744, b 100, σtop 5.37365, "
           "kapasite 31.2258, F1 1236.94, F0 1562.32, Fr 1674.84, δ 3.12102, k 2.54314, fb 32.5889, YETERSİZ (frekans)"),
    "F4": ("type: flat, power_kw: 5.5, speed_rpm: 1450, small_diameter_mm: 80, ratio: 2, material: Kösele S, "
           "thickness_mm: 5, service_factor: 1.1",
           "d2 160, L 863.673, a 240, β1 160.812, V 6.07375, σe 5.625, σs 0.0368904, gerekli b yok, b 500, σtop 6.36194, "
           "kapasite 0, F1 1750.12, F0 1344.3, Fr 2474.7, δ 3.84658, k 2.73285/2.7285, fb 14.0649, "
           "YETERSİZ (gerilme, frekans)"),
    "F5": ("type: flat, power_kw: 15, speed_rpm: 1450, small_diameter_mm: 160, ratio: 2, center_distance_mm: 350, "
           "material: Kösele G, thickness_mm: 5, width_mm: 140, service_factor: 1.2",
           "d2 315, L 1463.36, a 350, β1 154.414, V 12.1475, σe 2.5, σs 0.140183, gerekli b 287.383, b 140, σtop 6.45789, "
           "kapasite 8.76879, F1 2672.4, F0 2029.63, Fr 3781.38, δ 4.97782, k 3.06228/3.04376, fb 16.6022, "
           "YETERSİZ (gerilme, frekans)"),
    "F6": ("type: flat, power_kw: 7.5, speed_rpm: 1450, small_diameter_mm: 160, ratio: 1.2, material: Balata-pamuk, "
           "thickness_mm: 4, service_factor: 1.2",
           "d2 200, L 1286.6, a 360, β1 173.631, V 12.1475, σe 1.25, σs 0.184452, gerekli b 92.4195, b 100, σtop 4.26762, "
           "kapasite 9.73821, F1 1133.27, F0 836.6, Fr 1523.84, δ 1.54782, k 2.46811/2.45505, fb 18.8831, UYGUN"),
    "V1": ("type: v, power_kw: 15, speed_rpm: 960, profile: SPA, small_diameter_mm: 125, ratio: 2, belts: 3, "
           "service_factor: 1.1",
           "kesit SPA, d 125/250, L 1400, a 400.59, β1 162.048, V 6.28319, C1 0.956472, C3 0.91, P1 3.58478, "
           "gerekli z 5.2882, z 3, kapasite 9.36046, F1 3431.96, F0 2133.5, Fr 4205.97, δ 5.59023, k 1.76179, fb 8.97598, "
           "YETERSİZ (adet)"),
    "V2": ("type: v, power_kw: 7.5, speed_rpm: 1440, profile: SPZ, small_diameter_mm: 100, large_diameter_mm: 236, "
           "belt_length_mm: 1337, service_factor: 1.2",
           "kesit SPZ, d 100/236, L 1337, a 398.795, β1 160.365, V 7.53982, C1 0.95202, C3 0.9516, P1 2.70607, "
           "gerekli z 3.67116, z 4, kapasite 9.80618, F1 1567.28, F0 987.272, Fr 1923.27, δ 6.07489, k 1.93348, fb 11.2787, "
           "UYGUN, nonstandard_diameter, nonstandard_length"),
    "V3": ("type: v, power_kw: 22, speed_rpm: 2950, profile: SPB, small_diameter_mm: 280, ratio: 1.5, service_factor: 1.2",
           "kesit SPB, d 280/400, L 2500, a 713.405, β1 170.351, V 43.2493, C1 0.977474, C3 0.94, P1 28.1151, "
           "gerekli z 1.02196, z 2, kapasite 51.6656, F1 780.603, F0 1204.89, Fr 948.812, δ 3.10167, k 1.86525, fb 34.5994, "
           "YETERSİZ (hız)"),
    "V4": ("type: v, power_kw: 4, speed_rpm: 2850, profile: SPZ, small_diameter_mm: 90, ratio: 1, service_factor: 1",
           "kesit SPZ, d 90/90, L 630, a 173.628, β1 180, V 13.4303, C1 1, C3 0.82, P1 3.51723, gerekli z 1.3869, z 2, "
           "kapasite 5.76826, F1 372.292, F0 250.071, Fr 446.751, δ 0, k 1.5, fb 42.6359, UYGUN"),
    "V5": ("type: v, power_kw: 5.5, speed_rpm: 1450, profile: SPA, small_diameter_mm: 90, large_diameter_mm: 560, "
           "center_distance_mm: 380, service_factor: 1.1",
           "kesit SPA, d 90/560, L 2000, a 422.222, β1 112.361, V 6.83296, C1 0.792286, C3 0.96, P1 2.58183, "
           "gerekli z 3.08088, z 4, kapasite 7.8549, F1 1396.93, F0 977.193, Fr 1660.34, δ 17.266, k 2.06274, fb 6.83296, "
           "UYGUN, center_distance, center_distance_shift, small_wrap"),
    "V6": ("type: v, power_kw: 90, speed_rpm: 740, ratio: 3, service: {driver: normal kalkış, machine: çok ağır, "
           "hours_per_day: 24}",
           "6 deneme, kesit SPC, d 400/1250, L 6300, a 1803.79, β1 152.744, V 15.4985, C1 0.931009, C3 1.02, P1 30.6023, "
           "gerekli z 4.64543, z 5, kapasite 145.304, F1 11695, F0 7792.52, Fr 14413.1, δ 8.18638, k 2.48201, fb 4.92017, "
           "UYGUN"),
    "V7": ("type: v, power_kw: 200, speed_rpm: 300, ratio: 4, service: {driver: ağır kalkış, machine: çok ağır, "
           "hours_per_day: 24}", "31 deneme, seçim yok, YETERSİZ"),
    "V8": ("type: v, power_kw: 18.5, speed_rpm: 1460, small_diameter_mm: 160, ratio: 2, max_belts: 3, service_factor: 1.2",
           "2 deneme, kesit SPB, d 160/315, L 1800, a 521.163, β1 162.896, V 12.2313, C1 0.958689, C3 0.88, P1 9.54052, "
           "gerekli z 2.75817, z 3, kapasite 24.1465, F1 2366.54, F0 1546.55, Fr 2898.21, δ 5.34358, k 1.91615, fb 13.5903, "
           "UYGUN"),
    "V9": ("type: v, power_kw: 3, speed_rpm: 8000, profile: SPZ, small_diameter_mm: 90, ratio: 1, center_distance_mm: 175, "
           "service_factor: 1",
           "kesit SPZ, d 90/90, L 630, a 173.628, β1 180, V 37.6991, C1 1, C3 0.82, P1 4.93429, gerekli z 0.741452, z 1, "
           "kapasite 4.04611, F1 99.4718, F0 164.854, Fr 119.366, δ 0, k 1.5, fb 119.68, YETERSİZ (frekans)"),
    "V10": ("type: v, torque_nm: 30, speed_rpm: 2000, profile: SPZ, ratio: 1.57, service_factor: 1.3",
            "3 deneme, kesit SPZ, d 80/125, L 710, a 192.678, β1 166.588, V 8.37758, C1 0.968148, C3 0.84, P1 2.36165, "
            "gerekli z 4.25291, z 5, kapasite 9.60299, F1 1258.85, F0 797.315, Fr 1536.36, δ 4.24993, k 2.04848, fb 23.5988, "
            "UYGUN"),
    "V11": ("type: v, power_kw: 5.5, speed_rpm: 1450, profile: SPZ, small_diameter_mm: 140, ratio: 1.2, "
            "center_distance_mm: 700, service_factor: 1.3",
            "kesit SPZ, d 140/160, L 1800, a 664.305, β1 178.275, V 10.6291, C1 0.996114, C3 1.01, P1 4.2914, "
            "gerekli z 1.65606, z 2, kapasite 8.63494, F1 844.136, F0 524.514, Fr 1015.52, δ 0.571326, k 1.96255, fb 11.8101, "
            "UYGUN, center_distance"),
    "T1": ("type: timing, power_kw: 0.75, speed_rpm: 1400, pitch: L, teeth: [20, 40], center_distance_mm: 250, "
           "width_mm: 25.4, service_factor: 1.3",
           "hatve L, z 20/40, zb 80, a 236.176, β1 165.249, V 4.445, ze 9, kz 1, b 25.4, kapasite 1.07828, F1 219.348, "
           "F0 111.551, Fr 219.348, δ 7.37567, k 1.3, fb 11.6667, UYGUN"),
    "T2": ("type: timing, power_kw: 0.55, speed_rpm: 1450, pitch: L, teeth: [14, 84], center_distance_mm: 170, "
           "service_factor: 1.4",
           "hatve L, z 14/84, zb 92, a 170.561, β1 103.052, V 3.22262, ze 4, kz 0.6, b 25.4, kapasite 0.469502, F1 238.936, "
           "F0 120.454, Fr 238.936, δ 38.4742, k 1.4, fb 7.35507, YETERSİZ (güç), center_distance, small_wrap"),
    "T3": ("type: timing, power_kw: 7.5, speed_rpm: 1450, pitch: H, teeth: [16, 32], service_factor: 1.5",
           "hatve H, z 16/32, zb 54, a 187.707, β1 160.158, V 4.91067, ze 7, kz 1, b 76.2, kapasite 10.2635, F1 2290.93, "
           "F0 1156.27, Fr 2290.93, δ 9.92106, k 1.5, fb 14.321, YETERSİZ (güç), few_teeth, wide_belt"),
    "T4": ("type: timing, power_kw: 15, speed_rpm: 150, pitch: H, teeth: [20, 40], service_factor: 1.5",
           "hatve H, z 20/40, zb 66, a 224.958, β1 159.295, V 0.635, ze 8, kz 1, b 76.2, kapasite 1.33393, F1 35433.1, "
           "F0 17716.7, Fr 35433.1, δ 10.3524, k 1.5, fb 1.51515, YETERSİZ (güç)"),
    "T5": ("type: timing, power_kw: 55, speed_rpm: 2900, pitch: XH, teeth: [30, 45], service_factor: 1.4",
           "hatve XH, z 30/45, zb 88, a 558.66, β1 169.1, V 32.2263, ze 14, kz 1, b 101.6, kapasite 80.8144, F1 2389.36, "
           "F0 2735.86, Fr 2389.36, δ 5.44984, k 1.4, fb 32.9545, YETERSİZ (hız)"),
    "T6": ("type: timing, power_kw: 1.5, speed_rpm: 950, teeth: [20, 30], service: {driver: ağır kalkış, machine: normal, "
           "hours_per_day: 8}",
           "hatve H, z 20/30, zb 54, a 183.033, β1 167.32, V 4.02167, ze 9, kz 1, b 38.1, kapasite 3.81921, F1 626.606, "
           "F0 316.926, Fr 626.606, δ 6.34022, k 1.68, fb 11.7284, UYGUN"),
    "T7": ("type: timing, power_kw: 0.2, speed_rpm: 2850, pitch: XL, teeth: [16, 40], belt_teeth: 83, service_factor: 1.4",
           "hatve XL, z 16/40, zb 83, a 138.337, β1 163.873, V 3.8608, ze 7, kz 1, b 9.5, kapasite 0.19243, F1 72.5238, "
           "F0 36.5898, Fr 72.5238, δ 8.06333, k 1.4, fb 18.3133, YETERSİZ (güç), nonstandard_length"),
    "T9": ("type: timing, power_kw: 45, speed_rpm: 720, ratio: 2.5, service: {driver: normal kalkış, machine: ağır, "
           "hours_per_day: 24}",
           "6 deneme, hatve XXH, z 40/100, zb 144, a 1133.97, β1 148.984, V 15.24, ze 16, kz 1, b 127, kapasite 88.7525, "
           "F1 5787.4, F0 3468.07, Fr 5787.4, δ 15.5078, k 1.96, fb 6.66667, UYGUN"),
    "T10": ("type: timing, power_kw: 11, speed_rpm: 2000, pitch: XXH, teeth: [22, 33], width_mm: 60, service_factor: 1.5",
            "hatve XXH, z 22/33, zb 64, a 576.757, β1 168.939, V 23.2833, ze 10, kz 1, b 60, kapasite 48.6176, F1 708.661, "
            "F0 987.707, Fr 708.661, δ 5.53046, k 1.5, fb 22.9167, UYGUN, nonstandard_width, speed_table"),
    "T11": ("type: timing, power_kw: 0.12, speed_rpm: 2000, pitch: XL, teeth: [14, 28], width_mm: 8.5, "
            "center_distance_mm: 120, service_factor: 1.2",
            "hatve XL, z 14/28, zb 70, a 123.943, β1 169.52, V 2.37067, ze 6, kz 1, b 8.5, kapasite 0.10451, F1 60.7424, "
            "F0 30.4818, Fr 60.7424, δ 5.23985, k 1.2, fb 13.3333, YETERSİZ (güç), nonstandard_width"),
    "T12": ("type: timing, power_kw: 22, speed_rpm: 2400, pitch: H, teeth: [20, 30], service_factor: 1.4",
            "hatve H, z 20/30, zb 54, a 183.033, β1 167.32, V 10.16, ze 9, kz 1, b 76.2, kapasite 20.8748, F1 3031.5, "
            "F0 1561.99, Fr 3031.5, δ 6.34022, k 1.4, fb 29.6296, YETERSİZ (güç)"),
}

# Hesaplanamayan tasarımlar: (kod, alanlar, iletide geçmesi gereken sınır)
ERRORS = [
    ("touching", "type: v, power_kw: 5, speed_rpm: 1450, profile: SPZ, small_diameter_mm: 100, large_diameter_mm: 200, "
                 "center_distance_mm: 150", "154,00 mm'den büyük"),
    ("touching", "type: flat, power_kw: 5, speed_rpm: 1450, small_diameter_mm: 100, large_diameter_mm: 200, "
                 "center_distance_mm: 150, material: Pamuk, thickness_mm: 4", "150,00 mm'den büyük"),
    ("touching", "type: timing, power_kw: 1, speed_rpm: 1450, pitch: L, teeth: [20, 40], belt_teeth: 48", "90,96 mm'den büyük"),
    ("no_length", "type: v, power_kw: 5, speed_rpm: 1450, profile: SPZ, small_diameter_mm: 500, large_diameter_mm: 1000",
     "3550,00 mm"),
    ("no_large_pulley", "type: v, power_kw: 5, speed_rpm: 1450, profile: SPZ, small_diameter_mm: 250, ratio: 3", "(630 mm)"),
    ("no_power", "type: v, power_kw: 1, speed_rpm: 12000, profile: SPZ, small_diameter_mm: 63, ratio: 1", "kW ≤ 0"),
    ("few_mesh", "type: timing, power_kw: 0.37, speed_rpm: 1450, pitch: L, teeth: [10, 130], center_distance_mm: 215",
     "yalnız 2 diş"),
]


def case(name):
    return example(name) if name in EXAMPLE_NAMES else belt(CASES[name][0])

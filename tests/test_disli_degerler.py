"""Dişli çiftinin bağımsız hesaplanmış beklenen değerleri."""
import math
import re

import pytest

from gear_sizing.geometry import involute_start
from gear_sizing.strength import tooth_form
from tests.disli_ornekleri import CASES, case, changed, design, gear

REL = 1e-5
RAD = math.radians


def approx(value, rel=REL):
    """Yazılan 0, tam sıfırdır (yuvarlama gürültüsü dışında)."""
    return pytest.approx(value, rel=rel, abs=1e-9 if value == 0 else 0)


# ------------------------------------------------------------------ A, B: diş dibi kesiti ve evolventin başı

@pytest.mark.parametrize("zn, x, expected", [
    (12, 0, (1.722, 1.93712, 0.593222, 1.4514, 3.46595, 1.45117)),
    (17, 0, (1.88305, 1.91416, 0.578155, 1.6285, 2.96239, 1.52354)),
    (20, 0, (1.94404, 1.90713, 0.569926, 1.70552, 2.80404, 1.55439)),
    (20, 0.5, (2.20426, 1.99711, 0.420611, 2.62031, 2.17515, 1.79988)),
    (30, -0.3, (1.92577, 1.86709, 0.651982, 1.47686, 2.92116, 1.49421)),
    (60, 0.2, (2.24604, 1.9063, 0.451809, 2.48561, 2.19243, 1.8047)),
    (150, 0, (2.28953, 1.90033, 0.439754, 2.6032, 2.15116, 1.84364)),
    (28.4823, 0.3, (2.17755, 1.93334, 0.459982, 2.367, 2.26857, 1.75487)),
])
def test_tooth_form(zn, x, expected):
    form = tooth_form(zn, x, 2 * (1 + x), RAD(20), 1.25, 0.375)
    assert (form.s_fn, form.h_fa, form.rho_f, form.q_s, form.y_fa, form.y_sa) == pytest.approx(expected, rel=REL)


@pytest.mark.parametrize("alpha, radius, y_fa, y_sa", [(20, 0, 3.1343, 1.71646), (25, 0.3, 2.40794, 1.66165)])
def test_tooth_form_of_other_tools(alpha, radius, y_fa, y_sa):
    form = tooth_form(20, 0, 2, RAD(alpha), 1.25, radius)
    assert (form.y_fa, form.y_sa) == pytest.approx((y_fa, y_sa), rel=REL)


@pytest.mark.parametrize("z, x, beta, start, limit", [
    (10, 0, 0, 0.509089, -1.22323), (12, 0, 0, 0.389744, -0.881208), (14, 0, 0, 0.251278, -0.539188),
    (16, 0, 0, 0.096216, -0.197168), (20, -0.4, 0, 0.320078, -0.682649), (11, 0.1, 18, 0.214742, -0.460172),
    (20, 0, 0, 0.486873, 0.486873), (14, 0, 25, 0.186256, 0.186256),
])
def test_involute_start(z, x, beta, start, limit):
    assert involute_start(z, x, RAD(beta), RAD(20), 1.25, 0.375) == pytest.approx((start, limit), rel=REL)


# ------------------------------------------------------------------ C: örnek dosyalar

DEGREES = {"alpha_wt", "beta_w", "alpha_wn"}
SCALE = {"torque": 1e-3}         # beklenen değer N·m, sonuç N·mm
C_NAMES = ("torque", "center_distance", "alpha_wt", "x", "tip_shortening", "d", "db", "dw", "da", "df", "tip_thickness",
           "x_min", "eps_alpha", "eps_beta", "speed", "ft", "ft_w", "fr", "fa", "fn", "beta_w", "alpha_wn", "line_load",
           "k_v", "k_f_beta", "k_h_alpha", "k_f_alpha", "y_fa", "y_sa", "y_eps", "y_beta", "sigma_f0", "sigma_f", "s_f",
           "z_h", "z_e", "z_eps", "z_beta", "z_bd", "z_l", "z_v", "z_r", "p_h0", "p_h", "s_h", "required_module")
C_VALUES = {
    "duz": """98.1092 | 121.5 | 20 | 0 / 0 | 0 | 60 / 183 | 56.3816 / 171.964 | 60 / 183 | 66 / 189 | 52.5 / 175.5
        | 2.08464 / 2.35955 | -0.16652 / -2.56456 | 1.67206 | 0 | 4.58673 | 3270.31 | 3270.31 | 1190.29 | 0 | 3480.19 | 0
        | 20 | 136.263 | 1.33131 | 1.19116 | 1.1 | 1.1 | 2.80404 / 2.28367 | 1.55439 / 1.73472 | 0.698549 | 1
        | 110.634 / 100.555 | 241.235 / 219.26 | 2.57011 / 2.8277 | 2.49457 | 189.812 | 0.880897 | 1 | 1.07867 / 1
        | 1 | 1 | 1 | 647.858 | 1057.1 / 980.001 | 1.22978 / 1.32653 | 2.21416 / 2.92734""",
    "helis": """218.838 | 160 | 21.1796 | 0.256243 / -0.112619 | 0.00175739 | 78.681 / 240.184 | 73.6274 / 224.757
        | 78.961 / 241.039 | 88.7169 / 247.269 | 70.7309 / 229.283 | 2.42542 / 3.21747 | -0.219565 / -2.72957 | 1.51813
        | 0.926827 | 3.95494 | 5562.67 | 5542.94 | 2147.7 | 1490.51 | 6128.49 | 15.051 | 20.5145 | 185.422 | 1.10613
        | 1.1972 | 1.1 | 1.1 | 2.40717 / 2.32908 | 1.69008 / 1.7008 | 0.714806 | 0.884147 | 79.4578 / 77.3679
        | 173.617 / 169.051 | 4.60784 / 3.66754 | 2.39116 | 189.812 | 0.81917 | 0.982815 | 1.00329 / 1 | 1.02
        | 0.976951 | 0.979121 | 527.727 | 799.72 / 797.094 | 1.70804 / 1.59126 | 2.47136 / 3.01647""",
    "modul": """200 | 198 | 20 | 0.3 / -0.3 | 0 | 72 / 324 | 67.6579 / 304.46 | 72 / 324 | 82.4 / 329.6 | 64.4 / 311.6
        | 2.19267 / 3.30191 | -0.0495425 / -3.73434 | 1.60255 | 0 | 2.75204 | 5555.56 | 5555.56 | 2022.06 | 0 | 5912.1 | 0
        | 20 | 127.924 | 1.21004 | 1.2178 | 1.1 | 1.1 | 2.41961 / 2.35811 | 1.68772 / 1.67372 | 0.718004 | 1
        | 53.583 / 51.7878 | 151.996 / 146.904 | 4.07906 / 4.22045 | 2.49457 | 189.812 | 0.893952 | 1 | 1.01994 / 1
        | 1 | 1 | 1 | 471.519 | 820.62 / 804.579 | 1.58417 / 1.61575 | 3.15416 / 3.32389""",
}


def compare(result, name, text):
    actual, expected = getattr(result, name), [float(v) for v in text.split("/")]
    actual = actual if isinstance(actual, tuple) else (actual,)
    assert len(actual) == len(expected)
    for a, e in zip(actual, expected):
        assert (math.degrees(a) if name in DEGREES else a * SCALE.get(name, 1)) == approx(e), name


@pytest.mark.parametrize("name", C_VALUES)
def test_examples(name):
    pair = design(case(name))
    values = C_VALUES[name].split("|")
    assert len(values) == len(C_NAMES)
    for field, text in zip(C_NAMES, values):
        compare(pair.result, field, text)
    assert pair.status == pair.result.status == "UYGUN"
    assert pair.result.notices == ()


def test_module_selection_steps():
    pair = design(case("modul"))
    assert (pair.result.module, pair.result.width) == (4, 76)
    assert pair.candidates[-1] is pair.result
    assert [(c.module, round(min(c.s_f), 4), round(min(c.s_h), 4)) for c in pair.candidates] == [
        (1, 0.0765, 0.2170), (1.25, 0.1504, 0.3042), (1.5, 0.2601, 0.4001), (2, 0.5965, 0.6058), (2.5, 1.1479, 0.8405),
        (3, 1.8989, 1.0809), (4, 4.0791, 1.5842)]
    assert [c.status for c in pair.candidates] == ["YETERSİZ"] * 6 + ["UYGUN"]


# ------------------------------------------------------------------ D: hesap dalları

SYMBOLS = {"b": "width", "x": "x", "αwt": "alpha_wt", "εα": "eps_alpha", "KV": "k_v", "KFβ": "k_f_beta",
           "KHα": "k_h_alpha", "KFα": "k_f_alpha", "YX": "y_x", "ZE": "z_e", "ZB/ZD": "z_bd", "ZL": "z_l", "ZV": "z_v",
           "ZR": "z_r", "SF": "s_f", "SH": "s_h", "gerekli modül": "required_module", "m": "module"}
D_VALUES = {
    "D1": "αwt 20, εα 1.69895, KV 1.68539, KFβ 1.20488, KHα 1.30375, KFα 1.44624, ZE 161.997, ZB/ZD 1.06855 / 1, "
          "SF 13.3564 / 3.8862, SH 1.6117 / 1.3478, gerekli modül 1.80062 / 2.67102, UYGUN, low_line_load",
    "D2": "αwt 22.2238, εα 1.46743, KV 1.19964, KFβ 1.21944, KHα 1.4, KFα 1.4, YX 0.982 / 0.982, ZE 181.36, "
          "SF 3.42011 / 3.37744, SH 1.02782 / 0.853609, gerekli modül 5.15063 / 11.2464, YETERSİZ",
    "D3": "αwt 20, εα 1.27328, KV 1.04576, KFβ 1.17414, KHα 1.2, KFα 1.2, ZB/ZD 1.19544 / 1, SF 4.35103 / 5.20552, "
          "SH 1.14408 / 1.36769, gerekli modül 2.26897 / 4.1955, YETERSİZ, undercut_1, low_line_load",
    "D4": "x 0.4 / 0.122354, αwt 21.839, εα 1.52232, KV 1.15, KFβ 1.32677, KHα 1, KFα 1.3, ZE 180.735, ZR 0.934929, "
          "SF 1.57341 / 1.15894, SH 0.752431 / 0.742785, gerekli modül 3.413 / 4.44274, YETERSİZ",
    "D5": "αwt 20, εα 1.64427, KV 1.23916, KFβ 1.19116, KHα 1.27349, KFα 1.41617, YX 0.925 / 0.925, ZE 143.658, "
          "ZB/ZD 1.06658 / 1, SF 1.75731 / 1.39152, SH 0.935392 / 0.831391, gerekli modül 11.9886 / 14.4336, YETERSİZ, "
          "low_line_load",
    "D6": "m 4, αwt 20.4103, εα 1.63229, KV 1.27392, KFβ 1.20208, KHα 1.69707, KFα 1.69707, ZB/ZD 1.00775 / 1, "
          "ZL 0.9354, ZV 1.02735, SF 6.73902 / 6.567, SH 2.0923 / 1.46844, gerekli modül 1.84689 / 3.26878, UYGUN, "
          "low_line_load",
    "D7": "αwt 23.8669, εα 1.30549, KV 1.11959, KFβ 1.1802, KHα 1.1, KFα 1.1, ZB/ZD 1.06532 / 1, ZL 0.932049, "
          "ZV 0.957997, ZR 0.886447, SF 2.23711 / 2.1065, SH 0.763714 / 0.688429, gerekli modül 2.03809 / 4.35775, "
          "YETERSİZ, thin_tip_1",
    "D8": "αwt 20.1808, εα 1.73515, KV 1.72226, KFβ 1.20963, KHα 1, KFα 1, ZB/ZD 1.00271 / 1, SF 4.39802 / 4.43521, "
          "SH 2.35641 / 2.36279, gerekli modül 2.25681 / 2.03699, UYGUN, kv_range",
    "D9": "αwt 17.2535, εα 1.74505, KV 1.26266, KFβ 1.19214, KHα 1.1, KFα 1.1, ZB/ZD 1.02876 / 1, "
          "SF 2.51901 / 1.91178, SH 0.612733 / 0.467332, gerekli modül 2.56724 / 7.70331, YETERSİZ, interference_1",
    "D10": "αwt 28.4412, εα 1.09301, KV 1.02581, KFβ 1.18558, KHα 1.2, KFα 1.2, ZB/ZD 1.21098 / 1.03235, "
           "SF 4.48092 / 4.60111, SH 1.05935 / 1.24264, gerekli modül 1.73573 / 3.39833, YETERSİZ, low_contact_ratio, "
           "pressure_angle, low_line_load, reversing_safety",
    "D11": "αwt 17.081, εα 1.41903, KV 1.07834, KFβ 1.17157, KHα 1, KFα 1, ZB/ZD 1.02839 / 1.08268, "
           "SF 4.65209 / 1.7346, SH 1.22697 / 0.89649, gerekli modül 3.14436 / 4.68494, YETERSİZ, undercut_2, "
           "nonstandard_module",
    "D12": "αwt 26.0697, εα 1.37455, KV 1.29531, KFβ 1.18084, KHα 1.40946, KFα 1.40946, YX 0.99 / 0.994, ZE 188.879, "
           "ZB/ZD 1.04524 / 1, SF 3.02815 / 2.07621, SH 1.16299 / 0.461929, gerekli modül 4.92696 / 15.5868, YETERSİZ, "
           "pressure_angle",
    "D13": "αwt 20, εα 1.63519, KV 1.11159, KFβ 1.22936, KHα 1.2, KFα 1.2, ZE 143.658, ZB/ZD 1.06234 / 1, "
           "SF 0.0979152 / 0.106074, SH 0.202232 / 0.214839, gerekli modül 7.56256 / 11.8676, YETERSİZ, wide_face",
    "D15": "αwt 20, εα 1.15459, KV 1.11204, KFβ 1.19116, KHα 1.2, KFα 1.2, ZB/ZD 1.50053 / 1, SF 2.78815 / 4.3886, "
           "SH 0.529628 / 0.794721, gerekli modül 2.83443 / 9.06297, YETERSİZ, undercut_1, notch_range_1, low_line_load",
    "D16": "b 48, x 0.201766 / 0.131688, αwt 23.1652, εα 1.36187, KV 1.11418, KFβ 1.21227, KHα 1.1, KFα 1.1, "
           "SF 3.03066 / 3.04357, SH 1.32885 / 1.32885, gerekli modül 2.31909 / 2.8028, UYGUN",
    "D17": "x 0.5 / -0.146819, αwt 22.4388, εα 1.30711, KV 1.00939, KFβ 1.16706, KHα 1.1, KFα 1.1, ZB/ZD 1.12647 / 1, "
           "SF 1.4478 / 1.41202, SH 0.618113 / 0.696285, gerekli modül 2.9872 / 5.82418, YETERSİZ, thin_tip_1",
    "D18": "x 0.312547 / 0.312547, αwt 26.86, εα 1.13044, KV 1.00741, KFβ 1.16906, KHα 1.1, KFα 1.1, "
           "ZB/ZD 1.40755 / 1.05058, SF 1.38185 / 1.52313, SH 0.47974 / 0.642747, gerekli modül 3.01964 / 7.50406, "
           "YETERSİZ, undercut_1, pressure_angle",
}


@pytest.mark.parametrize("name", D_VALUES)
def test_branches(name):
    pair, codes, status = design(case(name)), [], None
    for item in D_VALUES[name].split(", "):
        if item in ("UYGUN", "YETERSİZ"):
            status = item
        elif match := re.fullmatch(r"(.+?) (-?[\d.]+(?: / -?[\d.]+)?)", item):
            compare(pair.result, SYMBOLS[match[1]], match[2])
        else:
            codes.append(item)
    assert pair.status == pair.result.status == status
    assert sorted(n.code for n in pair.result.notices) == sorted(codes)
    assert set(D_VALUES) | {"D14"} == set(CASES)


def test_number_of_tried_modules():
    assert len(design(case("D6")).candidates) == 7
    nothing = design(case("D14"))
    assert nothing.result is None and nothing.status == "YETERSİZ" and len(nothing.candidates) == 18


# ------------------------------------------------------------------ E: yayımlanmış örnekler

BASE = "torque_nm: 100, speed_rpm: 1000, width_mm: 30, quality: 7, materials: [16MnCr5, 16MnCr5], application_factor: 1"


@pytest.mark.parametrize("text, expected", [
    ("module_mm: 3, teeth: [12, 24], profile_shift: [0.6, 0.36]",
     {"alpha_wt": 26.0886, "center_distance": 56.4999, "dw": (37.667, 75.333), "da": (44.840, 79.400),
      "df": (32.100, 66.660)}),
    ("module_mm: 3, teeth: [12, 60], helix_angle_deg: 30, center_distance_mm: 125, pinion_shift: 0.09809",
     {"alpha_wt": 23.1126, "x": (0.09809, 0), "d": (41.569, 207.846), "db": (38.322, 191.611), "dw": (41.667, 208.333),
      "da": (48.153, 213.842), "df": (34.657, 200.346)}),
])
def test_khk_reference(text, expected):
    """KHK Gear Technical Reference'taki sayısal örnekler."""
    result = design(gear(f"{BASE}, {text}")).result
    for name, value in expected.items():
        actual = getattr(result, name)
        assert (math.degrees(actual) if name in DEGREES else actual) == pytest.approx(value, abs=1e-3), name


def test_khk_tip_thickness():
    result = design(gear(f"{BASE}, module_mm: 2, teeth: [16, 40], profile_shift: [0.3, -0.3]")).result
    assert result.tip_thickness[0] == pytest.approx(1.03762, abs=1e-5)


@pytest.mark.parametrize("text, expected", [
    ("module_mm: 4, teeth: [24, 48], torque_nm: 215.86", {"ft": 4497}),
    ("module_mm: 3, teeth: [18, 36], torque_nm: 20", {"ft": 740.7, "fn": 788}),
    ("module_mm: 4, teeth: [19, 51], torque_nm: 253.24", {"ft": 6664, "fr": 2425}),
    ("module_mm: 4, teeth: [44, 60], torque_nm: 640", {"ft": 7273, "fr": 2647}),
    ("module_mm: 4, teeth: [20, 30], helix_angle_deg: 15, torque_nm: 97.4",
     {"center_distance": 103.53, "ft": 2352, "fr": 886, "fa": 630}),
    ("module_mm: 4, teeth: [30, 45], helix_angle_deg: 20, torque_nm: 716.2",
     {"d": (127.70, None), "ft": 11220, "fr": 4345, "fa": 4084}),
    ("module_mm: 7.5, teeth: [20, 50], helix_angle_deg: 20",
     {"d": (159.63, 399.07), "da": (174.63, 414.07), "df": (140.88, 380.32)}),
])
def test_gediktas(text, expected):
    """Gediktaş, Makina Elemanları Problemleri: 9.4, 9.5, 9.6, 9.14, 9.10, 9.11, 9.12."""
    data = gear(BASE)
    result = design(changed(data, **gear(text)["gear_pair"])).result
    for name, value in expected.items():
        actual = getattr(result, name)
        if isinstance(value, tuple):
            for a, v in zip(actual, value):
                assert v is None or a == pytest.approx(v, rel=1e-3), name
        else:
            assert actual == pytest.approx(value, rel=1e-3), name

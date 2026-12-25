"""Dişli çiftinde yapılamaz tasarımlar, uyarı ve notlar, karar, elle verilen faktörler."""
import math

import pytest

from gear_sizing.design import factor_sources, tip_limit
from gear_sizing.input_loader import parse_gear_input
from gear_sizing.strength import size_factor, tooth_form
from gear_sizing.tables import MODULE_SERIES
from shaft_sizing.input_loader import DesignError
from tests.disli_ornekleri import case, changed, design, example, gear

DUZ, HELIS, MODUL = (example(name) for name in ("duz", "helis", "modul"))


def result(data=DUZ, **fields):
    return design(changed(data, **fields)).result


def codes(data=DUZ, **fields):
    return {n.code for n in result(data, **fields).notices}


# ------------------------------------------------------------------ yapılamayan çiftler

@pytest.mark.parametrize("fields, messages", [
    ({"teeth": [8, 8], "profile_shift": [-1, -1]}, ["x1 + x2 = -2,000", "çok küçük", "büyütün"]),
    ({"center_distance_mm": 114}, ["a = 114 mm", "çok küçük", "a_d = 121,500 mm", "büyütün"]),
    ({"center_distance_mm": 130}, ["a = 130 mm", "x2 = 2,269", "−1…1,5 dışında", "a_d = 121,500 mm"]),
    ({"teeth": [20, 20], "center_distance_mm": 70}, ["x1 = 2,378", "−1…1,5 dışında", "a_d = 60,000 mm"]),
    ({"center_distance_mm": 121.5, "pinion_shift": 1.2}, ["x2 = -1,200", "a_d = 121,500 mm"]),
    ({"teeth": [9, 97], "profile_shift": [-1, -1]}, ["Pinyon: diş başı dairesi", "temel dairenin", "büyütün"]),
    ({"teeth": [8, 61], "profile_shift": [1, 0]}, ["Pinyon: diş başı sivri", "sa = -", "küçültün"]),
    ({"teeth": [8, 8]}, ["kesintisiz kavramıyor", "εα = 0,", "< 1", "büyütün"]),
    ({"teeth": [10, 14], "profile_shift": [0.5, 0.7], "helix_angle_deg": 25, "width_mm": 60},
     ["εα = 0,968 < 1", "εβ = 2,690 kavramayı sürdürse de", "εα ≥ 1 ister"]),
])
def test_impossible_pairs(fields, messages):
    with pytest.raises(DesignError) as error:
        design(changed(DUZ, **fields))
    for message in messages:
        assert message in str(error.value)


def test_impossible_pair_with_automatic_module():
    with pytest.raises(DesignError, match="kesintisiz kavramıyor"):
        design(changed(DUZ, teeth=[8, 8], module_mm="auto"))


def test_tooth_cut_off_at_the_root():
    with pytest.raises(DesignError, match="kopuyor"):
        tooth_form(9, -0.99, 0, math.radians(15.6), 1.476, 0.048)


# ------------------------------------------------------------------ uyarı ve notlar

X_MIN_14 = 1.25 - 0.375 * (1 - math.sin(math.radians(20))) - 7 * math.sin(math.radians(20)) ** 2
CONTACT = {"torque_nm": 30, "power_kw": None, "teeth": [10, 14]}
FAST = {"teeth": [50, 80], "module_mm": 2}
SOFT = {"materials": ["St70", "St70"]}


@pytest.mark.parametrize("code, shown, hidden", [
    ("undercut_1", {"teeth": [14, 40], "profile_shift": [X_MIN_14 - 0.021, 0]},
     {"teeth": [14, 40], "profile_shift": [X_MIN_14 - 0.019, 0]}),
    ("undercut_2", {"teeth": [14, 14], "profile_shift": [0.4, X_MIN_14 - 0.021]},
     {"teeth": [14, 14], "profile_shift": [0.4, X_MIN_14 - 0.019]}),
    ("interference_1", {"profile_shift": [0, -0.6]}, {"profile_shift": [0, 0]}),
    ("interference_2", {"teeth": [195, 488], "profile_shift": [-1, 0.63], "tool": {"dedendum": 1.22, "tip_radius": 0.399}},
     {"teeth": [195, 488], "profile_shift": [-1, 0.63]}),
    ("thin_tip_1", {"teeth": [13, 40], "profile_shift": [0.6, 0.2]},
     {"teeth": [13, 40], "profile_shift": [0.6, 0.2], **SOFT}),
    ("thin_tip_1", {"teeth": [13, 40], "profile_shift": [0.75, 0], **SOFT},
     {"teeth": [13, 40], "profile_shift": [0.65, 0], **SOFT}),
    ("thin_tip_2", {"teeth": [13, 13], "profile_shift": [0, 0.6]}, {"teeth": [13, 13], "profile_shift": [0, 0.4]}),
    ("notch_range_1", {"teeth": [18, 60], "profile_shift": [-0.6, 0.6]}, {"teeth": [18, 60], "profile_shift": [-0.1, 0.1]}),
    ("notch_range_2", {"teeth": [20, 20], "profile_shift": [0.6, -0.6]}, {"teeth": [20, 20], "profile_shift": [0.1, -0.1]}),
    ("low_contact_ratio", {**CONTACT, "profile_shift": [0.5, 0.5]}, {**CONTACT, "profile_shift": [0.4, 0.4]}),
    ("low_contact_ratio", {**CONTACT, "profile_shift": [0.5, 0.5]},
     {**CONTACT, "profile_shift": [0.5, 0.5], "helix_angle_deg": 15}),
    ("kv_range", {**FAST, "speed_rpm": 1500}, {**FAST, "speed_rpm": 800}),
    ("kv_range", {**FAST, "speed_rpm": 1500}, {**FAST, "speed_rpm": 1500, "teeth": [49, 80]}),
    ("kv_range", {"speed_rpm": 20000}, {"speed_rpm": 14000}),
    ("kv_range", {"speed_rpm": 20000}, {"speed_rpm": 20000, "factors": {"kv": 1.3}}),
    ("wide_face", {"width_mm": 76}, {"width_mm": 75}),
    ("pressure_angle", {"profile_shift": [0.7, 1.2]}, {"profile_shift": [0.7, 0.4]}),
    ("pressure_angle", {"pressure_angle_deg": 15, "profile_shift": [0, -0.1]}, {"pressure_angle_deg": 15}),
    ("low_line_load", {"power_kw": 10}, {"power_kw": 12}),
    ("nonstandard_module", {"module_mm": 3.5}, {"module_mm": 3}),
    ("reversing_safety", {"reversing": True, "safety": {"root": 1.99}}, {"reversing": True, "safety": {"root": 2}}),
    ("reversing_safety", {"reversing": True, "safety": {"root": 1.4}}, {"reversing": True}),
    ("reversing_safety", {"reversing": True, "safety": {"root": 1.4}}, {"safety": {"root": 1.4}}),
])
def test_notices(code, shown, hidden):
    assert code in codes(**shown)
    assert code not in codes(**hidden)


def test_x_min_used_above():
    assert result(teeth=[14, 40]).x_min[0] == pytest.approx(X_MIN_14)


@pytest.mark.parametrize("quality, limit", [(4, 19), (6, 19), (7, 11), (8, 8), (9, 8), (10, 4.5), (12, 4.5)])
def test_wide_face_limit_depends_on_the_quality(quality, limit):
    below, above = math.floor(limit * math.pi * 3), math.ceil(limit * math.pi * 3)
    assert "wide_face" not in codes(quality=quality, width_mm=below)
    assert "wide_face" in codes(quality=quality, width_mm=above)


def test_wide_face_uses_the_given_ratio():
    """b yukarı yuvarlanınca ψ sınırı aşar; girilen oran tam sınırdaysa uyarı yok."""
    r = result(width_mm=None, width_ratio=8)
    assert r.width / (math.pi * r.module) > 8 and "wide_face" not in {n.code for n in r.notices}
    assert "wide_face" in codes(width_mm=None, width_ratio=8.01)


def test_kinds_and_texts():
    notices = {n.code: n for n in (*result(**CONTACT, profile_shift=[0.5, 0.5], module_mm=3.5).notices,
                                   *design(case("D3")).result.notices)}
    assert {c: n.kind for c, n in notices.items()} == {
        "low_contact_ratio": "UYARI", "pressure_angle": "UYARI", "undercut_1": "UYARI", "low_line_load": "NOT",
        "nonstandard_module": "NOT"}
    text = notices["undercut_1"].text
    assert text.startswith("Pinyon: ") and "kesilen kısım düşülerek hesaplandı" in text
    assert "KV, KHα, KFα" in notices["low_line_load"].text


def test_low_line_load_text_lists_the_computed_factors():
    def text(factors):
        return next(n.text for n in result(power_kw=5, factors=factors).notices if n.code == "low_line_load")
    assert "KV, KFα düşük yük kuralıyla alındı" in text({"kh_alpha": 1.1})
    assert "elle girildi" in text({"kv": 1.1, "kh_alpha": 1.1, "kf_alpha": 1.1})


def test_notices_do_not_change_the_decision():
    pair = design(case("D8"))
    assert pair.result.notices and pair.status == "UYGUN"


# ------------------------------------------------------------------ karar ve modül seçimi

def test_failures_name_the_gear_and_the_check():
    assert design(case("D3")).result.failures == ("pinyon yüzeyi: SH = 1,14 < 1,20",)
    assert design(case("D4")).result.failures == (
        "çark diş dibi: SF = 1,16 < 1,50", "pinyon yüzeyi: SH = 0,75 < 1,10", "çark yüzeyi: SH = 0,74 < 1,10")
    assert result().failures == ()


def test_failure_text_shows_the_difference_when_rounding_hides_it():
    s_h = min(result().s_h)
    assert result(safety={"flank": s_h * (1 - 1e-12)}).status == "UYGUN"
    text, = result(safety={"flank": s_h * 1.00001}).failures
    left, right = text.split(" = ")[1].split(" < ")
    assert left != right


def test_selection_needs_both_checks():
    """2,5 mm dibe yetiyor ama yüzeye yetmiyor: seçilen, ikisine de yeten ilk modül."""
    pair = design(changed(MODUL, safety={"root": 1.1}))
    enough_at_root = [c.module for c in pair.candidates if min(c.s_f) >= 1.1]
    assert enough_at_root == [2.5, 3, 4] and pair.result.module == 4
    weak_root = design(changed(MODUL, safety={"root": 4.5}))
    assert min(weak_root.candidates[-2].s_h) >= 1.2 and weak_root.result.module == 5


def test_every_candidate_is_a_full_calculation():
    pair = design(MODUL)
    for candidate in pair.candidates:
        assert candidate == result(MODUL, module_mm=candidate.module)
    assert len({c.k_v for c in pair.candidates}) == len(pair.candidates)


def test_automatic_module_stays_in_the_series():
    pair = design(case("D14"))
    assert tuple(c.module for c in pair.candidates) == MODULE_SERIES


@pytest.mark.parametrize("ratio, module, width", [(6, 4, 76), (5, 3, 48), (10 / math.pi, 3, 30), (0.1, 1, 1)])
def test_width_from_the_ratio_is_rounded_up(ratio, module, width):
    data = gear("torque_nm: 1, speed_rpm: 100, teeth: [20, 40], quality: 8, materials: [St37, St37], application_factor: 1")
    assert result(data, module_mm=module, width_ratio=ratio).width == width


# ------------------------------------------------------------------ faktörler

def test_size_factor():
    assert [size_factor(5, k) for k in ("normal", "hard", "cast")] == [1, 1, 1]
    assert [size_factor(20, k) for k in ("normal", "hard", "cast")] == pytest.approx([0.91, 0.85, 0.775])
    assert [size_factor(50, k) for k in ("normal", "hard", "cast")] == [0.85, 0.80, 0.70]


@pytest.mark.parametrize("name, field, changes", [
    ("kv", "k_v", "s_f s_h"), ("kh_beta", "k_h_beta", "s_f s_h"), ("kf_beta", "k_f_beta", "s_f"),
    ("kh_alpha", "k_h_alpha", "s_h"), ("kf_alpha", "k_f_alpha", "s_f"), ("z_l", "z_l", "s_h"), ("z_v", "z_v", "s_h"),
    ("z_r", "z_r", "s_h"),
])
def test_given_number_replaces_the_computed_factor(name, field, changes):
    before, after = result(HELIS), result(HELIS, factors={name: 1.7})
    assert getattr(after, field) == 1.7
    for safety in ("s_f", "s_h"):
        assert (getattr(before, safety) != getattr(after, safety)) == (safety in changes)
    assert factor_sources(parse_gear_input(changed(HELIS, factors={name: 1.7})), after)[field] == "girildi"


@pytest.mark.parametrize("name", ["y_nt", "y_delta_rel", "y_r_rel", "y_x", "z_nt", "z_w", "z_x", "z_bd"])
def test_given_pair_changes_only_its_own_safety(name):
    before, after = result(HELIS), result(HELIS, factors={name: [2, 0.5]})
    assert getattr(after, name) == (2, 0.5)
    own, other = ("s_f", "s_h") if name.startswith("y") else ("s_h", "s_f")
    assert getattr(before, other) == getattr(after, other)
    old = getattr(before, name)
    ratios = [a / b for a, b in zip(getattr(after, own), getattr(before, own))]
    expected = [new / o for new, o in zip((2, 0.5), old)]
    assert ratios == pytest.approx([1 / e for e in expected] if name == "z_bd" else expected)


def test_sources():
    def sources(data):
        inp = parse_gear_input(data)
        return factor_sources(inp, design(data).result)
    plain_pair, low = sources(DUZ), sources(changed(DUZ, power_kw=5))
    assert (plain_pair["k_a"], plain_pair["k_v"], plain_pair["k_h_beta"]) == ("tablodan", "hesaplandı", "varsayılan")
    assert (plain_pair["k_h_alpha"], low["k_h_alpha"]) == ("tablodan", "hesaplandı")
    assert (plain_pair["z_l"], plain_pair["z_r"]) == ("varsayılan", "varsayılan")
    helical = sources(HELIS)
    assert (helical["k_a"], helical["z_l"], helical["z_v"], helical["z_r"]) == ("girildi", *["hesaplandı"] * 3)


def test_overlap_of_one_and_more():
    """εβ ≥ 1: KV bütünüyle helis değeri, Zε = √(1/εα), ZB = ZD = 1, Yβ'da εβ 1 alınır."""
    r = result(HELIS, width_mm=80)
    assert r.eps_beta > 1.5
    assert r.k_v == pytest.approx(r.k_v_helical) and r.k_v < r.k_v_spur
    assert r.z_eps == pytest.approx(math.sqrt(1 / r.eps_alpha))
    assert r.z_bd == (1, 1) and r.y_beta == pytest.approx(1 - 15 / 120)


def test_strength_of_the_lubrication_factors_is_clipped():
    def factors(strength):
        material = {"root_strength_mpa": 500, "contact_strength_mpa": strength}
        r = result(materials=[material, material], lubrication={"viscosity_40_mm2s": 100, "roughness_rz_um": 6})
        return r.z_l, r.z_v, r.z_r
    assert factors(300) == factors(850) and factors(1200) == factors(1500)
    assert factors(850) != factors(1000) != factors(1200)


def test_speed_up_drive_uses_the_pinion():
    """Hız yükselten çiftte de pinyonun devri ve torku girilir; sonuç aynıdır."""
    r = result()
    assert r.speed_rpm == pytest.approx((1460, 1460 / 3.05)) and r.torque_wheel == pytest.approx(r.torque * 3.05)
    assert result(power_kw=None, torque_nm=r.torque / 1e3).s_f == pytest.approx(r.s_f)


def test_tip_limit():
    first, second = parse_gear_input(changed(DUZ, materials=["16MnCr5", "St37"])).materials
    assert (tip_limit(first), tip_limit(second)) == (0.4, 0.25)

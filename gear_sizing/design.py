"""Karar: verilen modülün denetimi ya da modül seçimi, gerekli modül, uyarı ve notlar."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import fields

from shaft_sizing.report import fmt

from .body import MIN_RIM, RIM_FAIL, RIM_THIN, RIM_TOL, THIN_RIM, bore_reach, gear_mass
from .formatting import plain
from .geometry import pair_geometry
from .models import (
    GEAR_NAMES,
    NOTE,
    STATUS_FAIL,
    STATUS_OK,
    WARNING,
    FlankStress,
    Forces,
    GearDesign,
    GearMaterial,
    GearPairInput,
    GearPairResult,
    Geometry,
    LoadFactors,
    Notice,
    Pair,
    RootStress,
)
from .profile import gear_area
from .strength import MIN_LINE_LOAD, flank_stress, load_factors, low_load_rule, pair_forces, root_stress
from .tables import MODULE_SERIES, width_ratio_limit

UNDERCUT_TOL = 0.02              # x, x_min'in bu kadar altına inebilir
THIN_TIP_HARDENED, THIN_TIP = 0.4, 0.25          # en küçük diş başı kalınlığı [mn'in katı]
NOTCH_RANGE = (1.0, 8.0)         # YSa formülünün geçerli olduğu qs
MIN_TOTAL_CONTACT = 1.1          # εα + εβ
MAX_PROFILE_CONTACT = 2.0        # εαn; üstünde aynı anda üç diş çifti kavrar
NORMAL_ANGLE_RANGE = (15.0, 25.0)    # αwn [°]
SAFE_REVERSING_ROOT = 2.0
TOL = 1e-9


def _enough_digits(value: float, limit: float) -> int:
    """İki sayının ayrı göründüğü en az basamak (en az 2)."""
    digits = 2
    while fmt(value, digits) == fmt(limit, digits) and digits < 12:
        digits += 1
    return digits


def _shortfall(value: float, limit: float) -> str:
    """'0,87 < 1,20'; iki sayı yuvarlanınca aynı görünüyorsa basamak artar."""
    digits = _enough_digits(value, limit)
    return f"{fmt(value, digits)} < {fmt(limit, digits)}"


def tip_limit(material: GearMaterial) -> float:
    """En küçük diş başı kalınlığı [mn'in katı]"""
    return THIN_TIP_HARDENED if material.hardened else THIN_TIP


def corner_text(inp: GearPairInput, root_diameter: float, i: int) -> str:
    """'23,14 mm ≥ 23,12 mm': feder yuvasının köşesi ve diş dibi dairesinin yarıçapı."""
    reach, limit = bore_reach(inp.bore[i], True), root_diameter / 2
    digits = _enough_digits(reach, limit) if reach - limit > TOL * limit else 2
    return f"{fmt(reach, digits)} mm ≥ {fmt(limit, digits)} mm"


def _rim_failure(inp: GearPairInput, geo: Geometry, root: RootStress, i: int) -> str:
    """Gövde neden yetersiz: sR ≤ 0,5·h ya da sR yeterken yuvanın köşesi diş dibinde."""
    name, rim, limit = GEAR_NAMES[i], root.rim[i], MIN_RIM * geo.tooth_height
    if rim <= limit + RIM_TOL * geo.tooth_height:
        digits = _enough_digits(rim, limit) if abs(rim - limit) > TOL * geo.tooth_height else 2
        reason = f"sR = {fmt(rim, digits)} mm ≤ {plain(MIN_RIM)}·h = {fmt(limit, digits)} mm"
    else:
        reason = f"feder yuvasının köşesi diş dibine ulaşıyor ({corner_text(inp, geo.df[i], i)})"
    whole = {"pinyon": "pinyonu", "çark": "çarkı"}[name]
    return f"{name} gövdesi: {reason}; deliği küçültün, modülü büyütün ya da {whole} mille tek parça yapın"


def _failures(inp: GearPairInput, geo: Geometry, root: RootStress, flank: FlankStress) -> tuple[str, ...]:
    """Sağlanmayan koşullar: 'çark yüzeyi: SH = 0,87 < 1,20'."""
    result = [f"{name} diş dibi: SF = {_shortfall(s, inp.root_safety)}"
              for name, s in zip(GEAR_NAMES, root.s_f) if s < inp.root_safety]
    result += [f"{name} yüzeyi: SH = {_shortfall(s, inp.flank_safety)}"
               for name, s in zip(GEAR_NAMES, flank.s_h) if s < inp.flank_safety]
    result += [_rim_failure(inp, geo, root, i) for i in (0, 1) if root.rim_state[i] == RIM_FAIL]
    return tuple(result)


def required_module_exponents(inp: GearPairInput) -> Pair:
    """Modül formülünün üsleri (dip, yüzey): genişlik modülle büyüyorsa 1/3 ve 2/3, sabitse 1/2 ve 1."""
    return (1 / 2, 1.0) if inp.width_ratio is None else (1 / 3, 2 / 3)


def _required_module(inp: GearPairInput, module: float, root: RootStress, flank: FlankStress) -> Pair:
    by_root, by_flank = required_module_exponents(inp)
    return (module * (inp.root_safety / min(root.s_f)) ** by_root,
            module * (inp.flank_safety / min(flank.s_h)) ** by_flank)


def _gear_notices(inp: GearPairInput, geo: Geometry, root: RootStress) -> Iterator[Notice]:
    mn = geo.module
    for i, name in enumerate(GEAR_NAMES):
        other, title, x = 1 - i, name.capitalize(), geo.x[i]
        if x < geo.x_min[i] - UNDERCUT_TOL:
            yield Notice(WARNING, f"undercut_{i + 1}",
                         f"{title}: diş alttan kesiliyor, x = {fmt(x, 3)} < x_min = {fmt(geo.x_min[i], 3)}. Kavrama, "
                         "kesilen kısım düşülerek hesaplandı. x'i ya da diş sayısını büyütün.")
        reach, needed = geo.line_length - geo.tip_reach[other], mn * geo.tool_limit[i]
        if reach < needed - TOL * mn:
            yield Notice(WARNING, f"interference_{i + 1}",
                         f"{title}: öteki dişlinin başı, bu dişi açan takımdan daha derine iniyor (girişim); kavrama "
                         f"doğrusunda {fmt(reach, 3)} mm < {fmt(needed, 3)} mm. Çoğu zaman x1 + x2'yi büyütmek gerekir.")
        hardened = inp.materials[i].hardened
        limit = tip_limit(inp.materials[i]) * mn
        if geo.tip_thickness[i] < limit:
            yield Notice(WARNING, f"thin_tip_{i + 1}",
                         f"{title}: diş başı ince, sa = {fmt(geo.tip_thickness[i], 3)} mm < "
                         f"{plain(tip_limit(inp.materials[i]))}·mn = {fmt(limit, 3)} mm ({'sertleştirilmiş' if hardened else 'sertleştirilmemiş'}"
                         " diş). x'i küçültün.")
        q_s = root.tooth[i].q_s
        if not NOTCH_RANGE[0] <= q_s <= NOTCH_RANGE[1]:
            yield Notice(WARNING, f"notch_range_{i + 1}",
                         f"{title}: çentik parametresi qs = {fmt(q_s, 3)}, YSa formülünün geçerli olduğu 1…8 aralığının "
                         "dışında.")
        if root.rim_state[i] == RIM_THIN:
            rim = root.rim[i]
            limit = THIN_RIM * geo.tooth_height
            digits = _enough_digits(rim, limit)
            yield Notice(NOTE, f"thin_rim_{i + 1}",
                         f"{title}: gövde ince, delik ile diş dibi arası sR = {fmt(rim, digits)} mm < {plain(THIN_RIM)}·h = "
                         f"{fmt(limit, digits)} mm; diş dibi gerilmesi YB = {fmt(root.y_b[i], 3)} ile çarpıldı. Milin göbeği "
                         "desteklemesi hesaba katılmadı, sonuç güvenli taraftadır.")


def _pair_notices(inp: GearPairInput, geo: Geometry, forces: Forces, k: LoadFactors, psi: float) -> Iterator[Notice]:
    if (total := geo.eps_alpha + geo.eps_beta) < MIN_TOTAL_CONTACT:
        yield Notice(WARNING, "low_contact_ratio", f"Toplam kavrama oranı εα + εβ = {fmt(total, 3)} < 1,1; dişler "
                                                   "kesintisiz kavramaya çok yakın.")
    if geo.eps_alpha_n > MAX_PROFILE_CONTACT:
        yield Notice(WARNING, "high_contact_ratio", f"Profil kavrama oranı εαn = {fmt(geo.eps_alpha_n, 3)} > 2. Yε, ZB ve ZD "
                                                    "formülleri aynı anda en çok iki diş çiftinin kavradığını kabul eder; "
                                                    "sonuç yaklaşıktır.")
    if inp.factors.kv is None and (k.xv >= 10 or inp.teeth[0] >= 50 and k.xv >= 3):
        limit = "xv < 10" + (" ve z1 ≥ 50 iken xv < 3" if inp.teeth[0] >= 50 else "")
        yield Notice(WARNING, "kv_range", f"KV formülü bu hızda geçerli değil: xv = {fmt(k.xv, 2)} (sınır: {limit}). KV'yi "
                                          "ölçümden ya da ayrıntılı hesaptan alıp factors.kv ile girin.")
    if psi > (limit := width_ratio_limit(inp.quality)) + TOL:
        yield Notice(WARNING, "wide_face", f"Diş geniş: ψ = b/(π·mn) = {fmt(psi, 2)} > {plain(limit)} (kalite "
                                           f"{inp.quality}). Yük genişliğe eşit dağılmaz.")
    angle = math.degrees(forces.alpha_wn)
    if not NORMAL_ANGLE_RANGE[0] - 1e-6 <= angle <= NORMAL_ANGLE_RANGE[1] + 1e-6:
        yield Notice(WARNING, "pressure_angle", f"Yuvarlanma dairesindeki normal kavrama açısı αwn = {fmt(angle, 3)}°, "
                                                "hesabın geçerli olduğu 15°…25° aralığının dışında.")
    if k.line_load < MIN_LINE_LOAD:
        computed = [name for name, given in (("KV", inp.factors.kv), ("KHα", inp.factors.kh_alpha),
                                             ("KFα", inp.factors.kf_alpha)) if given is None]
        rule = f"{', '.join(computed)} düşük yük kuralıyla alındı." if computed else "KV, KHα ve KFα elle girildi."
        yield Notice(NOTE, "low_line_load", f"Çizgisel yük düşük: w = KA·Ft/b = {fmt(k.line_load, 1)} < 100 N/mm. {rule}")
    if inp.module is not None and inp.module not in MODULE_SERIES:
        yield Notice(NOTE, "nonstandard_module", f"mn = {plain(inp.module)} mm standart modül serisinde (DIN 780, 1. seri) "
                                                 "yok.")
    if inp.reversing and inp.root_safety < SAFE_REVERSING_ROOT:
        yield Notice(NOTE, "reversing_safety", "Dişler iki yönde de zorlanıyor (reversing: true) ama diş dibi emniyeti "
                                               f"SFmin = {fmt(inp.root_safety)} girildi; en az 2 önerilir.")


def _fields(part: object) -> dict:
    return {f.name: getattr(part, f.name) for f in fields(part)}


def evaluate_pair(inp: GearPairInput, module: float) -> GearPairResult:
    """Çiftin verilen modüldeki bütün hesabı."""
    geo = pair_geometry(inp, module)
    forces = pair_forces(inp, geo)
    k = load_factors(inp, geo, forces)
    root = root_stress(inp, geo, forces, k)
    flank = flank_stress(inp, geo, forces, k)
    psi = geo.width / (math.pi * module) if inp.width_ratio is None else inp.width_ratio
    failures = _failures(inp, geo, root, flank)
    area = tuple(gear_area(inp, geo, i) for i in (0, 1))
    mass = tuple(gear_mass(area[i], geo.width, inp.materials[i].density, inp.bore[i], inp.keyway[i], root.rim[i],
                           root.corner[i]) for i in (0, 1))
    return GearPairResult(
        **_fields(geo), **_fields(forces), **_fields(k), **_fields(root), **_fields(flank), width_ratio=psi,
        required_module=_required_module(inp, module, root, flank), area=area, mass=mass, failures=failures,
        notices=(*_gear_notices(inp, geo, root), *_pair_notices(inp, geo, forces, k, psi)),
        status=STATUS_FAIL if failures else STATUS_OK)


def design_pair(inp: GearPairInput) -> GearDesign:
    """Modül verildiyse denetler, verilmediyse seriden yeten ilk modülü seçer."""
    if inp.module is not None:
        result = evaluate_pair(inp, inp.module)
        return GearDesign(inp, (result,), result, result.status)
    tried: list[GearPairResult] = []
    for module in MODULE_SERIES:
        tried.append(evaluate_pair(inp, module))
        if tried[-1].status == STATUS_OK:
            return GearDesign(inp, tuple(tried), tried[-1], STATUS_OK)
    return GearDesign(inp, tuple(tried), None, STATUS_FAIL)


COMPUTED, FROM_TABLE, GIVEN, ASSUMED = "hesaplandı", "tablodan", "girildi", "varsayılan"


def factor_sources(inp: GearPairInput, result: GearPairResult) -> dict[str, str]:
    """Her faktörün (sonuçtaki adıyla) nereden geldiği."""
    alpha = COMPUTED if low_load_rule(inp, result.line_load) else FROM_TABLE
    lubricated = COMPUTED if inp.lubrication.viscosity_40 is not None else ASSUMED
    sources = {
        "k_a": GIVEN if inp.application is None else FROM_TABLE,
        "k_v": COMPUTED, "k_h_beta": ASSUMED, "k_f_beta": COMPUTED, "k_h_alpha": alpha, "k_f_alpha": alpha,
        "y_nt": ASSUMED, "y_delta_rel": ASSUMED, "y_r_rel": ASSUMED, "y_x": COMPUTED,
        "z_nt": ASSUMED, "z_w": ASSUMED, "z_x": ASSUMED, "z_bd": COMPUTED,
        "z_l": lubricated, "z_v": lubricated,
        "z_r": COMPUTED if inp.lubrication.roughness is not None else ASSUMED,
    }
    names = {"kv": "k_v", "kh_beta": "k_h_beta", "kf_beta": "k_f_beta", "kh_alpha": "k_h_alpha", "kf_alpha": "k_f_alpha"}
    for name, value in _fields(inp.factors).items():
        if value is not None:
            sources[names.get(name, name)] = GIVEN
    return sources

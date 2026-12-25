"""2. aşama: kademeli mil, kritik kesitlerde yorulma ve akma kontrolü. SI birimleri.

Saf hesap fonksiyonlarıdır; ekrana yazmaz, çizim yapmaz.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .calculations import axial_at, axial_loads, moment_at, torque_at, worst
from .elements import element_names
from .fatigue_tables import TableValue, size_factor, surface_factor
from .models import FatigueMaterial, LoadCase, NotchSection, ShaftInput, ShaftResult, ShaftStep
from .notch import (
    KIND_KEYWAY,
    KIND_PRESS,
    KIND_SPLINE,
    KIND_STEP,
    MAX_D_RATIO,
    MIN_R_T,
    NotchFactors,
    normalize_notch,
    step_factors,
    strength_factors,
)
from .spline import SplineProfile, step_profiles, strength_steps

TAN36 = math.tan(math.radians(36.0))
ZERO_REL_TOL = 1e-9          # |M| < 1e-9·M_max → M = 0, |T| < 1e-9·T → T = 0
POSITION_TOL = 1e-9          # [m] aynı konum kabulü
SEARCH_D_MIN = 1e-3          # [m] gerekli çap arama aralığı
SEARCH_D_MAX = 2.0           # [m]

STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"
STATUS_UNLOADED = "YÜKSÜZ"
MISSING_SUFFIX = " (eksik kesit var)"

# Burulma türü (arayüzdeki ad) → R = Tmin/Tmax. Diğer oranlar "Özel oran"dır.
TORSION_TYPES: dict[str, float] = {
    "Sabit": 1.0,
    "Dur-kalk, 0 ile T arası": 0.0,
    "Ters dönen, −T ile +T arası": -1.0,
}


# ------------------------------------------------------------------ temel formüller

def pre_diameter(torque: float, shear_allowable: float) -> float:
    """Ön çap (yalnız burulma): d = [16T/(π·τ_em)]^(1/3) [m]."""
    return (16.0 * abs(torque) / (math.pi * shear_allowable)) ** (1.0 / 3.0)


def beta_from_alpha_eta(alpha_k: float, eta_k: float) -> float:
    """βk = 1 + ηk·(αk − 1)."""
    return 1.0 + eta_k * (alpha_k - 1.0)


def bending_stress(moment: float, diameter: float) -> float:
    """σ_eg = 32M/(πd³), dönen milde tam değişken eğilmenin genliği [Pa]."""
    return 32.0 * abs(moment) / (math.pi * diameter**3)


def torsion_equivalent_stress(torque: float, diameter: float) -> float:
    """√3·τ, τ = 16T/(πd³); T iletilen (en büyük) tork [Pa]."""
    return math.sqrt(3.0) * 16.0 * abs(torque) / (math.pi * diameter**3)


def axial_stress(axial: float, diameter: float) -> float:
    """σ_ç = 4|N|/(πd²) [Pa]."""
    return 4.0 * abs(axial) / (math.pi * diameter**2)


def mean_equivalent_stress(torque: float, diameter: float, torque_ratio: float = 1.0,
                           axial_mean: float = 0.0) -> float:
    """σ_vm = √(σ_çd² + 3τ_bd²), τ_bd = τ(1+R)/2 [Pa]. axial_mean: ortalama eksenel gerilme σ_çd."""
    torsion = torsion_equivalent_stress(torque, diameter) * ((1.0 + torque_ratio) / 2.0)
    return math.hypot(axial_mean, torsion) if axial_mean else torsion


def amplitude_equivalent_stress(moment: float, torque: float, diameter: float, torque_ratio: float = 1.0,
                                axial_amplitude: float = 0.0) -> float:
    """σ_vg = √((σ_eg + σ_çg)² + 3τ_bg²), τ_bg = τ(1−R)/2 [Pa]. axial_amplitude: σ_çg."""
    return math.hypot(bending_stress(moment, diameter) + axial_amplitude,
                      torsion_equivalent_stress(torque, diameter) * ((1.0 - torque_ratio) / 2.0))


def smith_limit(sigma_mean: float, fatigue_strength: float, bending_yield: float) -> float:
    """σ_ed' = min[σ_eD − σ_vm·(1 − tan36°), σ_eAk − σ_vm] [Pa]."""
    return min(fatigue_strength - sigma_mean * (1.0 - TAN36), bending_yield - sigma_mean)


def fatigue_safety(smith: float, b0: float, b1: float, beta_k: float, sigma_amplitude: float) -> float:
    """S_yorulma = σ_ed'·b0·b1/(βk·σ_vg). σ_vg = 0 → ∞; σ_ed' ≤ 0 → 0 (yetersiz)."""
    if sigma_amplitude == 0.0:
        return math.inf
    if smith <= 0.0:
        return 0.0
    return smith * b0 * b1 / (beta_k * sigma_amplitude)


def yield_safety(yield_strength: float, sigma_bending: float, sigma_torsion: float) -> float:
    """S_akma = Re/√(σ² + 3τ²); sigma_bending: eğilme ve varsa eksenel gerilmenin toplamı, sigma_torsion = √3·τ."""
    eq = math.hypot(sigma_bending, sigma_torsion)
    return math.inf if eq == 0.0 else yield_strength / eq


def zero_if_negligible(value: float, reference: float) -> float:
    """|değer| < 1e-9·|referans| ise 0 döndürür."""
    return 0.0 if abs(value) < ZERO_REL_TOL * abs(reference) else value


# ------------------------------------------------------------------ kesit değerlendirme

@dataclass(frozen=True)
class SectionCase:
    """Kesitin bir yük durumundaki iç kuvvetleri (sıfır toleransı uygulanmış)."""
    ratio: float             # r
    moment: float            # bileşke M [N·m]
    torque: float            # T [N·m]
    axial: float = 0.0       # N [N], çekme artı

    @property
    def unloaded(self) -> bool:
        return self.moment == 0.0 and self.torque == 0.0 and self.axial == 0.0


@dataclass(frozen=True)
class StressState:
    diameter: float
    sigma_bending: float     # σ_eg, yük durumlarının en büyüğü
    sigma_torsion: float     # √3·τ, tam torkla
    sigma_mean: float        # σ_vm
    sigma_amplitude: float   # σ_vg
    smith: float             # σ_ed'
    b0: TableValue
    safety_fatigue: float
    safety_yield: float
    axial_mean: float = 0.0          # σ_çd
    axial_amplitude: float = 0.0     # σ_çg
    yield_case: SectionCase | None = None    # S_akma'yı belirleyen yük durumu
    notch_amplitude: float = 0.0     # σ_vg,k: βk uygulanmış genlik (βk·σ_vg ya da ayrı faktörlerle)

    @property
    def safety(self) -> float:
        return min(self.safety_fatigue, self.safety_yield)

    @property
    def no_fatigue(self) -> bool:
        """Gerilme zamanla değişmiyor (σ_vg = 0): yorulma yok."""
        return self.sigma_amplitude == 0.0


def evaluate_stress(moment: float, torque: float, diameter: float, beta_k: float | NotchFactors, b1: float,
                    material: FatigueMaterial, yield_strength: float, torque_ratio: float = 1.0) -> StressState:
    """Eksenel kuvvet olmadan ve kuvvetler torkla değişmeden, tek M ve T ile gerilmeler."""
    return evaluate_cases((SectionCase(1.0, moment, torque),), diameter, beta_k, b1, material, yield_strength,
                          torque_ratio)


def evaluate_cases(cases: tuple[SectionCase, ...], diameter: float, beta_k: float | NotchFactors, b1: float,
                   material: FatigueMaterial, yield_strength: float, torque_ratio: float = 1.0) -> StressState:
    """Kesitin gerilmeleri. cases: yük durumları, ilki r = 1; varsa r = R durumu da içindedir.

    Eğilme genliği durumların en büyüğünden, eksenel gerilmenin ortalama ve genliği N₁ ile N_R'den,
    akma emniyeti en elverişsiz durumdan bulunur. beta_k: elle girilen tek sayı ya da hesaplanan üç faktör; yalnız
    genliğe uygulanır, σ_vm'ye ve akma kontrolüne girmez.
    """
    full = cases[0]
    other = next((c for c in cases if c.ratio == torque_ratio), full)
    s_eg = bending_stress(max(c.moment for c in cases), diameter)
    s_t = torsion_equivalent_stress(full.torque, diameter)
    s_cd = axial_stress((full.axial + other.axial) / 2.0, diameter)
    s_cg = axial_stress((full.axial - other.axial) / 2.0, diameter)
    s_vm = mean_equivalent_stress(full.torque, diameter, torque_ratio, s_cd)
    s_vg = amplitude_equivalent_stress(max(c.moment for c in cases), full.torque, diameter, torque_ratio, s_cg)
    smith = smith_limit(s_vm, material.fatigue_strength, material.bending_yield)
    b0 = size_factor(diameter)
    if isinstance(beta_k, NotchFactors):
        s_vgk = beta_k.amplitude(s_eg, s_cg, s_t * ((1.0 - torque_ratio) / 2.0))
        safety_fatigue = fatigue_safety(smith, b0.value, b1, 1.0, s_vgk)
    else:
        s_vgk = beta_k * s_vg
        safety_fatigue = fatigue_safety(smith, b0.value, b1, beta_k, s_vg)

    def yielding(c: SectionCase) -> float:
        return yield_safety(yield_strength, bending_stress(c.moment, diameter) + axial_stress(c.axial, diameter),
                            torsion_equivalent_stress(c.torque, diameter))
    weakest = worst(cases, lambda c: 1.0 / yielding(c))
    return StressState(
        diameter=diameter,
        sigma_bending=s_eg,
        sigma_torsion=s_t,
        sigma_mean=s_vm,
        sigma_amplitude=s_vg,
        smith=smith,
        b0=b0,
        safety_fatigue=safety_fatigue,
        safety_yield=yielding(weakest),
        axial_mean=s_cd,
        axial_amplitude=s_cg,
        yield_case=weakest,
        notch_amplitude=s_vgk,
    )


def required_diameter(cases: tuple[SectionCase, ...], beta_k: float | NotchFactors, b1: float,
                      material: FatigueMaterial, yield_strength: float, target: float,
                      torque_ratio: float = 1.0) -> float | None:
    """S_yorulma ≥ S ve S_akma ≥ S koşullarını birlikte sağlayan en küçük çap [m].

    b0 çapla değiştiği için kapalı çözüm yoktur: logaritmik tarama + ikiye bölme. βk çapla değişmez; hesaplanan
    faktörler mevcut ölçülerdeki değerinde kalır.
    M = T = N = 0 ise None döner.
    """
    if all(c.unloaded for c in cases):
        return None

    def ok(d: float) -> bool:
        return evaluate_cases(cases, d, beta_k, b1, material, yield_strength, torque_ratio).safety >= target

    n = 400
    ratio = (SEARCH_D_MAX / SEARCH_D_MIN) ** (1.0 / (n - 1))
    lo, hi = None, None
    d = SEARCH_D_MIN
    for _ in range(n):
        if ok(d):
            hi = d
            break
        lo = d
        d *= ratio
    if hi is None:
        raise ValueError(f"Gerekli çap {SEARCH_D_MAX * 1e3:.0f} mm'yi aşıyor; yükler veya malzeme değerleri gözden geçirilmeli.")
    if lo is None:
        return hi
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if ok(mid):
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-12:
            break
    return hi


def diameter_at(steps: tuple[ShaftStep, ...], x: float) -> tuple[float, bool]:
    """x'teki mil çapı. Kademe sınırında iki çaptan küçüğü alınır. (çap, sınırda mı)"""
    touching = [s for s in steps if s.start - POSITION_TOL <= x <= s.end + POSITION_TOL]
    if not touching:
        raise ValueError(f"x = {x * 1e3:g} mm hiçbir kademenin içinde değil.")
    on_boundary = len(touching) > 1
    return min(s.diameter for s in touching), on_boundary


def step_transitions(steps: tuple[ShaftStep, ...]) -> list[tuple[float, float, float]]:
    """Çapın değiştiği kademe geçişleri: (x, sol çap, sağ çap)."""
    ordered = sorted(steps, key=lambda s: s.start)
    return [(a.end, a.diameter, b.diameter) for a, b in zip(ordered, ordered[1:])
            if abs(a.diameter - b.diameter) > POSITION_TOL]


@dataclass(frozen=True)
class SideResult:
    side: int                    # -1: x⁻, +1: x⁺, 0: iki taraf aynı
    cases: tuple[SectionCase, ...]   # yük durumları, ilki r = 1
    stress: StressState | None   # yüksüzse None
    required: float | None       # gerekli çap [m]

    @property
    def bending_case(self) -> SectionCase:
        """Eğilme momenti en büyük olan yük durumu."""
        return worst(self.cases, lambda c: c.moment)

    @property
    def moment(self) -> float:
        """Bileşke M, yük durumlarının en büyüğü [N·m]."""
        return self.bending_case.moment

    @property
    def torque(self) -> float:
        """Tam torktaki T [N·m]."""
        return self.cases[0].torque

    @property
    def unloaded(self) -> bool:
        return all(c.unloaded for c in self.cases)

    @property
    def safety(self) -> float:
        return math.inf if self.stress is None else self.stress.safety


@dataclass(frozen=True)
class SectionResult:
    section: NotchSection
    diameter: float
    on_step_boundary: bool
    sides: tuple[SideResult, ...]
    governing: SideResult
    required_diameter: float | None
    status: str
    warnings: tuple[str, ...]
    factors: NotchFactors | None = None     # hesaplanan βk'ler; elle girilen βk'de None
    profile: SplineProfile | None = None    # diameter kamaların iç çapıysa kamalı kademenin profili

    @property
    def unloaded(self) -> bool:
        return self.status == STATUS_UNLOADED


@dataclass(frozen=True)
class FatigueResult:
    pre_diameter: float
    b1: TableValue
    sections: tuple[SectionResult, ...]
    coverage_warnings: tuple[str, ...]
    table_warnings: tuple[str, ...]
    overall_status: str
    target: float
    coverage_positions: tuple[float, ...] = ()   # coverage_warnings'teki konumlar


def _case_loads(res: ShaftResult, case: LoadCase, inp: ShaftInput, x: float, side: int) -> SectionCase:
    xa, xb = inp.bearing_a_x, inp.bearing_b_x
    loads_y = [(f.x, f.fy) for f in case.forces] + [(xa, case.reaction_a.ry), (xb, case.reaction_b.ry)]
    loads_z = [(f.x, f.fz) for f in case.forces] + [(xa, case.reaction_a.rz), (xb, case.reaction_b.rz)]
    m = math.hypot(moment_at(x, loads_y, side, [(f.x, f.my) for f in case.forces]),
                   moment_at(x, loads_z, side, [(f.x, f.mz) for f in case.forces]))
    return SectionCase(case.ratio, zero_if_negligible(m, res.max_moment) if res.max_moment else 0.0,
                       zero_if_negligible(torque_at(x, side, case.torques), res.torque),
                       axial_at(x, side, axial_loads(case.forces, case.locating_x)))


def section_cases(inp: ShaftInput, res: ShaftResult, x: float) -> list[tuple[int, tuple[SectionCase, ...]]]:
    """Kesitin (taraf, yük durumları) değerleri; sıfır toleransı uygulanmış.

    T, M ya da N sıçrama yapıyorsa x⁻ ve x⁺ ayrı döner, yapmıyorsa tek kayıt (taraf 0).
    """
    left, right = (tuple(_case_loads(res, c, inp, x, side) for c in res.cases) for side in (-1, 1))
    return [(0, left)] if left == right else [(-1, left), (1, right)]


def section_loads(inp: ShaftInput, res: ShaftResult, x: float) -> list[tuple[int, float, float]]:
    """Tam torkta (r = 1) kesitin (taraf, M, T) değerleri."""
    return [(side, cases[0].moment, cases[0].torque) for side, cases in section_cases(inp, res, x)]


def coverage_checks(inp: ShaftInput, res: ShaftResult) -> list[tuple[float, str]]:
    """Kritik kesit listesinde olması gereken ama olmayan konumlar ve uyarı metinleri; her konum bir kez."""
    assert inp.fatigue is not None
    xs = [s.x for s in inp.fatigue.sections]

    def covered(x: float) -> bool:
        return any(abs(x - s) <= POSITION_TOL for s in xs)

    def mm(v: float) -> str:
        return f"{v * 1e3:.1f}".replace(".", ",")

    side = {-1: "⁻", 1: "⁺"}.get(res.critical.side, "")
    has_moment = bool(res.max_moment)    # yalnız tork ya da eksenel kuvvet varsa M_max kesiti yoktur
    same = has_moment and abs(res.max_moment_x - res.critical.x) <= POSITION_TOL
    checks = [(res.critical.x, f"1. aşamada bulunan kritik kesit{' ve M_max kesiti' if same else ''} "
                               f"(x = {mm(res.critical.x)}{side} mm)")]
    if has_moment and not same:
        checks.append((res.max_moment_x, f"M_max kesiti (x = {mm(res.max_moment_x)} mm)"))
    for x, d1, d2 in step_transitions(inp.fatigue.steps):
        checks.append((x, f"Kademe geçişi (x = {mm(x)} mm, Ø{d1 * 1e3:g} → Ø{d2 * 1e3:g} mm)"))
    if inp.fatigue.torque_ratio != 1.0:     # değişken burulmada moment olmayan kesit de yorulur
        for name, element in zip(element_names(inp), inp.elements):
            checks.append((element.x, f"{name} yeri (x = {mm(element.x)} mm, burulma değişken)"))
    checks = [c for i, c in enumerate(checks)           # aynı konum için tek uyarı
              if not any(abs(c[0] - known) <= POSITION_TOL for known, _ in checks[:i])]
    return [(x, f"{text} kritik kesitler listesinde yok.") for x, text in checks if not covered(x)]


def section_factors(inp: ShaftInput, section: NotchSection) -> NotchFactors | None:
    """Kesitin hesaplanan βk'leri; βk elle girildiyse None."""
    if not section.auto:
        return None
    fat = inp.fatigue
    if section.notch != KIND_STEP:
        return strength_factors(section.notch, fat.material.tensile_strength)
    big = next(max(left, right) for x, left, right in step_transitions(fat.steps) if abs(x - section.x) <= POSITION_TOL)
    small, _ = diameter_at(strength_steps(inp), section.x)      # kamalı kademede iç çap
    return step_factors(small, big, section.radius, inp.yield_strength)


def section_profile(inp: ShaftInput, x: float) -> SplineProfile | None:
    """x'teki hesap çapı bir kamalı kademenin iç çapıysa o kademenin profili."""
    if not inp.splines:
        return None
    small, _ = diameter_at(strength_steps(inp), x)
    return next((p for s, p in step_profiles(inp) if p is not None and p.inner == small
                 and s.start - POSITION_TOL <= x <= s.end + POSITION_TOL), None)


def _notch_warnings(name: str, factors: NotchFactors | None) -> list[str]:
    """Kademe αk formüllerinin geçerlilik sınırları."""
    step = factors.step if factors is not None else None
    if step is None:
        return []
    found = ([("r/t", step.r / step.t, "<", MIN_R_T)] if step.r_t_low else []) + \
        ([("d/D", step.d / step.big, ">", MAX_D_RATIO)] if step.d_ratio_high else [])
    texts = [f"{ratio} = {value:.4f} {sign} {limit:g}".replace(".", ",") for ratio, value, sign, limit in found]
    return [f"{name}: {text}, αk formülünün geçerli olduğu aralığın dışında; hesaplanan βk yine kullanıldı."
            for text in texts]


def connection_warnings(inp: ShaftInput) -> list[str]:
    """Kesitin çentik türü, aynı yerdeki mil-göbek bağlantısına uymuyorsa uyarı."""
    names = element_names(inp)
    texts = []
    for connections, wrong, right, how in ((inp.press_fits, KIND_KEYWAY, KIND_PRESS, "sıkı geçmeyle"),
                                           (inp.keys, KIND_PRESS, KIND_KEYWAY, "federle"),
                                           (inp.splines, KIND_KEYWAY, KIND_SPLINE, "kamalarla"),
                                           (inp.splines, KIND_PRESS, KIND_SPLINE, "kamalarla")):
        for spec in connections:
            x = inp.elements[spec.element_index].x
            for s in inp.fatigue.sections:
                known = s.auto or right != KIND_KEYWAY      # federli elemanda serbest metne bakılmaz
                if abs(s.x - x) <= POSITION_TOL and known and normalize_notch(s.notch) == wrong:
                    fix = "çentik türünü" if s.auto else "çentik türünü ve βk'yi"
                    texts.append(f"{s.name}: çentik türü {wrong}, ama {names[spec.element_index].lower()} mile {how} "
                                 f"bağlanıyor; {fix} {right} için düzeltin.")
    return texts


def analyze_section(inp: ShaftInput, res: ShaftResult, section: NotchSection, b1: float) -> SectionResult:
    fat = inp.fatigue
    assert fat is not None
    d, on_boundary = diameter_at(strength_steps(inp), section.x)
    factors = section_factors(inp, section)
    beta = section.beta_k if factors is None else factors
    warnings: list[str] = _notch_warnings(section.name, factors)

    sides: list[SideResult] = []
    for side, cases in section_cases(inp, res, section.x):
        if all(c.unloaded for c in cases):
            sides.append(SideResult(side, cases, None, None))
            continue
        stress = evaluate_cases(cases, d, beta, b1, fat.material, inp.yield_strength, fat.torque_ratio)
        req = required_diameter(cases, beta, b1, fat.material, inp.yield_strength, inp.safety_factor, fat.torque_ratio)
        sides.append(SideResult(side, cases, stress, req))
        if not stress.no_fatigue and stress.smith <= 0.0:
            warnings.append(f"{section.name}: Smith sınırı σ_ed' ≤ 0, kesit yorulmaya karşı yetersiz.")
        if req is not None and size_factor(req).out_of_range:
            req_txt = f"{req * 1e3:.2f}".replace(".", ",")
            warnings.append(f"{section.name}: gerekli çap {req_txt} mm b0 tablosu (10–120 mm) "
                            "dışında; uç değer kullanıldı.")
    if any(s.stress is not None and s.stress.b0.out_of_range for s in sides):
        d_txt = f"{d * 1e3:g}".replace(".", ",")
        warnings.append(f"{section.name}: çap {d_txt} mm b0 tablosu (10–120 mm) dışında; uç değer kullanıldı.")

    governing = min(sides, key=lambda s: s.safety)
    required = [s.required for s in sides if s.required is not None]
    if all(s.unloaded for s in sides):
        status = STATUS_UNLOADED
    elif governing.safety >= inp.safety_factor * (1.0 - 1e-12):
        status = STATUS_OK
    else:
        status = STATUS_FAIL
    return SectionResult(
        section=section,
        diameter=d,
        on_step_boundary=on_boundary,
        sides=tuple(sides),
        governing=governing,
        required_diameter=max(required) if required else None,
        status=status,
        warnings=tuple(dict.fromkeys(warnings)),
        factors=factors,
        profile=section_profile(inp, section.x),
    )


def analyze_fatigue(inp: ShaftInput, res: ShaftResult) -> FatigueResult:
    """Tüm kritik kesitlerde yorulma ve akma kontrolü."""
    fat = inp.fatigue
    if fat is None:
        raise ValueError("Girdide 'fatigue' bloğu yok.")
    b1 = surface_factor(fat.surface, fat.material.tensile_strength)
    table_warnings = []
    if b1.out_of_range:
        table_warnings.append(f"Rm = {fat.material.tensile_strength / 1e6:g} MPa b1 tablosu (300–1000 MPa) "
                              "dışında; uç değer kullanıldı.")
    sections = tuple(analyze_section(inp, res, s, b1.value) for s in fat.sections)
    for s in sections:
        table_warnings.extend(s.warnings)
    table_warnings.extend(connection_warnings(inp))
    cov = coverage_checks(inp, res)

    overall = STATUS_FAIL if any(s.status == STATUS_FAIL for s in sections) else STATUS_OK
    if cov:
        overall += MISSING_SUFFIX
    return FatigueResult(
        pre_diameter=pre_diameter(res.torque, fat.material.shear_allowable),
        b1=b1,
        sections=sections,
        coverage_warnings=tuple(text for _, text in cov),
        coverage_positions=tuple(x for x, _ in cov),
        table_warnings=tuple(table_warnings),
        overall_status=overall,
        target=inp.safety_factor,
    )

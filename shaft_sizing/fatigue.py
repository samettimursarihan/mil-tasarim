"""2. aşama: kademeli mil, kritik kesitlerde yorulma ve akma kontrolü. SI birimleri.

Saf hesap fonksiyonlarıdır; ekrana yazmaz, çizim yapmaz.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .calculations import moment_at, torque_at
from .fatigue_tables import TableValue, size_factor, surface_factor
from .models import FatigueMaterial, NotchSection, ShaftInput, ShaftResult, ShaftStep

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


def mean_equivalent_stress(torque: float, diameter: float, torque_ratio: float = 1.0) -> float:
    """σ_vm = √3·τ_bd, τ_bd = τ(1+R)/2 [Pa]."""
    return torsion_equivalent_stress(torque, diameter) * ((1.0 + torque_ratio) / 2.0)


def amplitude_equivalent_stress(moment: float, torque: float, diameter: float, torque_ratio: float = 1.0) -> float:
    """σ_vg = √(σ_eg² + 3τ_bg²), τ_bg = τ(1−R)/2 [Pa]."""
    return math.hypot(bending_stress(moment, diameter),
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
    """S_akma = Re/√(σ_eg² + 3τ²). sigma_torsion = √3·τ tam torkladır; burulma türüne bağlı değildir."""
    eq = math.hypot(sigma_bending, sigma_torsion)
    return math.inf if eq == 0.0 else yield_strength / eq


def zero_if_negligible(value: float, reference: float) -> float:
    """|değer| < 1e-9·|referans| ise 0 döndürür."""
    return 0.0 if abs(value) < ZERO_REL_TOL * abs(reference) else value


# ------------------------------------------------------------------ kesit değerlendirme

@dataclass(frozen=True)
class StressState:
    diameter: float
    sigma_bending: float     # σ_eg
    sigma_torsion: float     # √3·τ, tam torkla
    sigma_mean: float        # σ_vm
    sigma_amplitude: float   # σ_vg
    smith: float             # σ_ed'
    b0: TableValue
    safety_fatigue: float
    safety_yield: float

    @property
    def safety(self) -> float:
        return min(self.safety_fatigue, self.safety_yield)

    @property
    def no_fatigue(self) -> bool:
        """Gerilme zamanla değişmiyor (σ_vg = 0): yorulma yok."""
        return self.sigma_amplitude == 0.0


def evaluate_stress(moment: float, torque: float, diameter: float, beta_k: float, b1: float,
                    material: FatigueMaterial, yield_strength: float, torque_ratio: float = 1.0) -> StressState:
    s_eg = bending_stress(moment, diameter)
    s_t = torsion_equivalent_stress(torque, diameter)
    s_vm = mean_equivalent_stress(torque, diameter, torque_ratio)
    s_vg = amplitude_equivalent_stress(moment, torque, diameter, torque_ratio)
    smith = smith_limit(s_vm, material.fatigue_strength, material.bending_yield)
    b0 = size_factor(diameter)
    return StressState(
        diameter=diameter,
        sigma_bending=s_eg,
        sigma_torsion=s_t,
        sigma_mean=s_vm,
        sigma_amplitude=s_vg,
        smith=smith,
        b0=b0,
        safety_fatigue=fatigue_safety(smith, b0.value, b1, beta_k, s_vg),
        safety_yield=yield_safety(yield_strength, s_eg, s_t),
    )


def required_diameter(moment: float, torque: float, beta_k: float, b1: float, material: FatigueMaterial,
                      yield_strength: float, target: float, torque_ratio: float = 1.0) -> float | None:
    """S_yorulma ≥ S ve S_akma ≥ S koşullarını birlikte sağlayan en küçük çap [m].

    b0 çapla değiştiği için kapalı çözüm yoktur: logaritmik tarama + ikiye bölme.
    M = T = 0 ise None döner.
    """
    if moment == 0.0 and torque == 0.0:
        return None

    def ok(d: float) -> bool:
        return evaluate_stress(moment, torque, d, beta_k, b1, material, yield_strength, torque_ratio).safety >= target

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
    moment: float                # bileşke M (sıfır toleransı uygulanmış) [N·m]
    torque: float                # T (sıfır toleransı uygulanmış) [N·m]
    stress: StressState | None   # yüksüzse None
    required: float | None       # gerekli çap [m]

    @property
    def unloaded(self) -> bool:
        return self.moment == 0.0 and self.torque == 0.0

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


def section_loads(inp: ShaftInput, res: ShaftResult, x: float) -> list[tuple[int, float, float]]:
    """Kesitteki (taraf, M, T) değerleri; sıfır toleransı uygulanmış.

    M süreklidir; T sıçrama yapıyorsa x⁻ ve x⁺ ayrı döner, yapmıyorsa tek kayıt (taraf 0).
    """
    xa, xb = inp.bearing_a_x, inp.bearing_b_x
    loads_y = [(f.x, f.fy) for f in res.forces] + [(xa, res.reaction_a.ry), (xb, res.reaction_b.ry)]
    loads_z = [(f.x, f.fz) for f in res.forces] + [(xa, res.reaction_a.rz), (xb, res.reaction_b.rz)]

    m = math.hypot(moment_at(x, loads_y), moment_at(x, loads_z))
    m = zero_if_negligible(m, res.max_moment)
    t_left = zero_if_negligible(torque_at(x, -1, res.torques), res.torque)
    t_right = zero_if_negligible(torque_at(x, 1, res.torques), res.torque)
    if t_left == t_right:
        return [(0, m, t_left)]
    return [(-1, m, t_left), (1, m, t_right)]


def coverage_warnings(inp: ShaftInput, res: ShaftResult) -> list[str]:
    """Kritik kesit listesinde olması gereken ama olmayan konumlar."""
    assert inp.fatigue is not None
    xs = [s.x for s in inp.fatigue.sections]

    def covered(x: float) -> bool:
        return any(abs(x - s) <= POSITION_TOL for s in xs)

    def mm(v: float) -> str:
        return f"{v * 1e3:.1f}".replace(".", ",")

    side = {-1: "⁻", 1: "⁺"}.get(res.critical.side, "")
    checks = [
        (res.critical.x, f"1. aşamada bulunan kritik kesit (x = {mm(res.critical.x)}{side} mm)"),
        (res.max_moment_x, f"M_max kesiti (x = {mm(res.max_moment_x)} mm)"),
    ]
    for x, d1, d2 in step_transitions(inp.fatigue.steps):
        checks.append((x, f"Kademe geçişi (x = {mm(x)} mm, Ø{d1 * 1e3:g} → Ø{d2 * 1e3:g} mm)"))
    if inp.fatigue.torque_ratio != 1.0:     # değişken burulmada moment olmayan kesit de yorulur
        for name, x in (("Dişli", inp.gear.x), ("Kaplin", inp.coupling.x)):
            if not any(abs(x - known) <= POSITION_TOL for known, _ in checks):
                checks.append((x, f"{name} yeri (x = {mm(x)} mm, burulma değişken)"))
    return [f"{text} kritik kesitler listesinde yok." for x, text in checks if not covered(x)]


def analyze_section(inp: ShaftInput, res: ShaftResult, section: NotchSection, b1: float) -> SectionResult:
    fat = inp.fatigue
    assert fat is not None
    d, on_boundary = diameter_at(fat.steps, section.x)
    warnings: list[str] = []

    sides: list[SideResult] = []
    for side, m, t in section_loads(inp, res, section.x):
        if m == 0.0 and t == 0.0:
            sides.append(SideResult(side, m, t, None, None))
            continue
        stress = evaluate_stress(m, t, d, section.beta_k, b1, fat.material, inp.yield_strength, fat.torque_ratio)
        req = required_diameter(m, t, section.beta_k, b1, fat.material, inp.yield_strength, inp.safety_factor,
                                fat.torque_ratio)
        sides.append(SideResult(side, m, t, stress, req))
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
    cov = tuple(coverage_warnings(inp, res))

    overall = STATUS_FAIL if any(s.status == STATUS_FAIL for s in sections) else STATUS_OK
    if cov:
        overall += MISSING_SUFFIX
    return FatigueResult(
        pre_diameter=pre_diameter(res.torque, fat.material.shear_allowable),
        b1=b1,
        sections=sections,
        coverage_warnings=cov,
        table_warnings=tuple(table_warnings),
        overall_status=overall,
        target=inp.safety_factor,
    )

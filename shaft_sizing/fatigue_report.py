"""2. aşama terminal raporu: yorulma ve akma kontrolü, özet tablo, uyarılar."""

from __future__ import annotations

import math
from collections.abc import Callable

from .assembly import num_mm
from .calculations import torque_from_power
from .fatigue import (
    STATUS_UNLOADED,
    TAN36,
    TORSION_TYPES,
    FatigueResult,
    SectionCase,
    SectionResult,
    SideResult,
    axial_stress,
    bending_stress,
    torsion_equivalent_stress,
)
from .fatigue_tables import SURFACE_NAMES
from .models import ShaftInput
from .notch import (
    KEYWAY_COEFFICIENTS,
    KIND_KEYWAY,
    KIND_SPLINE,
    PHI_LIMIT,
    PRESS_COEFFICIENTS,
    SPLINE_COEFFICIENTS,
    NotchFactors,
    StepNotch,
)
from .report import case_note, fmt, fmt_signed, num, ratio_name, side_label
from .spline import step_profiles

MPA = 1e-6
MM = 1e3
SQRT3 = math.sqrt(3.0)
CONSTANT_TORSION_NOTE = ("Burulma sabit kabul edildi. Mil sık ters dönüyor ya da dur-kalk çalışıyorsa burulma türünü "
                         "değiştirin; gerçek emniyet hesaplanandan düşük olur.")
SPLINE_DIAMETER_NOTE = "Kamalı kademede d, kamaların iç çapıdır."
AUTO_NOTE = "βk'si otomatik kesitlerde gerekli çap aranırken βk'ler mevcut ölçülerdeki değerinde kalır."
VARIABLE_TORSION_NOTE = ("Eğilme ve burulma genliklerinin aynı anda etkidiği, çevrim sayısının sınırsız olduğu "
                         "varsayılır.")


def torsion_name(ratio: float, custom: str = "özel oran, Tmin/Tmax = {}") -> str:
    """'dur-kalk, 0 ile T arası' gibi; adı olmayan oranda 'özel oran, Tmin/Tmax = 0,5'."""
    for name, value in TORSION_TYPES.items():
        if ratio == value:
            return name[0].lower() + name[1:]
    return custom.format(num(ratio))


def torsion_note(ratio: float) -> str:
    """Yorulma sonucunun altındaki burulma notu (terminal, PDF ve arayüz)."""
    if ratio == 1:
        return CONSTANT_TORSION_NOTE
    return f"Burulma türü: {torsion_name(ratio)}. {VARIABLE_TORSION_NOTE}"


def _heading(out: Callable[[str], None], text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


def fmt_safety(value: float, digits: int = 3) -> str:
    return "∞" if math.isinf(value) else fmt(value, digits)


def _side_text(side: int) -> str:
    return {-1: "x⁻ (sol)", 1: "x⁺ (sağ)", 0: "x"}[side]


def beta_text(sec: SectionResult) -> str:
    """Tablolardaki βk: '1,50'; otomatikse eğilme ve burulma, '1,66/1,34'."""
    f = sec.factors
    return fmt(sec.section.beta_k) if f is None else f"{fmt(f.bending)}/{fmt(f.torsion)}"


def _ratio_line(out, name: str, alpha: str, value: float, support: str, n: float) -> None:
    ratio = value / n
    tail = " → 1 alınır" if ratio < 1 else ""
    out(f"    {name} = {alpha}/{support} = {fmt(value, 3)}/{fmt(n, 3)} = {fmt(ratio, 3)}{tail}")


def _print_step_factors(out, s: StepNotch, re_mpa: float, axial: bool) -> None:
    d, big, r, t = (num_mm(v) for v in (s.d, s.big, s.r, s.t))
    out(f"    D = {big} mm, r = {r} mm, t = (D − d)/2 = ({big} − {d})/2 = {t} mm")
    curve = f"({r}/{d})·(1 + 2·{r}/{d})²"
    out("    αk_e = 1 + 1/√(0,62·r/t + 11,6·(r/d)·(1 + 2r/d)² + 0,2·(r/t)³·d/D)")
    out(f"         = 1 + 1/√(0,62·{r}/{t} + 11,6·{curve} + 0,2·({r}/{t})³·{d}/{big}) = {fmt(s.alpha_bending, 3)}")
    if axial:
        out("    αk_ç = 1 + 1/√(0,62·r/t + 7·(r/d)·(1 + 2r/d)²)")
        out(f"         = 1 + 1/√(0,62·{r}/{t} + 7·{curve}) = {fmt(s.alpha_axial, 3)}")
    out("    αk_b = 1 + 1/√(3,4·r/t + 38·(r/d)·(1 + 2r/d)² + (r/t)²·d/D)")
    out(f"         = 1 + 1/√(3,4·{r}/{t} + 38·{curve} + ({r}/{t})²·{d}/{big}) = {fmt(s.alpha_torsion, 3)}")
    ratio = fmt(s.d / s.big, 3)
    if s.phi:
        out(f"    d/D = {d}/{big} = {ratio} > {num(PHI_LIMIT)} → φ = 1/(4·√(t/r) + 2) = 1/(4·√({t}/{r}) + 2) = "
            f"{fmt(s.phi, 4)}")
    else:
        out(f"    d/D = {d}/{big} = {ratio} ≤ {num(PHI_LIMIT)} → φ = 0")
    out(f"    G'_e = 2,3·(1 + φ)/r = 2,3·(1 + {fmt(s.phi, 4)})/{r} = {fmt(s.gradient, 4)} 1/mm")
    out(f"    G'_b = 1,15/r = 1,15/{r} = {fmt(s.gradient_torsion, 4)} 1/mm")
    for index, gradient, n in (("e", s.gradient, s.support), ("b", s.gradient_torsion, s.support_torsion)):
        out(f"    n_{index} = 1 + √G'_{index}·10^−(0,33 + Re/712) = 1 + √{fmt(gradient, 4)}·10^−(0,33 + {fmt(re_mpa, 1)}/712)"
            f" = {fmt(n, 3)}")
    _ratio_line(out, "βk_e", "αk_e", s.alpha_bending, "n_e", s.support)
    if axial:
        _ratio_line(out, "βk_ç", "αk_ç", s.alpha_axial, "n_e", s.support)
    _ratio_line(out, "βk_b", "αk_b", s.alpha_torsion, "n_b", s.support_torsion)


def _print_spline_factors(out, f: NotchFactors, rm_mpa: float, axial: bool) -> None:
    power, share = SPLINE_COEFFICIENTS
    factor, rm = f"{num(round(power * 1e7, 9))}·10⁻⁷", fmt(rm_mpa, 1)
    out(f"    βk_b = exp({factor}·Rm²) = exp({factor}·{rm}²) = {fmt(f.torsion, 3)}")
    out(f"    {'βk_e = βk_ç' if axial else 'βk_e'} = 1 + {num(share)}·(βk_b − 1) = 1 + {num(share)}·({fmt(f.torsion, 3)} − 1) = "
        f"{fmt(f.bending, 3)}")


def _print_strength_factors(out, f: NotchFactors, rm_mpa: float, axial: bool) -> None:
    if f.kind == KIND_SPLINE:
        _print_spline_factors(out, f, rm_mpa, axial)
        return
    factor, exponent, share, extra = KEYWAY_COEFFICIENTS if f.kind == KIND_KEYWAY else PRESS_COEFFICIENTS
    bending = factor * (rm_mpa / 1000.0) ** exponent
    torsion = share * bending + extra

    def line(text: str, value: float) -> None:
        out(f"    {text} = {fmt(value, 3)}{' → 1 alınır' if value < 1 else ''}")
    names = "βk_e = βk_ç" if axial else "βk_e"
    line(f"{names} = {num(factor)}·(Rm/1000)^{num(exponent)} = {num(factor)}·({fmt(rm_mpa, 1)}/1000)^{num(exponent)}", bending)
    tail = f" + {num(extra)}" if extra else ""
    line(f"βk_b = {num(share)}·βk_e{tail} = {num(share)}·{fmt(bending, 3)}{tail}", torsion)


def _print_factors(out, inp: ShaftInput, sec: SectionResult) -> None:
    """Otomatik βk'nin adımları; çekme faktörü yalnız eksenel genlik varken yazılır."""
    f, m = sec.factors, inp.fatigue.material
    axial = any(side.stress is not None and side.stress.axial_amplitude > 0 for side in sec.sides)
    out("  βk otomatik (DIN 743-2):")
    if f.step is not None:
        _print_step_factors(out, f.step, inp.yield_strength * MPA, axial)
    else:
        _print_strength_factors(out, f, m.tensile_strength * MPA, axial)


def _jumping(sec: SectionResult) -> str:
    """Kesitte sıçrama yapan iç kuvvetler: 'Tork', 'Eğilme momenti ve eksenel kuvvet'."""
    left, right = (side.cases for side in sec.sides)

    def jumps(attr: str) -> bool:
        return any(abs(getattr(a, attr) - getattr(b, attr)) > 1e-9 * max(abs(getattr(a, attr)), abs(getattr(b, attr)))
                   for a, b in zip(left, right))
    names = [name for name, attr in (("eğilme momenti", "moment"), ("tork", "torque"), ("eksenel kuvvet", "axial"))
             if jumps(attr)]
    text = " ve ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return text[:1].upper() + text[1:]


def _case_values(case: SectionCase, axial: bool) -> str:
    text = f"M = {fmt(case.moment, 3)} N·m, T = {fmt(case.torque, 3)} N·m"
    return f"{text}, N = {fmt(case.axial)} N" if axial else text


def _print_side(out, inp: ShaftInput, sec: SectionResult, side: SideResult, b1: float, axial: bool) -> None:
    """axial: tasarımda eksenel kuvvet var, N ve σ_ç satırları yazılır."""
    fat = inp.fatigue
    assert fat is not None
    out(f"  [{_side_text(side.side)}]  {_case_values(side.cases[0], axial)}")
    if not inp.basic:
        for case in side.cases[1:]:
            out(f"    {ratio_name(case.ratio)} iken {_case_values(case, axial)}")
    if side.stress is None:
        out(f"    {'M = 0, T = 0 ve N = 0' if axial else 'M = 0 ve T = 0'} → kesit yüksüz, hesap yapılmadı.")
        return
    st = side.stress
    d = sec.diameter
    ratio = num(fat.torque_ratio) if fat.torque_ratio >= 0 else f"({num(fat.torque_ratio)})"
    s_eg, tau = fmt(st.sigma_bending * MPA), fmt(st.sigma_torsion / SQRT3 * MPA)
    tau_m = fmt(st.sigma_torsion / SQRT3 * (1 + fat.torque_ratio) / 2 * MPA)
    tau_a = fmt(st.sigma_torsion / SQRT3 * (1 - fat.torque_ratio) / 2 * MPA)
    out("    σ_eg = 32M/(πd³)")
    out(f"         = 32·{fmt(side.moment, 3)}/(π·{fmt(d, 4)}³) = {s_eg} MPa{case_note(side.bending_case.ratio)}")
    out("    τ = 16T/(πd³)")
    out(f"      = 16·{fmt(abs(side.torque), 3)}/(π·{fmt(d, 4)}³) = {tau} MPa")
    out(f"    τ_bd = τ·(1 + R)/2 = {tau}·(1 + {ratio})/2 = {tau_m} MPa")
    out(f"    τ_bg = τ·(1 − R)/2 = {tau}·(1 − {ratio})/2 = {tau_a} MPa")
    if axial:
        n1 = side.cases[0].axial
        nr = next((c.axial for c in side.cases if c.ratio == fat.torque_ratio), n1)
        s_cd, s_cg = fmt(st.axial_mean * MPA), fmt(st.axial_amplitude * MPA)
        out(f"    σ_çd = 4·|N₁ + N_R|/(2πd²) = 4·|{fmt_signed(n1)} + {fmt_signed(nr)}|/(2π·{fmt(d, 4)}²) = {s_cd} MPa")
        out(f"    σ_çg = 4·|N₁ − N_R|/(2πd²) = 4·|{fmt_signed(n1)} − {fmt_signed(nr)}|/(2π·{fmt(d, 4)}²) = {s_cg} MPa")
        out(f"    σ_vm = √(σ_çd² + 3τ_bd²) = √({s_cd}² + 3·{tau_m}²) = {fmt(st.sigma_mean * MPA)} MPa")
        out(f"    σ_vg = √((σ_eg + σ_çg)² + 3τ_bg²) = √(({s_eg} + {s_cg})² + 3·{tau_a}²) = "
            f"{fmt(st.sigma_amplitude * MPA)} MPa")
    else:
        out(f"    σ_vm = √3·τ_bd = √3·{tau_m} = {fmt(st.sigma_mean * MPA)} MPa")
        out(f"    σ_vg = √(σ_eg² + 3τ_bg²) = √({s_eg}² + 3·{tau_a}²) = {fmt(st.sigma_amplitude * MPA)} MPa")
    if (f := sec.factors) is not None:
        bending, torsion = f"{fmt(f.bending, 3)}·{s_eg}", f"3·({fmt(f.torsion, 3)}·{tau_a})²"
        if st.axial_amplitude > 0:
            out("    σ_vg,k = √((βk_e·σ_eg + βk_ç·σ_çg)² + 3·(βk_b·τ_bg)²)")
            bending = f"{bending} + {fmt(f.axial, 3)}·{fmt(st.axial_amplitude * MPA)}"
        else:
            out("    σ_vg,k = √((βk_e·σ_eg)² + 3·(βk_b·τ_bg)²)")
        out(f"           = √(({bending})² + {torsion}) = {fmt(st.notch_amplitude * MPA)} MPa")
    s_ed, s_eak = fat.material.fatigue_strength * MPA, fat.material.bending_yield * MPA
    t1 = s_ed - st.sigma_mean * MPA * (1 - TAN36)
    t2 = s_eak - st.sigma_mean * MPA
    out("    σ_ed' = min[σ_eD − σ_vm·(1 − tan36°), σ_eAk − σ_vm]")
    out(f"          = min[{fmt(s_ed, 1)} − {fmt(st.sigma_mean * MPA)}·(1 − {fmt(TAN36, 4)}), "
        f"{fmt(s_eak, 1)} − {fmt(st.sigma_mean * MPA)}]")
    out(f"          = min[{fmt(t1)}, {fmt(t2)}] = {fmt(st.smith * MPA)} MPa")
    warn = "  (tablo dışı, uç değer)" if st.b0.out_of_range else ""
    out(f"    b0(d = {fmt(d * MM, 1)} mm) = {fmt(st.b0.value, 4)}{warn}")
    if st.no_fatigue:
        out("    S_yorulma: σ_vg = 0 → yorulma yok (S = ∞)")
    elif st.smith <= 0:
        out("    S_yorulma: σ_ed' ≤ 0 → kesit yorulmaya karşı YETERSİZ (S = 0)")
    elif sec.factors is not None:
        out("    S_yorulma = σ_ed'·b0·b1/σ_vg,k")
        out(f"              = {fmt(st.smith * MPA)}·{fmt(st.b0.value, 4)}·{fmt(b1, 4)}/{fmt(st.notch_amplitude * MPA)}"
            f" = {fmt_safety(st.safety_fatigue)}")
    else:
        out("    S_yorulma = σ_ed'·b0·b1/(βk·σ_vg)")
        out(f"              = {fmt(st.smith * MPA)}·{fmt(st.b0.value, 4)}·{fmt(b1, 4)}/"
            f"({fmt(sec.section.beta_k, 3)}·{fmt(st.sigma_amplitude * MPA)}) = {fmt_safety(st.safety_fatigue)}")
    c = st.yield_case
    bending = fmt(bending_stress(c.moment, d) * MPA)
    if not axial and c.ratio == 1 and bending == s_eg:       # belirleyici durumun σ_e'si σ_eg'den küçük olabilir
        out("    S_akma = Re/√(σ_eg² + 3τ²), tam torkla")
        out(f"           = {fmt(inp.yield_strength * MPA, 1)}/√({s_eg}² + 3·{tau}²) = {fmt_safety(st.safety_yield)}")
    else:
        total = f"({bending} + {fmt(axial_stress(c.axial, d) * MPA)})" if axial else bending
        when = "tam torkla" if c.ratio == 1 else f"{ratio_name(c.ratio)} iken"
        out(f"    S_akma = Re/√({'(σ_e + σ_ç)²' if axial else 'σ_e²'} + 3τ²), {when}")
        out(f"           = {fmt(inp.yield_strength * MPA, 1)}/√({total}² + "
            f"3·{fmt(torsion_equivalent_stress(c.torque, d) / SQRT3 * MPA)}²) = {fmt_safety(st.safety_yield)}")
    if side.required is not None:
        out(f"    Gerekli çap (S_yorulma ≥ {fmt(inp.safety_factor)} ve S_akma ≥ {fmt(inp.safety_factor)}): "
            f"{fmt(side.required * MM)} mm")


def governing_ratio(sec: SectionResult) -> float:
    """Kesitin emniyetini belirleyen yük durumunun r'si."""
    g = sec.governing
    if g.stress is None:
        return 1.0
    return g.bending_case.ratio if g.stress.safety_fatigue <= g.stress.safety_yield else g.stress.yield_case.ratio


def governing_note(fres: FatigueResult) -> str | None:
    """Emniyeti tam tork dışındaki bir durumun belirlediği kesitler; yoksa None."""
    found = [f"{s.section.name} ({ratio_name(governing_ratio(s))})" for s in fres.sections if governing_ratio(s) != 1]
    return f"Belirleyici yük durumu tam tork olmayan kesitler: {', '.join(found)}." if found else None


def step_diameter_text(diameter: float, profile) -> str:
    """Kademenin çapı [mm]; kamalı kademede profiliyle: '42 (8×36×42)'."""
    return num_mm(diameter) if profile is None else f"{num_mm(diameter)} ({profile.name})"


def diameter_note(inp: ShaftInput) -> str | None:
    """Kritik kesit tablolarının altındaki not; kamalı kademe yoksa None."""
    return SPLINE_DIAMETER_NOTE if inp.splines else None


def _diameter_source(sec: SectionResult) -> str:
    """Kesitteki çapın nereden geldiği: ' (kademe geçişi: küçük çap)', ' (kamalı kademe: iç çap)'."""
    notes = (["kademe geçişi: küçük çap"] if sec.on_step_boundary else []) + \
        (["kamalı kademe: iç çap"] if sec.profile is not None else [])
    return f" ({'; '.join(notes)})" if notes else ""


def print_fatigue_report(inp: ShaftInput, fres: FatigueResult, out: Callable[[str], None] = print,
                         final: bool = True, details_only: bool = False) -> None:
    """details_only=True: özet tablo, uyarılar ve sonuç yazılmaz (PDF bunları ayrıca gösterir).
    final=False: sonraki aşama genel sonucu yazacağı için burada '2. AŞAMA SONUCU' yazılır."""
    fat = inp.fatigue
    assert fat is not None
    m = fat.material

    out("")
    out("=" * 64)
    out("2. AŞAMA – KADEMELİ MİL, YORULMA VE AKMA KONTROLÜ")
    out("=" * 64)
    out(f"σ_eD = {fmt(m.fatigue_strength * MPA, 1)} MPa, σ_eAk = {fmt(m.bending_yield * MPA, 1)} MPa, "
        f"Rm = {fmt(m.tensile_strength * MPA, 1)} MPa, Re = {fmt(inp.yield_strength * MPA, 1)} MPa, "
        f"τ_em = {fmt(m.shear_allowable * MPA, 1)} MPa")
    out(f"Yüzey: {SURFACE_NAMES[fat.surface]}, hedef S = {fmt(inp.safety_factor)}")
    out(f"Burulma: {torsion_name(fat.torque_ratio, 'özel oran')}; R = Tmin/Tmax = {num(fat.torque_ratio)}")
    out("Kademeler: " + "; ".join(f"{num_mm(s.start)}…{num_mm(s.end)} mm Ø{step_diameter_text(s.diameter, p)}"
                                  for s, p in step_profiles(inp)))

    _heading(out, "1. Ön çap (yalnız burulma)")
    torque = torque_from_power(inp.power, inp.omega)
    out("d = [16T/(π·τ_em)]^(1/3)")
    out(f"  = [16·{fmt(torque, 3)}/(π·{fmt(m.shear_allowable * MPA, 1)}·10⁶)]^(1/3)")
    out(f"  = {fmt(fres.pre_diameter, 5)} m = {fmt(fres.pre_diameter * MM)} mm")

    _heading(out, "2. Yüzey faktörü")
    warn = "  (tablo dışı, uç değer)" if fres.b1.out_of_range else ""
    out(f"b1({SURFACE_NAMES[fat.surface]}, Rm = {fmt(m.tensile_strength * MPA, 0)} MPa) = "
        f"{fmt(fres.b1.value, 4)}{warn}")

    axial = any(c.axial for sec in fres.sections for side in sec.sides for c in side.cases)
    _heading(out, "3. Kritik kesitler")
    if axial:
        out("N₁: tam torktaki, N_R: r = R iken eksenel kuvvet (çekme artı).")
    if any(sec.factors is not None for sec in fres.sections):
        out(AUTO_NOTE)
    for sec in fres.sections:
        s = sec.section
        out("")
        out(f"■ {s.name} – x = {fmt(s.x * MM, 1)} mm, çentik: {s.notch}")
        out(f"  d = {fmt(sec.diameter * MM, 1)} mm{_diameter_source(sec)}")
        if sec.factors is not None:
            _print_factors(out, inp, sec)
        elif s.alpha_k is not None:
            out(f"  βk = 1 + ηk·(αk − 1) = 1 + {fmt(s.eta_k, 3)}·({fmt(s.alpha_k, 3)} − 1) = {fmt(s.beta_k, 3)}")
        else:
            out(f"  βk = {fmt(s.beta_k, 3)}")
        if len(sec.sides) > 1:
            out(f"  {_jumping(sec)} bu kesitte sıçrama yapıyor; x⁻ ve x⁺ ayrı hesaplanıyor.")
        for side in sec.sides:
            _print_side(out, inp, sec, side, fres.b1.value, axial)
        if sec.status == STATUS_UNLOADED:
            out(f"  Sonuç: YÜKSÜZ (M = 0, T = 0{', N = 0' if axial else ''}); gerekli çap aranmadı.")
            continue
        if len(sec.sides) > 1:
            out(f"  Elverişsiz taraf: {_side_text(sec.governing.side)} "
                f"(min S = {fmt_safety(sec.governing.safety)}); gerekli çap iki tarafın büyüğü.")
        if governing_ratio(sec) != 1:
            out(f"  Belirleyici yük durumu: {ratio_name(governing_ratio(sec))}")
        out(f"  Sonuç: gerekli d = {fmt(sec.required_diameter * MM)} mm, mevcut d = {fmt(sec.diameter * MM, 1)} mm "
            f"→ {sec.status}")

    if details_only:
        return
    _heading(out, "4. Özet")
    print_summary_table(fres, out, 14 if inp.basic else max(14, *(len(s.section.name) for s in fres.sections)))
    for note in (diameter_note(inp), governing_note(fres)):
        if note is not None:
            out(note)

    warnings = list(fres.table_warnings)
    if warnings:
        out("")
        out("Uyarılar:")
        for w in warnings:
            out(f"  • {w}")
    if fres.coverage_warnings:
        out("")
        out("!" * 64)
        out("!! KAPSAM UYARISI: bazı kontrol edilmesi gereken kesitler eksik")
        for w in fres.coverage_warnings:
            out(f"!!  • {w}")
        out("!" * 64)
    out("")
    label = "GENEL SONUÇ" if final else "2. AŞAMA SONUCU"
    out(f"{label}: {fres.overall_status}")
    out(f"Not: {torsion_note(fat.torque_ratio)}")


def print_summary_table(fres: FatigueResult, out: Callable[[str], None] = print, width: int = 14) -> None:
    """width: kesit adı sütununun genişliği; daha uzun adlar kısaltılır."""
    beta = max(5, *(len(beta_text(sec)) for sec in fres.sections))
    header = (f"{'x [mm]':>8} {'Kesit':<{width}} {'d [mm]':>6} {'βk':>{beta}} {'σ_vg':>7} {'σ_vm':>7} {'σ_ed′':>7} "
              f"{'b0':>6} {'b1':>5} {'S_yor.':>12} {'S_akma':>7} {'d_ger [mm]':>10}  Durum")
    out(header)
    out(f"{'':8} {'':{width}} {'':6} {'':{beta}} {'[MPa]':>7} {'[MPa]':>7} {'[MPa]':>7}")
    for sec in fres.sections:
        g = sec.governing
        x = f"{fmt(sec.section.x * MM, 1)}{side_label(g.side) if len(sec.sides) > 1 else ''}"
        name = sec.section.name[:width]
        if g.stress is None:
            out(f"{x:>8} {name:<{width}} {fmt(sec.diameter * MM, 1):>6} {beta_text(sec):>{beta}} "
                f"{'–':>7} {'–':>7} {'–':>7} {'–':>6} {fmt(fres.b1.value):>5} {'–':>12} {'–':>7} {'–':>10}  {sec.status}")
            continue
        st = g.stress
        s_f = "yorulma yok" if st.no_fatigue else fmt_safety(st.safety_fatigue)
        out(f"{x:>8} {name:<{width}} {fmt(sec.diameter * MM, 1):>6} {beta_text(sec):>{beta}} "
            f"{fmt(st.sigma_amplitude * MPA):>7} {fmt(st.sigma_mean * MPA):>7} {fmt(st.smith * MPA):>7} "
            f"{fmt(st.b0.value, 3):>6} {fmt(fres.b1.value):>5} {s_f:>12} {fmt_safety(st.safety_yield):>7} "
            f"{fmt(sec.required_diameter * MM):>10}  {sec.status}")


SECTION_COLUMNS = ("x", "Kesit", "d", "βk", "σ_vg", "σ_vm", "σ_ed'", "b0", "S_yorulma", "S_akma", "d_ger", "Durum")


def section_rows(fres: FatigueResult) -> list[list[str]]:
    """SECTION_COLUMNS sırasıyla kritik kesit satırları (PDF ve arayüz; gerilmeler MPa, çaplar mm)."""
    rows = []
    for s in fres.sections:
        g = s.governing
        x = f"{fmt(s.section.x * MM, 1)}{side_label(g.side) if len(s.sides) > 1 else ''}"
        head = [x, s.section.name, f"{s.diameter * MM:g}".replace(".", ","), beta_text(s)]
        if g.stress is None:
            rows.append(head + ["–"] * 7 + [s.status])
            continue
        st = g.stress
        rows.append(head + [
            fmt(st.sigma_amplitude * MPA), fmt(st.sigma_mean * MPA), fmt(st.smith * MPA), fmt(st.b0.value, 3),
            "yorulma yok" if st.no_fatigue else fmt_safety(st.safety_fatigue), fmt_safety(st.safety_yield),
            fmt(s.required_diameter * MM), s.status])
    return rows

"""3. aşama terminal raporu: rulmanlar, mil-göbek bağlantıları, montaj, çakışma, omuzlar, parça listesi, genel sonuç."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

from .assembly import SIDE_BOTH, AxialSupport, num_mm
from .bearings import (
    BEARING_KIND_NAMES,
    RADIAL_FACTOR,
    STATIC_LIMITS,
    TOO_MUCH_AXIAL,
    BearingResult,
    Candidate,
    EquivalentLoad,
)
from .elements import axial_text
from .fatigue import STATUS_FAIL, FatigueResult, axial_stress, bending_stress, torsion_equivalent_stress
from .fatigue_report import fmt_safety
from .input_loader import DEFAULT_CATALOG
from .keys import KeyResult
from .models import ShaftInput
from .press_fit import FitCandidate, PressFitResult
from .report import (
    case_note,
    fmt,
    key_axial_note,
    key_torsion_note,
    num,
    ratio_name,
    spline_axial_note,
    spline_torsion_note,
)
from .selection import CarriedAxial, SelectionResult
from .spline import CENTERING_NAMES, SplineCheck, SplineResult
from .stiffness import StiffnessResult, sci

MM = 1e3
UM = 1e6
MPA = 1e-6
LIFE_ROOTS = {"ball": "^(1/3)", "roller": "^(3/10)"}      # C_gerekli = P·L^(1/p)
LIFE_POWERS = {"ball": "³", "roller": "^(10/3)"}          # L = (C/P)^p


def _heading(out: Callable[[str], None], text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


def fmt_int(value: float) -> str:
    """Binlik ayırıcı nokta: 214103 → 214.103."""
    if math.isinf(value):
        return "∞"
    return f"{value:,.0f}".replace(",", ".")


def _candidate_text(c: Candidate) -> str:
    s = c.spec
    fit = "sığar" if c.fits else "sığmaz"
    strong = TOO_MUCH_AXIAL if c.c_required is None else "C yeter" if c.strong_enough else "C yetmez"
    strong += "" if c.static_ok else ", s0 yetmez"
    f0 = f", f0 = {num(s.f0)}" if c.dynamic is None or c.dynamic.load.axial else ""
    return (f"{s.name:<6} {fmt(s.bore * MM, 0)}×{fmt(s.outer * MM, 0)}×{fmt(s.width * MM, 0)} mm, "
            f"C = {fmt(s.dynamic_load / 1e3, 2)} kN, C0 = {fmt(s.static_load / 1e3, 2)} kN{f0} → {fit}, {strong}")


def _print_equivalent(out, c: Candidate, v: EquivalentLoad, b: BearingResult) -> None:
    """Bir adayın eşdeğer dinamik yük adımları."""
    fr, fa = v.load.radial, v.load.axial
    if fa == 0:
        out(f"           P = Fr = {fmt(v.p)} N{case_note(v.load.ratio)}")
    else:
        out(f"           q = f0·Fa/C0 = {num(c.spec.f0)}·{fmt(fa)}/{fmt(c.spec.static_load, 0)} = {fmt(v.q, 4)} → "
            f"e = {fmt(v.e, 4)}{case_note(v.load.ratio)}")
        share = f"Fa/Fr = {fmt(fa / fr, 4)}" if fr else "Fr = 0"
        if v.combined:
            out(f"           {share}{' > e' if fr else ''} → X = {fmt(RADIAL_FACTOR)}, Y = {fmt(v.y, 4)}")
            out(f"           P = max(Fr, X·Fr + Y·Fa) = max({fmt(fr)}; {fmt(RADIAL_FACTOR)}·{fmt(fr)} + "
                f"{fmt(v.y, 4)}·{fmt(fa)}) = {fmt(v.p)} N")
        else:
            out(f"           {share} ≤ e → X = 1, Y = 0, P = Fr = {fmt(v.p)} N")
    out(f"           C_gerekli = P·L^(1/3) = {fmt(v.p)}·{fmt(b.life_mrev, 1)}^(1/3) = {fmt(c.c_required, 0)} N")


def _print_selected(out, b: BearingResult) -> None:
    why = "dış çapı en küçük uygun rulman" if b.chosen.static_ok else "s0'ı yeten rulman yok, C0'ı en büyük olan"
    out(f"  Seçilen: {b.selected.name} ({why})")


def _print_axial_bearing(out, b: BearingResult, speed_rpm: float) -> None:
    """Sabit yatağın bileşik yük adımları: P ve P0 her aday için ayrı."""
    out("  Sabit yatak: eksenel kuvvetin tamamını bu yatak alır.")
    for load in b.loads:
        when = f"{ratio_name(load.ratio)}: " if len(b.loads) > 1 else ""
        out(f"  {when}Fr = bileşke tepki = {fmt(load.radial)} N, Fa = |Σ Fx| = {fmt(load.axial)} N")
    out("  Adaylar (iç çap uyan, dış çapa göre):")
    for c in b.candidates:
        out(f"    {_candidate_text(c)}")
        if c.dynamic is not None:
            _print_equivalent(out, c, c.dynamic, b)
    if b.selected is None:
        return
    s, chosen = b.selected, b.chosen
    v, w = chosen.dynamic, chosen.static
    _print_selected(out, b)
    out("  Lh = (C/P)³·10⁶/(60n)")
    out(f"     = ({fmt(s.dynamic_load, 0)}/{fmt(v.p)})³·10⁶/(60·{fmt(speed_rpm, 1)}) = {fmt_int(b.life_hours)} saat")
    out(f"  P0 = max(Fr, 0,6·Fr + 0,5·Fa) = max({fmt(w.load.radial)}; 0,6·{fmt(w.load.radial)} + "
        f"0,5·{fmt(w.load.axial)}) = {fmt(w.p0)} N{case_note(w.load.ratio)}")
    out(f"  s0 = C0/P0 = {fmt(s.static_load, 0)}/{fmt(w.p0)} = {fmt(b.s0)}")


def _print_radial_bearing(out, b: BearingResult, speed_rpm: float) -> None:
    out("  Adaylar (iç çap uyan, dış çapa göre):")
    for c in b.candidates:
        out(f"    {_candidate_text(c)}")
    if b.selected is None:
        return
    s, power = b.selected, LIFE_POWERS[b.kind]
    _print_selected(out, b)
    if not b.unloaded:
        out(f"  Lh = (C/F){power}·10⁶/(60n)")
        out(f"     = ({fmt(s.dynamic_load, 0)}/{fmt(b.force)}){power}·10⁶/(60·{fmt(speed_rpm, 1)}) = "
            f"{fmt_int(b.life_hours)} saat")
        out("  s0 = C0/F")
        out(f"     = {fmt(s.static_load, 0)}/{fmt(b.force)} = {fmt(b.s0)}")
    for text in b.warnings:
        out(f"  UYARI: {text}")


def _print_bearing(out, b: BearingResult, speed_rpm: float, life_hours: float, mount: str | None) -> None:
    out("")
    out(f"■ Yatak {b.label} – x = {fmt(b.x * MM, 1)} mm, kademe {num_mm(b.seat.start)}…"
        f"{num_mm(b.seat.end)} mm, iç çap d = {num_mm(b.seat.diameter)} mm")
    if b.has_axial:
        pass
    elif b.unloaded:
        out("  F = 0 N → yüksüz yatak; C_gerekli = 0, ömür ve s0 sonsuz.")
    else:
        out(f"  F = bileşke tepki = {fmt(b.force)} N{case_note(b.governing_load.ratio)}")
    out("  L = 60·n·Lh/10⁶")
    out(f"    = 60·{fmt(speed_rpm, 1)}·{fmt_int(life_hours)}/10⁶ = {fmt(b.life_mrev, 1)} milyon devir")
    if b.has_axial:
        _print_axial_bearing(out, b, speed_rpm)
    else:
        root = LIFE_ROOTS[b.kind]
        out(f"  C_gerekli = F·L{root}")
        out(f"            = {fmt(b.force)}·{fmt(b.life_mrev, 1)}{root} = {fmt(b.c_required, 0)} N")
        _print_radial_bearing(out, b, speed_rpm)
    if b.selected is None:
        out(f"  Seçim yok → {b.status}: {'; '.join(b.reasons)}")
        return
    out(f"  Montaj: {mount or 'monte edilemez'}")
    tail = f" ({'; '.join(b.reasons)})" if b.reasons else ""
    if mount is None:
        out(f"  Seçim sonucu: {b.status}{tail}; montaj: {STATUS_FAIL}")
    else:
        out(f"  Sonuç: {b.status}{tail}")


def _print_key(out, k: KeyResult) -> None:
    sz = k.size
    out("")
    out(f"■ {k.spec.name} – {k.element.lower()}, x = {fmt(k.x * MM, 1)} mm, d = {num_mm(k.diameter)} mm, "
        f"form {k.spec.form}, göbek {num_mm(k.spec.hub_width)} mm "
        f"({fmt(k.hub_start * MM, 1)}…{fmt(k.hub_end * MM, 1)} mm)")
    out(f"  Tablo ({fmt(sz.d_low * MM, 0)} < d ≤ {fmt(sz.d_high * MM, 0)}): b×h = {fmt(sz.b * MM, 0)}×"
        f"{fmt(sz.h * MM, 0)}, t1 = {fmt(sz.t1 * MM, 1)}, t2 = {fmt(sz.t2 * MM, 1)}, "
        f"L = {fmt(sz.l_min * MM, 0)}–{fmt(sz.l_max * MM, 0)} mm")
    two_t = 2 * k.torque
    d = k.diameter
    out(f"  2T = {fmt(two_t, 3)} N·m")
    out(f"  l_mil   = 2T/(d·t1·p_mil)   = {fmt(two_t, 3)}/({fmt(d, 3)}·{fmt(sz.t1, 4)}·"
        f"{fmt(k.spec.p_shaft_allow * MPA, 0)}·10⁶) = {fmt(k.l_shaft * MM)} mm")
    out(f"  l_göbek = 2T/(d·t2·p_göbek) = {fmt(two_t, 3)}/({fmt(d, 3)}·{fmt(sz.t2, 4)}·"
        f"{fmt(k.spec.p_hub_allow * MPA, 0)}·10⁶) = {fmt(k.l_hub * MM)} mm")
    out(f"  l_kesme = 2T/(d·b·τ)        = {fmt(two_t, 3)}/({fmt(d, 3)}·{fmt(sz.b, 4)}·"
        f"{fmt(k.spec.tau_allow * MPA, 0)}·10⁶) = {fmt(k.l_shear * MM)} mm")
    out(f"  l = max = {fmt(k.l_required * MM)} mm")
    if k.spec.form == "A":
        out(f"  L = l + b = {fmt(k.l_required * MM)} + {fmt(sz.b * MM, 0)} = {fmt(k.length_calc * MM)} mm (form A)")
    else:
        out(f"  L = l = {fmt(k.length_calc * MM)} mm (form B)")
    if k.length_target > k.length_calc:
        out(f"  L < Lmin → L = Lmin = {fmt(k.length_target * MM, 0)} mm")
    if k.length is None:
        out(f"  Sonuç: {k.status} ({'; '.join(k.reasons)})")
        return
    out(f"  Standart boy: L = {fmt(k.length * MM, 0)} mm "
        f"(Lmax = {fmt(sz.l_max * MM, 0)} mm, göbek = {num_mm(k.spec.hub_width)} mm)")
    l_eff = k.length - sz.b if k.spec.form == "A" else k.length
    out(f"  Gerçek değerler (taşıyıcı boy l = {fmt(l_eff * MM, 0)} mm):")
    out(f"    p_mil   = 2T/(d·t1·l) = {fmt(k.p_shaft * MPA)} MPa ≤ {fmt(k.spec.p_shaft_allow * MPA, 0)} MPa")
    out(f"    p_göbek = 2T/(d·t2·l) = {fmt(k.p_hub * MPA)} MPa ≤ {fmt(k.spec.p_hub_allow * MPA, 0)} MPa")
    out(f"    τ       = 2T/(d·b·l)  = {fmt(k.tau * MPA)} MPa ≤ {fmt(k.spec.tau_allow * MPA, 0)} MPa")
    tail = f" ({'; '.join(k.reasons)})" if k.reasons else ""
    out(f"  Sonuç: {k.status}{tail}")


def _fit_limits(c: FitCandidate) -> str:
    return f"{fmt(c.u_min * UM, 0)}…{fmt(c.u_max * UM, 0)}"


def _missing(p: PressFitResult, c: FitCandidate) -> str:
    """Geçmenin yetmediği emniyetler: 'kayma', 'göbek, mil'."""
    s = p.spec
    found = [name for name, value, limit in (("kayma", c.slip_safety, s.slip_safety), ("göbek", c.hub_safety, s.yield_safety),
                                             ("mil", c.shaft_safety, s.yield_safety)) if value < limit * (1 - 1e-12)]
    return ", ".join(found) or "–"


def _print_rotation(out, p: PressFitResult) -> None:
    s, w = p.spec, fmt(p.omega, 3)
    a, c = fmt(p.diameter / 2, 5), fmt(s.hub_outer / 2, 5)
    nu, nu_m = num(s.hub_poisson), "0,3"
    out(f"  Dönme kaybı (ω = {w} rad/s, a = d/2, c = D_G/2; metre ve pascal ile):")
    out("    u_G = ρ_G·ω²·a·[(1 − ν_G)·a² + (3 + ν_G)·c²]/(4·E_G)")
    out(f"        = {num(s.hub_density)}·{w}²·{a}·[(1 − {nu})·{a}² + (3 + {nu})·{c}²]/(4·{num(s.hub_e / 1e9)}·10⁹)")
    out(f"        = {sci(p.hub_growth)} m")
    out("    u_M = ρ_M·ω²·a³·(1 − ν_M)/(4·E_M)")
    out(f"        = {num(p.shaft.density)}·{w}²·{a}³·(1 − {nu_m})/(4·{num(p.shaft.e_modulus / 1e9)}·10⁹) = "
        f"{sci(p.shaft_growth)} m")
    out(f"    ΔU_ω = 2·(u_G − u_M) = 2·({sci(p.hub_growth)} − {sci(p.shaft_growth)}) = {fmt(p.rotation_loss * UM, 4)} µm")


def _print_fit_table(out, p: PressFitResult) -> None:
    z = p.zone
    out(f"  Geçmeler ({num_mm(z.d_low)} < d ≤ {num_mm(z.d_high)} mm; U [µm], p [MPa], t [°C], F_pres [kN]):")
    out(f"    {'Geçme':<6} {'U_min…U_maks':>12} {'p_min':>8} {'S_kayma':>8} {'p_maks':>8} {'S_göbek':>8} {'S_mil':>8} "
        f"{'t':>6} {'F_pres':>8}  Yetmeyen")
    for c in p.candidates:
        out(f"    {c.name:<6} {_fit_limits(c):>12} {fmt(c.p_min * MPA):>8} {fmt_safety(c.slip_safety):>8} "
            f"{fmt(c.p_max * MPA):>8} {fmt_safety(c.hub_safety):>8} {fmt_safety(c.shaft_safety):>8} "
            f"{fmt(c.temperature, 0):>6} {fmt(c.press_force / 1e3):>8}  {_missing(p, c)}")


def _print_chosen(out, p: PressFitResult, c: FitCandidate) -> None:
    s, z = p.spec, p.zone
    d, b, q, k = num_mm(p.diameter), num_mm(s.hub_width), fmt(p.diameter / s.hub_outer, 4), sci(p.compliance * 1e6, 4)
    lost, mu = fmt(p.roughness_loss * UM), num(s.friction)
    why = "elle seçildi" if s.fit is not None else "S_kayma ≥ k olan en gevşek geçme"
    out(f"  Seçilen: {c.name} ({why})")
    ei, it7, it6 = (fmt(v * UM, 0) for v in (c.lower, z.it7, z.it6))
    u_min, u_max = fmt(c.u_min * UM, 0), fmt(c.u_max * UM, 0)
    out(f"    U_min = ei − IT7 = {ei} − {it7} = {u_min} µm, U_maks = ei + IT6 = {ei} + {it6} = {u_max} µm")
    remains = f"{u_min} − {lost} − {fmt(p.rotation_loss * UM, 4)}"
    out(f"    Z_min = U_min − G − ΔU_ω = {f'max(0; {remains})' if not c.z_min else remains} = {fmt(c.z_min * UM, 3)} µm")
    out(f"    p_min = Z_min/(d·K) = {fmt(c.z_min * MM, 6)}/({d}·{k}) = {fmt(c.p_min * MPA)} MPa")
    out(f"    S_kayma = π·d·b·μ·p_min/F = π·{d}·{b}·{mu}·{fmt(c.p_min * MPA)}/{fmt(p.force)} = {fmt_safety(c.slip_safety)}")
    remains = f"{u_max} − {lost}"
    out(f"    Z_maks = U_maks − G = {f'max(0; {remains})' if not c.z_max else remains} = {fmt(c.z_max * UM, 3)} µm "
        "(mil dururken, dönme kaybı yok)")
    out(f"    p_maks = Z_maks/(d·K) = {fmt(c.z_max * MM, 6)}/({d}·{k}) = {fmt(c.p_max * MPA)} MPa")
    if not c.p_max:
        out("    p_maks = 0 → göbekte ve milde geçmeden gelen gerilme yok.")
    else:
        out("    σ_göbek = p_maks·√(3 + Q⁴)/(1 − Q²)")
        out(f"            = {fmt(c.p_max * MPA)}·√(3 + {q}⁴)/(1 − {q}²) = {fmt(c.hub_stress * MPA)} MPa")
        out(f"    S_göbek = Re_göbek/σ_göbek = {num(s.hub_yield * MPA)}/{fmt(c.hub_stress * MPA)} = {fmt_safety(c.hub_safety)}")
    if (load := c.shaft_load) is not None and c.shaft_stress:
        v, when = load.case, "tam torkta" if load.case.ratio == 1 else f"{ratio_name(load.case.ratio)} iken"
        s_e, s_c = fmt(bending_stress(v.moment, p.diameter) * MPA), fmt(axial_stress(v.axial, p.diameter) * MPA)
        tau = fmt(torsion_equivalent_stress(v.torque, p.diameter) / math.sqrt(3.0) * MPA)
        out(f"    Milde en elverişsiz yer: {load.place}, x = {fmt(load.x * MM, 1)} mm, {when}")
        out(f"      σ_e = {s_e} MPa, σ_ç = {s_c} MPa, τ = {tau} MPa (d = {d} mm)")
        out("    σ_mil = √((σ_e + |σ_ç| + p_maks)² + 3τ²)")
        out(f"          = √(({s_e} + {s_c} + {fmt(c.p_max * MPA)})² + 3·{tau}²) = {fmt(c.shaft_stress * MPA)} MPa")
        out(f"    S_mil = Re/σ_mil = {num(p.shaft.yield_strength * MPA)}/{fmt(c.shaft_stress * MPA)} = "
            f"{fmt_safety(c.shaft_safety)}")
    out("  Montaj:")
    out("    Göbek sıcaklığı t = 20 + (U_maks + d/1000)/(α_G·d)")
    out(f"                      = 20 + ({fmt(c.u_max * MM, 3)} + {d}/1000)/({num(s.hub_expansion * 1e6)}·10⁻⁶·{d}) = "
        f"{fmt(c.temperature, 1)} °C")
    for kind, text in (("UYARI", p.heat_warning), ("Not", p.heat_note)):
        if text is not None:
            out(f"    {kind}: {text}")
    out(f"    Presleme kuvveti F_pres = π·d·b·μ·p_maks = π·{d}·{b}·{mu}·{fmt(c.p_max * MPA)} = {fmt(c.press_force, 0)} N "
        f"= {fmt(c.press_force / 1e3)} kN")


def _print_press_fit(out, p: PressFitResult, mount: str | None) -> None:
    s = p.spec
    d, b = num_mm(p.diameter), num_mm(s.hub_width)
    q = fmt(p.diameter / s.hub_outer, 4)
    out("")
    out(f"■ {s.name} – {p.element.lower()}, x = {fmt(p.x * MM, 1)} mm, d = {d} mm, göbek {b} mm "
        f"({fmt(p.hub_start * MM, 1)}…{fmt(p.hub_end * MM, 1)} mm)")
    out(f"  Göbek dış çapı D_G = {num_mm(s.hub_outer)} mm, μ = {num(s.friction)}")
    out(f"  İstenen: S_kayma ≥ k = {num(s.slip_safety)}, S_göbek ve S_mil ≥ {num(s.yield_safety)}")
    out("  F = √((2T/d)² + Fa²)")
    out(f"    = √((2·{fmt(p.torque, 3)}/{fmt(p.diameter, 4)})² + {fmt(p.axial)}²) = {fmt(p.force)} N")
    e_g, e_m = num(s.hub_e * MPA), num(p.shaft.e_modulus * MPA)
    out(f"  Q = d/D_G = {d}/{num_mm(s.hub_outer)} = {q}")
    out("  K = (1/E_G)·[(1 + Q²)/(1 − Q²) + ν_G] + (1/E_M)·(1 − ν_M)")
    out(f"    = (1/{e_g})·[(1 + {q}²)/(1 − {q}²) + {num(s.hub_poisson)}] + (1/{e_m})·(1 − 0,3) = "
        f"{sci(p.compliance * 1e6, 4)} 1/MPa")
    out(f"  Pürüz kaybı G = 0,8·(Rz_mil + Rz_göbek) = 0,8·({num(s.rz_shaft * UM)} + {num(s.rz_hub * UM)}) = "
        f"{fmt(p.roughness_loss * UM)} µm")
    _print_rotation(out, p)
    out("  Gereken:")
    out(f"    p_ger = k·F/(π·d·b·μ) = {num(s.slip_safety)}·{fmt(p.force)}/(π·{d}·{b}·{num(s.friction)}) = "
        f"{fmt(p.p_required * MPA, 3)} MPa")
    out(f"    Z_ger = p_ger·d·K = {fmt(p.p_required * MPA, 3)}·{d}·{sci(p.compliance * 1e6, 4)} = {fmt(p.z_required * MM, 6)} mm = "
        f"{fmt(p.z_required * UM, 3)} µm")
    out(f"    U_ger = Z_ger + G + ΔU_ω = {fmt(p.z_required * UM, 3)} + {fmt(p.roughness_loss * UM)} + "
        f"{fmt(p.rotation_loss * UM, 4)} = {fmt(p.u_required * UM, 3)} µm")
    _print_fit_table(out, p)
    if p.chosen is None:
        out(f"  Seçim yok → {p.status}: {'; '.join(p.reasons)}")
        return
    _print_chosen(out, p, p.chosen)
    out(f"    Takılacağı uç: {mount or 'monte edilemez'}")
    tail = f" ({'; '.join(p.reasons)})" if p.reasons else ""
    if mount is None:
        out(f"  Seçim sonucu: {p.status}{tail}; montaj: {STATUS_FAIL}")
    else:
        out(f"  Sonuç: {p.status}{tail}")


def _print_spline_check(out, s: SplineResult, c: SplineCheck) -> None:
    p, b, k, limit = c.profile, num_mm(s.spec.hub_width), num(s.share), num(s.spec.p_allow * MPA)
    d, big, h, force = num_mm(p.inner), num_mm(p.outer), num_mm(p.height), fmt(c.force)
    out(f"  Profil (ISO 14, {p.series}): z×d×D = {p.name}, kama genişliği B = {num_mm(p.width)} mm")
    out(f"    r_m = (d + D)/4 = ({d} + {big})/4 = {num_mm(p.mean_radius)} mm")
    out(f"    h = (D − d)/2 = ({big} − {d})/2 = {h} mm")
    out(f"    Ft = T/r_m = {fmt(s.torque, 3)}/({num_mm(p.mean_radius)}·10⁻³) = {force} N")
    out(f"    p = Ft/(h·b·z·k) = {force}/({h}·{b}·{p.teeth}·{k}) = {fmt(c.pressure * MPA)} MPa "
        f"{'≤' if c.status != STATUS_FAIL else '>'} {limit} MPa")
    out(f"    l_ger = Ft/(h·z·k·p_em) = {force}/({h}·{p.teeth}·{k}·{limit}) = {fmt(c.required_length * MM)} mm "
        f"{'≤' if c.status != STATUS_FAIL else '>'} b = {b} mm")


def _print_spline(out, s: SplineResult, mount: str | None) -> None:
    out("")
    out(f"■ {s.spec.name} – {s.element.lower()}, x = {fmt(s.x * MM, 1)} mm, D = {num_mm(s.seat.diameter)} mm, göbek "
        f"{num_mm(s.spec.hub_width)} mm ({fmt(s.hub_start * MM, 1)}…{fmt(s.hub_end * MM, 1)} mm)")
    out(f"  Kamalar kademe boyunca açılır: {num_mm(s.seat.start)}…{num_mm(s.seat.end)} mm")
    out(f"  Merkezleme: {CENTERING_NAMES[s.spec.centering]}; yükü taşıyan kamaların payı k = {num(s.share)}")
    if len(s.tried) > 1:
        out(f"  D = {num_mm(s.seat.diameter)} mm'de iki profil var; {s.tried[0].profile.name} yetmedi, "
            f"{s.profile.name} denendi.")
    for check in s.tried:
        _print_spline_check(out, s, check)
    out(f"  Takılacağı uç: {mount or 'monte edilemez'}")
    tail = f" ({'; '.join(s.reasons)})" if s.reasons else ""
    if mount is None:
        out(f"  Seçim sonucu: {s.status}{tail}; montaj: {STATUS_FAIL}")
    else:
        out(f"  Sonuç: {s.status}{tail}")


def _carried_text(c: CarriedAxial) -> str:
    return (f"{c.label}: {fmt(c.force)} N {axial_text(c.direction)}{case_note(c.ratio)} → sıkı geçme taşır, kayma "
            "hesabına katıldı.")


def _support_text(s: AxialSupport) -> str:
    face = "sağ" if s.side > 0 else "sol"
    if s.has_shoulder:
        where = f"omuz x = {num_mm(s.boundary)} mm, Ø{num_mm(s.neighbour)}"
        where += f", boşluk {num_mm(s.gap)} mm" if s.gap is not None else ""
        where += f"; arada {' ve '.join(s.between)} var" if s.between else ""
    else:
        reason = "mil ucu" if s.neighbour is None else f"yandaki kademe Ø{num_mm(s.neighbour)}"
        where = f"omuz yok ({reason})"
    return (f"{s.label}, Ø{num_mm(s.seat_diameter)}: {fmt(s.force)} N {axial_text(s.direction)}{case_note(s.ratio)} → "
            f"{face} yüz, {where}")


def print_selection_report(inp: ShaftInput, sres: SelectionResult, out: Callable[[str], None] = print,
                           details_only: bool = False, final: bool = True) -> None:
    """details_only=True: parça listesi, uyarılar ve sonuç yazılmaz (PDF bunları ayrıca gösterir).
    final=False: genel sonucu 5. aşama yazacağı için burada '3. AŞAMA SONUCU' yazılır."""
    speed_rpm = inp.omega * 60.0 / (2.0 * math.pi)
    out("")
    out("=" * 64)
    out(f"3. AŞAMA – RULMAN VE {'FEDER' if only_keys(sres) else 'MİL-GÖBEK BAĞLANTISI'} SEÇİMİ")
    out("=" * 64)

    if sres.bearings:
        bd = inp.bearing_design
        axial = any(b.has_axial for b in sres.bearings)
        roller = bd.free_bearing == "roller"
        _heading(out, "1. Rulmanlar" if roller else f"1. Rulmanlar (sabit bilyalı{'' if axial else ', yalnız radyal yük'})")
        catalog = "paketteki katalog (bearing_catalog.yaml)" \
            if Path(bd.catalog_path).resolve() == DEFAULT_CATALOG else bd.catalog_path
        out(f"Hedef ömür Lh = {fmt_int(bd.life_hours)} saat, n = {fmt(speed_rpm, 1)} d/dk, katalog: {catalog}")
        if roller:
            out(f"Sabit yatak {inp.locating}: {BEARING_KIND_NAMES['ball']}. Serbest yatak {inp.free_bearing}: "
                f"{BEARING_KIND_NAMES['roller']} (NU), yalnız radyal yük taşır.")
            out(f"En küçük s0: bilyalıda {num(STATIC_LIMITS['ball'])}, makaralıda {num(STATIC_LIMITS['roller'])}.")
        for b in sres.bearings:
            _print_bearing(out, b, speed_rpm, bd.life_hours, sres.mount_side(f"Yatak {b.label}"))

    if sres.keys or sres.press_fits or sres.splines:
        _heading(out, "2. Federler" if only_keys(sres) else "2. Mil-göbek bağlantıları")
        for note in (key_torsion_note(inp), key_axial_note(inp), spline_torsion_note(inp), spline_axial_note(inp)):
            if note is not None:
                out(f"Not: {note}")
        for k in sres.keys:
            _print_key(out, k)
        for p in sres.press_fits:
            _print_press_fit(out, p, sres.mount_side(p.element))
        for s in sres.splines:
            _print_spline(out, s, sres.mount_side(s.element))

    _heading(out, "3. Montaj kontrolü")
    out("Koşul: oturma kademesinden mil ucuna kadar o taraftaki hiçbir kademe çapı oturma çapından büyük olmamalı.")
    if sres.splines:
        out("Kamalı göbeğin deliği kamaların iç çapındadır; geçeceği kademelerin çapı en çok bu kadar olabilir.")
    for m in sres.mounting:
        left = "uygun" if m.from_left else "engel var"
        right = "uygun" if m.from_right else "engel var"
        # Kamalı mil yokken satır önceki sürümlerdeki gibi kalır ("iki uçtan uçtan")
        ends = m.side if sres.splines and m.side == SIDE_BOTH else f"{m.side} uçtan"
        result = f"{ends} takılır" if m.side else "monte edilemez → YETERSİZ"
        bore = "" if m.bore is None else f", iç çap {num_mm(m.bore)}"
        out(f"  {m.label:<8} x = {fmt(m.x * MM, 1):>6} mm, Ø{num_mm(m.seat_diameter)}{bore}: "
            f"sol {left}, sağ {right} → {result}")

    _heading(out, "4. Çakışma kontrolü (rulman ve göbek genişlikleri)")
    for s in sres.spans:
        out(f"  {s.label:<28} {fmt(s.start * MM, 1):>7} … {fmt(s.end * MM, 1):>7} mm")
    if sres.collisions:
        for a, b in sres.collisions:
            out(f"  ÇAKIŞMA: {a.label} ile {b.label} üst üste biniyor → YETERSİZ")
    else:
        out("  Çakışma yok.")

    if sres.supports or sres.carried:
        _heading(out, "5. Eksenel kuvvetin dayandığı yüzeyler")
        out("Boşluk varsa araya burç konur ya da kademe sınırı kaydırılır.")
        for c in sres.carried:
            out(f"  {_carried_text(c)}")
        for s in sres.supports:
            out(f"  {_support_text(s)}")
        if sres.shoulder_note is not None:
            out(f"Not: {sres.shoulder_note}")

    if details_only:
        return
    _heading(out, f"{6 if sres.supports or sres.carried else 5}. Parça listesi")
    print_parts_list(sres, out)

    if sres.coverage_warnings:
        out("")
        out("!" * 64)
        out("!! KAPSAM UYARISI: bazı kontrol edilmesi gereken kesitler eksik")
        for w in sres.coverage_warnings:
            out(f"!!  • {w}")
        out("!" * 64)
    out("")
    label = "GENEL SONUÇ (TÜM AŞAMALAR)" if final else "3. AŞAMA SONUCU"
    out(f"{label}: {sres.overall_status}")


def print_parts_list(sres: SelectionResult, out: Callable[[str], None] = print) -> None:
    out(f"{'Konum':<14} {'Parça':<10} {'Ölçü [mm]':<12} {'Değerler':<44} {'Montaj':<15} Durum")
    for b in sres.bearings:
        mount = sres.mount_side(f"Yatak {b.label}") or "monte edilemez"
        if b.selected is None:
            out(f"{'Yatak ' + b.label:<14} {'–':<10} {'–':<12} {'; '.join(b.reasons)[:44]:<44} {mount:<15} "
                f"{sres.part_status(b)}")
            continue
        s = b.selected
        size = f"{fmt(s.bore * MM, 0)}×{fmt(s.outer * MM, 0)}×{fmt(s.width * MM, 0)}"
        vals = f"C={fmt(s.dynamic_load / 1e3, 2)} kN, Lh={fmt_int(b.life_hours)} sa, s0={fmt_safety(b.s0, 2)}"
        out(f"{'Yatak ' + b.label:<14} {s.name:<10} {size:<12} {vals:<44} {mount:<15} {sres.part_status(b)}")
    for k in sres.keys:
        element = k.element
        mount = sres.mount_side(element) or "monte edilemez"
        if k.length is None:
            out(f"{element:<14} {'Feder ' + k.spec.form:<10} {'–':<12} {'; '.join(k.reasons)[:44]:<44} "
                f"{mount:<15} {sres.part_status(k)}")
            continue
        size = f"{fmt(k.size.b * MM, 0)}×{fmt(k.size.h * MM, 0)}×{fmt(k.length * MM, 0)}"
        vals = (f"p_mil={fmt(k.p_shaft * MPA, 1)}, p_göbek={fmt(k.p_hub * MPA, 1)}, "
                f"τ={fmt(k.tau * MPA, 1)} MPa")
        out(f"{element:<14} {'Feder ' + k.spec.form:<10} {size:<12} {vals:<44} {mount:<15} "
            f"{sres.part_status(k)}")
    for p in sres.press_fits:
        mount = sres.mount_side(p.element) or "monte edilemez"
        vals = "; ".join(p.reasons)[:44] if p.chosen is None else \
            ", ".join(f"{name}={value}" for name, value in _press_values(p.chosen))
        out(f"{p.element:<14} {PRESS_PART:<10} {p.fit or '–':<12} {vals:<44} {mount:<15} {sres.part_status(p)}")
    for s in sres.splines:
        mount = sres.mount_side(s.element) or "monte edilemez"
        out(f"{s.element:<14} {SPLINE_PART:<10} {s.profile.name:<12} {_spline_values(s):<44} {mount:<15} "
            f"{sres.part_status(s)}")


PRESS_PART = "Sıkı geçme"
SPLINE_PART = "Kamalı mil"


def only_keys(sres: SelectionResult) -> bool:
    """Bağlantıların hepsi feder: başlıklar o zaman yalnız federden söz eder."""
    return not (sres.press_fits or sres.splines)


def _spline_values(s: SplineResult) -> str:
    sign = ">" if s.reasons else "≤"
    return f"p = {fmt(s.pressure * MPA)} {sign} {num(s.spec.p_allow * MPA)} MPa, l_ger = {fmt(s.required_length * MM)} mm"


def _press_values(c: FitCandidate) -> list[tuple[str, str]]:
    return [("S_kayma", fmt_safety(c.slip_safety, 2)), ("S_göbek", fmt_safety(c.hub_safety, 2)),
            ("S_mil", fmt_safety(c.shaft_safety, 2))]


PART_COLUMNS = ("Konum", "Parça", "Ölçü [mm]", "Değerler", "Montaj", "Durum")


def part_rows(sres: SelectionResult) -> list[list[str]]:
    """PART_COLUMNS sırasıyla parça listesi satırları (PDF ve arayüz)."""
    rows = []
    for b in sres.bearings:
        mount = sres.mount_side(f"Yatak {b.label}") or "monte edilemez"
        if b.selected is None:
            rows.append([f"Yatak {b.label}", "–", "–", "; ".join(b.reasons), mount, sres.part_status(b)])
            continue
        p = b.selected
        rows.append([f"Yatak {b.label}", p.name, f"{num_mm(p.bore)}×{num_mm(p.outer)}×{num_mm(p.width)}",
                     f"C = {fmt(p.dynamic_load / 1e3)} kN, Lh = {fmt_int(b.life_hours)} saat, "
                     f"s0 = {fmt_safety(b.s0, 2)}", mount, sres.part_status(b)])
    for k in sres.keys:
        element = k.element
        mount = sres.mount_side(element) or "monte edilemez"
        if k.length is None:
            rows.append([element, f"Feder {k.spec.form}", "–", "; ".join(k.reasons), mount, sres.part_status(k)])
            continue
        rows.append([element, f"Feder {k.spec.form}",
                     f"{num_mm(k.size.b)}×{num_mm(k.size.h)}×{num_mm(k.length)}",
                     f"p_mil = {fmt(k.p_shaft * MPA, 1)}, p_göbek = {fmt(k.p_hub * MPA, 1)}, "
                     f"τ = {fmt(k.tau * MPA, 1)} MPa", mount, sres.part_status(k)])
    for p in sres.press_fits:
        values = "; ".join(p.reasons) if p.chosen is None else \
            ", ".join(f"{name} = {value}" for name, value in _press_values(p.chosen))
        rows.append([p.element, PRESS_PART, p.fit or "–", values, sres.mount_side(p.element) or "monte edilemez",
                     sres.part_status(p)])
    for s in sres.splines:
        rows.append([s.element, SPLINE_PART, s.profile.name, _spline_values(s),
                     sres.mount_side(s.element) or "monte edilemez", sres.part_status(s)])
    return rows


def failure_reasons(fres: FatigueResult | None, sres: SelectionResult | None,
                    stiff: StiffnessResult | None = None) -> list[str]:
    """Genel sonucu YETERSİZ yapan nedenler (PDF ve arayüz)."""
    reasons = []
    if fres is not None:
        for s in fres.sections:
            if s.status == STATUS_FAIL:
                reasons.append(f"Kesit {s.section.name} (x = {num_mm(s.section.x)} mm): mevcut çap "
                               f"{num_mm(s.diameter)} mm, gerekli çap {fmt(s.required_diameter * MM)} mm")
    if sres is not None:
        reasons += [f"Yatak {b.label}: {'; '.join(b.reasons)}" for b in sres.bearings if b.status == STATUS_FAIL]
        reasons += [f"{c.spec.name}: {'; '.join(c.reasons)}" for c in (*sres.keys, *sres.press_fits, *sres.splines)
                    if c.status == STATUS_FAIL]
        reasons += [f"{m.label}: monte edilemez" for m in sres.mounting if m.status == STATUS_FAIL]
        reasons += [f"{a.label} ile {b.label} çakışıyor" for a, b in sres.collisions]
    if stiff is not None:
        reasons += stiff.reasons
    return reasons

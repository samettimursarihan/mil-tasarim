"""Kuvvetler, yük faktörleri (ISO 6336-1, C yöntemi), diş dibi (DIN 3990-3) ve yüzey basıncı (DIN 3990-2)."""

from __future__ import annotations

import math
from typing import NamedTuple

from shaft_sizing.input_loader import DesignError
from shaft_sizing.report import fmt

from .body import corner_at_root, rim_factor, rim_state, rim_thickness
from .geometry import involute, tool_tip_half_width
from .models import (
    FlankStress,
    Forces,
    GearPairInput,
    Geometry,
    LoadFactors,
    Pair,
    RootStress,
    ToothSection,
)
from .tables import KV_CONSTANTS, QUALITY_FACTORS, SIZE_FACTORS, TRANSVERSE_FACTORS

DEFAULT_KH_BETA = 1.25
MIN_LINE_LOAD = 100.0            # [N/mm]; altında düşük yük kuralı
MIN_FACE_RATIO = 3.0             # KFβ'da b/h en az
STRENGTH_RANGE = (850.0, 1200.0)     # yağlama faktörlerinde σHlim bu aralığa kırpılır [MPa]


# ------------------------------------------------------------------ kuvvetler

def pair_forces(inp: GearPairInput, geo: Geometry) -> Forces:
    n1 = inp.speed_rpm
    t1 = inp.torque if inp.power_kw is None else 60e6 * inp.power_kw / (2 * math.pi * n1)
    d1, dw1 = geo.d[0], geo.dw[0]
    ft, ft_w = 2 * t1 / d1, 2 * t1 / dw1
    fr = ft_w * math.tan(geo.alpha_wt)
    fa = ft * math.tan(inp.helix_angle)
    beta_w = math.atan(math.tan(inp.helix_angle) * dw1 / d1)
    return Forces(torque=t1, torque_wheel=t1 * geo.ratio, speed_rpm=(n1, n1 / geo.ratio),
                  speed=math.pi * d1 * n1 / 60000, ft=ft, ft_w=ft_w, fr=fr, fa=fa,
                  fn=math.sqrt(ft_w ** 2 + fr ** 2 + fa ** 2), beta_w=beta_w,
                  alpha_wn=math.atan(math.tan(geo.alpha_wt) * math.cos(beta_w)))


# ------------------------------------------------------------------ yük faktörleri

def low_load_rule(inp: GearPairInput, line_load: float) -> bool:
    """KHα ve KFα tablo yerine kavrama oranından mı hesaplanır?"""
    return line_load < MIN_LINE_LOAD or inp.quality not in TRANSVERSE_FACTORS


def _given(value, computed):
    return computed if value is None else value


def load_factors(inp: GearPairInput, geo: Geometry, forces: Forces) -> LoadFactors:
    u, given = geo.ratio, inp.factors
    helical = inp.helix_angle > 0
    overlap = min(geo.eps_beta, 1.0)

    w = inp.application_factor * forces.ft / geo.width
    xv = forces.speed * inp.teeth[0] / 100 * math.sqrt(u ** 2 / (1 + u ** 2))
    k3 = 2.0 if xv <= 0.2 else max(1.0, 2.071 - 0.357 * xv)
    spur, helic = (1 + (kq / max(w, MIN_LINE_LOAD) + constant) * xv * k3
                   for kq, constant in zip(QUALITY_FACTORS[inp.quality], KV_CONSTANTS))

    kh_beta = _given(given.kh_beta, DEFAULT_KH_BETA)
    g = max(geo.width / geo.tooth_height, MIN_FACE_RATIO)
    exponent = g ** 2 / (1 + g + g ** 2)

    y_eps = 0.25 + 0.75 / geo.eps_alpha_n
    if geo.eps_beta >= 1:
        z_eps = math.sqrt(1 / geo.eps_alpha)
    else:
        z_eps = math.sqrt((4 - geo.eps_alpha) / 3 * (1 - geo.eps_beta) + geo.eps_beta / geo.eps_alpha)

    if not low_load_rule(inp, w):
        kh_alpha = kf_alpha = TRANSVERSE_FACTORS[inp.quality][helical]
    elif helical:
        kh_alpha = kf_alpha = max(1.4, geo.eps_alpha_n)
    else:
        kh_alpha, kf_alpha = max(1.2, 1 / z_eps ** 2), max(1.2, 1 / y_eps)
    return LoadFactors(
        k_a=inp.application_factor, line_load=w, xv=xv, k3=k3, k_v_spur=spur, k_v_helical=helic,
        k_v=_given(given.kv, spur - overlap * (spur - helic)), k_h_beta=kh_beta, face_ratio=g, face_exponent=exponent,
        k_f_beta=_given(given.kf_beta, kh_beta ** exponent), y_eps=y_eps, z_eps=z_eps,
        k_h_alpha=_given(given.kh_alpha, kh_alpha), k_f_alpha=_given(given.kf_alpha, kf_alpha))


# ------------------------------------------------------------------ diş dibi

class ToothForm(NamedTuple):
    s_fn: float
    h_fa: float
    rho_f: float
    q_s: float
    y_fa: float
    y_sa: float


def tooth_section(z_n: float, x: float, tip_ratio: float, alpha_n: float, dedendum: float,
                  tip_radius: float) -> ToothSection:
    """Diş dibinde, diş eksenine 30° eğimli teğetin değdiği kesit; kuvvet diş başında. tip_ratio = (da − d)/mn."""
    e = tool_tip_half_width(alpha_n, dedendum, tip_radius)
    g = tip_radius - dedendum + x
    h = 2 / z_n * (math.pi / 2 - e) - math.pi / 3
    theta = math.pi / 6
    for _ in range(200):
        # Newton: θ − (2G/zn)·tanθ + H = 0
        step = (theta - 2 * g / z_n * math.tan(theta) + h) / (1 - 2 * g / z_n / math.cos(theta) ** 2)
        theta -= step
        if abs(step) < 1e-15:
            break
    s_fn = z_n * math.sin(math.pi / 3 - theta) + math.sqrt(3) * (g / math.cos(theta) - tip_radius)
    if s_fn <= 0:
        raise DesignError(f"Diş dibi, takımın alttan kesmesiyle bütünüyle kopuyor (zn = {fmt(z_n, 2)}, x = {fmt(x, 3)}). "
                          "Bu dişlinin profil kaydırmasını ya da diş sayısını büyütün.")
    rho_f = tip_radius + 2 * g ** 2 / (math.cos(theta) * (z_n * math.cos(theta) ** 2 - 2 * g))
    tip = z_n + tip_ratio
    tip_angle = math.acos(z_n * math.cos(alpha_n) / tip)
    gamma = (math.pi / 2 + 2 * x * math.tan(alpha_n)) / z_n + involute(alpha_n) - involute(tip_angle)
    load_angle = tip_angle - gamma
    h_fa = 0.5 * ((math.cos(gamma) - math.sin(gamma) * math.tan(load_angle)) * tip
                  - z_n * math.cos(math.pi / 3 - theta) - (g / math.cos(theta) - tip_radius))
    q_s, ratio = s_fn / (2 * rho_f), s_fn / h_fa
    return ToothSection(
        g=g, h=h, theta=theta, s_fn=s_fn, rho_f=rho_f, tip_diameter=tip, tip_angle=tip_angle, gamma=gamma,
        load_angle=load_angle, h_fa=h_fa, y_fa=6 * h_fa * math.cos(load_angle) / (s_fn ** 2 * math.cos(alpha_n)),
        q_s=q_s, y_sa=(1.2 + 0.13 * ratio) * q_s ** (1 / (1.21 + 2.3 / ratio)))


def tooth_form(z_n: float, x: float, tip_ratio: float, alpha_n: float, dedendum: float,
               tip_radius: float) -> ToothForm:
    """Form ve çentik faktörü ile kesitin ölçüleri (uzunluklar mn'in katı)."""
    s = tooth_section(z_n, x, tip_ratio, alpha_n, dedendum, tip_radius)
    return ToothForm(s.s_fn, s.h_fa, s.rho_f, s.q_s, s.y_fa, s.y_sa)


def size_factor(module: float, size_class: str) -> float:
    """YX"""
    if module <= 5:
        return 1.0
    lowest, constant, slope = SIZE_FACTORS[size_class]
    return max(lowest, constant - slope * module)


def _each(function, *pairs) -> Pair:
    """Fonksiyonu pinyona ve çarka ayrı ayrı uygular."""
    first, second = (function(*values) for values in zip(*pairs))
    return first, second


ONES: Pair = (1.0, 1.0)


def root_stress(inp: GearPairInput, geo: Geometry, forces: Forces, k: LoadFactors) -> RootStress:
    given, mn = inp.factors, geo.module
    tooth = _each(lambda zn, x, da, d: tooth_section(zn, x, (da - d) / mn, inp.pressure_angle, inp.tool.dedendum,
                                                     inp.tool.tip_radius), geo.virtual_teeth, geo.x, geo.da, geo.d)
    y_beta = 1 - min(geo.eps_beta, 1.0) * math.degrees(inp.helix_angle) / 120
    y_x = _given(given.y_x, _each(lambda m: size_factor(mn, m.size_class), inp.materials))
    y_nt, y_delta, y_r = (_given(v, ONES) for v in (given.y_nt, given.y_delta_rel, given.y_r_rel))
    rim = _each(rim_thickness, geo.df, inp.bore, inp.keyway)
    corner = _each(corner_at_root, geo.df, inp.bore, inp.keyway)
    state = _each(lambda s_r, c: rim_state(s_r, geo.tooth_height, c), rim, corner)
    y_b = _each(lambda s_r, s: rim_factor(s_r, geo.tooth_height, s), rim, state)
    sigma_f0 = _each(lambda t, yb: forces.ft / (geo.width * mn) * t.y_fa * t.y_sa * k.y_eps * y_beta * yb, tooth, y_b)
    sigma_f = _each(lambda s: s * k.k_a * k.k_v * k.k_f_beta * k.k_f_alpha, sigma_f0)
    allow = _each(lambda m, *y: m.root_strength / inp.root_safety * math.prod(y), inp.materials, y_nt, y_delta, y_r, y_x)
    return RootStress(
        tooth=tooth, y_fa=_each(lambda t: t.y_fa, tooth), y_sa=_each(lambda t: t.y_sa, tooth), y_beta=y_beta, y_x=y_x,
        y_nt=y_nt, y_delta_rel=y_delta, y_r_rel=y_r, rim=rim, corner=corner, rim_state=state, y_b=y_b,
        sigma_f0=sigma_f0, sigma_f=sigma_f, sigma_f_allow=allow, s_f=_each(lambda a, s: inp.root_safety * a / s, allow, sigma_f))


# ------------------------------------------------------------------ yüzey basıncı

def flank_stress(inp: GearPairInput, geo: Geometry, forces: Forces, k: LoadFactors) -> FlankStress:
    given, u = inp.factors, geo.ratio
    first, second = inp.materials
    z_h = math.sqrt(2 * math.cos(geo.base_helix) * math.cos(geo.alpha_wt)
                    / (math.cos(geo.alpha_t) ** 2 * math.sin(geo.alpha_wt)))
    z_e = math.sqrt(1 / (math.pi * ((1 - first.poisson ** 2) / first.e_modulus
                                    + (1 - second.poisson ** 2) / second.e_modulus)))
    z_beta = math.sqrt(math.cos(inp.helix_angle))

    # Tek çift kavramanın iç (B: pinyon) ve dış (D: çark) noktasındaki eğrilik yarıçapları
    rho_c = _each(lambda db: db / 2 * math.tan(geo.alpha_wt), geo.db)
    b1, d1 = geo.contact_end - geo.base_pitch, geo.contact_start + geo.base_pitch
    rho_b, rho_d = (b1, geo.line_length - b1), (d1, geo.line_length - d1)
    m_bd = _each(lambda rho: math.sqrt(rho_c[0] * rho_c[1] / (rho[0] * rho[1])), (rho_b, rho_d))
    overlap = min(geo.eps_beta, 1.0)
    z_bd = _given(given.z_bd, _each(lambda m: max(1.0, m - overlap * (m - 1)), m_bd))

    star = min(first.contact_strength, second.contact_strength)
    s = min(max(star, STRENGTH_RANGE[0]), STRENGTH_RANGE[1])
    viscosity, roughness = inp.lubrication.viscosity_40, inp.lubrication.roughness
    c_l = c_v = rz10 = None
    z_l = z_v = z_r = 1.0
    if viscosity is not None:
        c_l = 0.83 + 0.08 * (s - 850) / 350
        z_l = c_l + 4 * (1 - c_l) / (1.2 + 134 / viscosity) ** 2
        c_v = c_l + 0.02
        z_v = c_v + 2 * (1 - c_v) / math.sqrt(0.8 + 32 / forces.speed)
    reduced = rho_c[0] * rho_c[1] / (rho_c[0] + rho_c[1])
    if roughness is not None:
        rz10 = (roughness[0] + roughness[1]) / 2 * (10 / reduced) ** (1 / 3)
        z_r = (3 / rz10) ** (0.32 - 0.0002 * s)
    z_l, z_v, z_r = _given(given.z_l, z_l), _given(given.z_v, z_v), _given(given.z_r, z_r)
    z_nt, z_w, z_x = (_given(v, ONES) for v in (given.z_nt, given.z_w, given.z_x))

    p_h0 = z_h * z_e * k.z_eps * z_beta * math.sqrt(forces.ft / (geo.d[0] * geo.width) * (u + 1) / u)
    p_h = _each(lambda z: z * p_h0 * math.sqrt(k.k_a * k.k_v * k.k_h_beta * k.k_h_alpha), z_bd)
    allow = _each(lambda m, *z: m.contact_strength / inp.flank_safety * z_l * z_v * z_r * math.prod(z),
                  inp.materials, z_nt, z_w, z_x)
    return FlankStress(
        z_h=z_h, z_e=z_e, z_beta=z_beta, curvature=rho_c, curvature_b=rho_b, curvature_d=rho_d, m_bd=m_bd, z_bd=z_bd,
        sigma_star=star, sigma_clipped=s, c_l=c_l, c_v=c_v, z_l=z_l, z_v=z_v, reduced_radius=reduced, rz10=rz10, z_r=z_r,
        z_nt=z_nt, z_w=z_w, z_x=z_x, p_h0=p_h0, p_h=p_h, p_h_allow=allow,
        s_h=_each(lambda a, p: inp.flank_safety * a / p, allow, p_h))

"""Terminal raporu: her adım için formül, sayıların yerine konması, sonuç ve birim."""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np

from .assembly import num_mm
from .calculations import equivalent_moment
from .models import ShaftInput, ShaftResult

MM = 1e3  # m → mm


def fmt(value: float, digits: int = 2) -> str:
    """Türkçe ondalık ayırıcı (virgül) ile biçimlendirir."""
    if abs(value) < 0.5 * 10 ** (-digits):
        value = 0.0
    return f"{value:.{digits}f}".replace(".", ",")


def fmt_signed(value: float, digits: int = 2) -> str:
    s = fmt(value, digits)
    return f"({s})" if s.startswith("-") else s


def side_label(side: int) -> str:
    return {-1: "⁻", 1: "⁺"}.get(side, "")


def bearing_order_note(inp: ShaftInput) -> str | None:
    """A yatağı B'nin sağında girildiyse bilgi notu, yoksa None."""
    if not inp.bearings_swapped:
        return None
    return (f"Yataklar soldan sağa sıralandı: A x = {num_mm(inp.bearing_a_x)} mm, "
            f"B x = {num_mm(inp.bearing_b_x)} mm.")


def key_torsion_note(inp: ShaftInput) -> str | None:
    """Burulma değişkense ve feder varsa bilgi notu, yoksa None."""
    if inp.fatigue is None or inp.fatigue.torque_ratio == 1 or not inp.keys:
        return None
    return "Burulma değişken: federin emniyet değerlerini (p_mil, p_göbek, τ) değişken yüke göre girin."


def _heading(out: Callable[[str], None], text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


def print_report(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None] = print) -> None:
    n_rpm = inp.omega * 60.0 / (2.0 * math.pi)
    xa, xb = inp.bearing_a_x * MM, inp.bearing_b_x * MM
    span = xb - xa

    out("=" * 64)
    out("MİL BOYUTLANDIRMA – 1. AŞAMA (statik, von Mises)")
    out("=" * 64)
    out(f"Güç P = {fmt(inp.power, 0)} W, devir n = {fmt(n_rpm, 1)} d/dk")
    out(f"Yataklar: A x = {fmt(xa, 1)} mm, B x = {fmt(xb, 1)} mm")
    if (note := bearing_order_note(inp)) is not None:
        out(f"Not: {note}")
    out(f"Dişli: x = {fmt(inp.gear.x * MM, 1)} mm, d = {fmt(inp.gear.pitch_diameter * MM, 1)} mm, "
        f"α = {fmt(math.degrees(inp.gear.pressure_angle), 1)}°")
    out(f"Kaplin: x = {fmt(inp.coupling.x * MM, 1)} mm")
    out(f"Re = {fmt(inp.yield_strength / 1e6, 1)} MPa, S = {fmt(inp.safety_factor, 2)}")

    # 1. Tork
    _heading(out, "1. Tork")
    out("ω = 2π·n/60")
    out(f"  = 2π·{fmt(n_rpm, 1)}/60 = {fmt(inp.omega, 3)} rad/s")
    out("T = P/ω")
    out(f"  = {fmt(inp.power, 0)} / {fmt(inp.omega, 3)} = {fmt(res.torque, 3)} N·m")

    # 2. Dişli kuvvetleri
    _heading(out, "2. Dişli kuvvetleri")
    d = inp.gear.pitch_diameter
    out("Ft = 2T/d")
    out(f"   = 2·{fmt(res.torque, 3)} / {fmt(d, 3)} = {fmt(res.tangential_force, 2)} N")
    out("Fr = Ft·tan(α)")
    out(f"   = {fmt(res.tangential_force, 2)}·tan({fmt(math.degrees(inp.gear.pressure_angle), 1)}°)"
        f" = {fmt(res.radial_force, 2)} N")

    # 3. Yatak tepkileri
    _heading(out, "3. Yatak tepkileri")
    out("İşaret: Fr düşey düzlemde, Ft yatay düzlemde −yönde etkir; konumlar mm.")
    out("ΣM_A = 0 → R_B = −Σ F_i·(x_i − x_A)/(x_B − x_A)")
    out("ΣF   = 0 → R_A = −Σ F_i − R_B")
    planes = [
        ("Düşey düzlem (Fr)", "y", [(f.x * MM, f.fy) for f in res.forces], res.reaction_a.ry, res.reaction_b.ry),
        ("Yatay düzlem (Ft)", "z", [(f.x * MM, f.fz) for f in res.forces], res.reaction_a.rz, res.reaction_b.rz),
    ]
    for title, axis, loads, ra, rb in planes:
        out(f"{title}:")
        terms = " + ".join(f"{fmt_signed(f)}·({fmt(x, 1)} − {fmt(xa, 1)})" for x, f in loads)
        out(f"  R_B{axis} = −[{terms}] / ({fmt(xb, 1)} − {fmt(xa, 1)}) = {fmt(rb)} N")
        fsum = " + ".join(fmt_signed(f) for _, f in loads)
        out(f"  R_A{axis} = −[{fsum}] − {fmt_signed(rb)} = {fmt(ra)} N")
        residual_f = sum(f for _, f in loads) + ra + rb
        residual_m = sum(f * (x - xa) for x, f in loads) + rb * span
        out(f"  Kontrol: ΣF = {fmt(residual_f, 6)} N, ΣM_A = {fmt(residual_m / MM, 6)} N·m")
    out("Bileşke tepkiler: R = √(R_y² + R_z²)")
    for name, r in (("A", res.reaction_a), ("B", res.reaction_b)):
        out(f"  R_{name} = √({fmt_signed(r.ry)}² + {fmt_signed(r.rz)}²) = {fmt(r.resultant)} N")

    # 4. Dağılımlar
    _heading(out, "4. Kesme, eğilme momenti ve tork dağılımı")
    out("V(x) = Σ F_i (x_i < x; x⁺ için x_i ≤ x),  M(x) = Σ F_i·(x − x_i),  M = √(M_y² + M_z²)")
    out("T(x) = kesitin sağındaki dış torkların toplamı")
    dist = res.distributions
    m_res = dist.moment_resultant
    header = f"{'x [mm]':>10} {'V_y [N]':>10} {'V_z [N]':>10} {'M_y [N·m]':>10} {'M_z [N·m]':>10} {'M [N·m]':>9} {'T [N·m]':>9}"
    out(header)
    for i in np.nonzero(dist.side != 0)[0]:
        xlabel = f"{fmt(dist.x[i] * MM, 1)}{side_label(int(dist.side[i]))}"
        out(f"{xlabel:>10} {fmt(dist.shear_y[i]):>10} {fmt(dist.shear_z[i]):>10} "
            f"{fmt(dist.moment_y[i]):>10} {fmt(dist.moment_z[i]):>10} {fmt(m_res[i]):>9} {fmt(dist.torque[i]):>9}")
    i_max = int(np.argmax(m_res))
    out(f"M_max = √(M_y² + M_z²) = √({fmt_signed(dist.moment_y[i_max])}² + {fmt_signed(dist.moment_z[i_max])}²)"
        f" = {fmt(res.max_moment)} N·m  (x = {fmt(res.max_moment_x * MM, 1)} mm)")

    # 5. Kritik kesit ve çap
    _heading(out, "5. Kritik kesit ve minimum dolu mil çapı (von Mises)")
    out("σ = 32M/(πd³), τ = 16T/(πd³), σ_eş = √(σ² + 3τ²) = 16/(πd³)·√(4M² + 3T²) ≤ Re/S")
    out("Aday kesitler (x⁻ ve x⁺ ayrı ayrı):")
    eq = equivalent_moment(m_res, dist.torque)
    for i in np.nonzero(dist.side != 0)[0]:
        xlabel = f"{fmt(dist.x[i] * MM, 1)}{side_label(int(dist.side[i]))}"
        out(f"  x = {xlabel:>8} mm: √(4·{fmt(m_res[i])}² + 3·{fmt(dist.torque[i])}²) = {fmt(eq[i])} N·m")
    c = res.critical
    out(f"Kritik kesit: x = {fmt(c.x * MM, 1)}{side_label(c.side)} mm, M = {fmt(c.moment)} N·m, T = {fmt(c.torque)} N·m")
    out("d = [16·S/(π·Re) · √(4M² + 3T²)]^(1/3)")
    out(f"  = [16·{fmt(inp.safety_factor)}/(π·{fmt(inp.yield_strength / 1e6, 1)}·10⁶) · "
        f"√(4·{fmt(c.moment)}² + 3·{fmt(c.torque)}²)]^(1/3)")
    out(f"  = [{inp.safety_factor * 16 / (math.pi * inp.yield_strength):.4e} · {fmt(c.equivalent)}]^(1/3)".replace(".", ","))
    out(f"  = {fmt(res.min_diameter, 5)} m = {fmt(res.min_diameter * MM, 2)} mm")
    out("")
    out(f"SONUÇ: d_min = {fmt(res.min_diameter * MM, 2)} mm")


STAGE1_COLUMNS = ("T [N·m]", "Ft [N]", "Fr [N]", "R_A [N]", "R_B [N]", "M_max [N·m]", "Kritik x [mm]", "d_min [mm]")


def stage1_row(res: ShaftResult) -> list[str]:
    """STAGE1_COLUMNS sırasıyla 1. aşama özeti (PDF ve arayüz)."""
    c = res.critical
    return [fmt(res.torque), fmt(res.tangential_force, 1), fmt(res.radial_force, 1),
            fmt(res.reaction_a.resultant, 1), fmt(res.reaction_b.resultant, 1), fmt(res.max_moment),
            f"{fmt(c.x * MM, 1)}{side_label(c.side)}", fmt(res.min_diameter * MM)]

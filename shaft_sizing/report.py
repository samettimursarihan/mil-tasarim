"""Terminal raporu: her adım için formül, sayıların yerine konması, sonuç ve birim."""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np

from .assembly import num_mm
from .calculations import equivalent_moment, min_solid_diameter, worst
from .elements import angle_text, axial_text, element_names
from .models import ElementForces, ElementInput, PointForce, ShaftInput, ShaftResult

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


def _on_helical_gear(inp: ShaftInput, connections: tuple) -> bool:
    return any(e.kind == "gear" and e.helix_angle > 0 for e in (inp.elements[c.element_index] for c in connections))


def key_axial_note(inp: ShaftInput) -> str | None:
    """Helis dişlide feder varsa bilgi notu, yoksa None."""
    if not _on_helical_gear(inp, inp.keys):
        return None
    return "Feder eksenel kuvvet taşımaz; eksenel kuvvet omuz, burç ya da segmanla karşılanmalı."


def spline_torsion_note(inp: ShaftInput) -> str | None:
    """Burulma değişkense ve kamalı mil varsa bilgi notu, yoksa None."""
    if inp.torque_ratio == 1 or not inp.splines:
        return None
    return "Burulma değişken: kamalı milde izin verilen basıncı (p_em) değişken yüke göre girin."


def spline_axial_note(inp: ShaftInput) -> str | None:
    """Helis dişlide kamalı mil varsa bilgi notu, yoksa None."""
    if not _on_helical_gear(inp, inp.splines):
        return None
    return "Kamalı mil eksenel kuvvet taşımaz; eksenel kuvvet omuz, burç ya da segmanla karşılanmalı."


def ratio_name(ratio: float) -> str:
    """'r = −1', 'r = 0,5'."""
    return f"r = {ratio:g}".replace(".", ",").replace("-", "−")


def case_note(ratio: float) -> str:
    """Değer tam tork dışındaki bir yük durumundan geliyorsa ' (r = −1)', yoksa boş."""
    return "" if ratio == 1 else f" ({ratio_name(ratio)})"


def show_cases(inp: ShaftInput, res: ShaftResult) -> bool:
    """Yük durumları raporda ayrı gösterilir mi? Temel düzende hepsi aynı ya da daha elverişlidir."""
    return len(res.cases) > 1 and not inp.basic


def element_role(inp: ShaftInput, index: int) -> str:
    return "gücü mile verir" if index + 1 == inp.power_input else "milden güç alır"


def rotation_name(inp: ShaftInput) -> str:
    return "saat yönü" if inp.rotation == 1 else "saat yönünün tersi"


def describe_element(e: ElementInput) -> str:
    """Elemanın girdileri tek satırda (terminal ve PDF)."""
    text = f"x = {fmt(e.x * MM, 1)} mm"
    if e.kind == "gear":
        helical = e.helix_angle > 0
        text += f", d = {fmt(e.pitch_diameter * MM, 1)} mm, {'α_n' if helical else 'α'} = " \
                f"{fmt(math.degrees(e.pressure_angle), 1)}°"
        if helical:
            text += f", β = {fmt(math.degrees(e.helix_angle), 1)}° ({'sağ' if e.hand == 'right' else 'sol'} helis)"
        text += f", kavrama yeri {_degrees(e.mesh_angle)}"
    elif e.kind == "pulley":
        text += (f", D = {fmt(e.diameter * MM, 1)} mm, k = {num(e.force_factor)}, "
                 f"çekme yönü {_degrees(e.pull_angle)}")
    return text


def num(value: float) -> str:
    """Gereksiz sıfır yazmadan, virgüllü."""
    return f"{value:g}".replace(".", ",").replace("-", "−")


def _degrees(angle: float) -> str:
    return f"{num(round(math.degrees(angle), 6))}°"


def _heading(out: Callable[[str], None], text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


def _table_row(cells: list[str], widths: list[int]) -> str:
    return " ".join(f"{c:>{w}}" for c, w in zip(cells, widths))


def _print_inputs(inp: ShaftInput, out: Callable[[str], None], n_rpm: float) -> None:
    turning = "" if inp.basic else f", dönüş: {rotation_name(inp)} (sol uçtan bakınca)"
    out(f"Güç P = {fmt(inp.power, 0)} W, devir n = {fmt(n_rpm, 1)} d/dk{turning}")
    locating = "" if inp.basic else f"; sabit yatak: {inp.locating}"
    out(f"Yataklar: A x = {fmt(inp.bearing_a_x * MM, 1)} mm, B x = {fmt(inp.bearing_b_x * MM, 1)} mm{locating}")
    if (note := bearing_order_note(inp)) is not None:
        out(f"Not: {note}")
    if inp.basic:
        out(f"Dişli: x = {fmt(inp.gear.x * MM, 1)} mm, d = {fmt(inp.gear.pitch_diameter * MM, 1)} mm, "
            f"α = {fmt(math.degrees(inp.gear.pressure_angle), 1)}°")
        out(f"Kaplin: x = {fmt(inp.coupling.x * MM, 1)} mm")
    else:
        for i, (name, e) in enumerate(zip(element_names(inp), inp.elements)):
            out(f"{name}: {describe_element(e)}; {element_role(inp, i)}")
        for load in inp.extra_loads:
            out(f"Ek kuvvet, {load.name}: x = {fmt(load.x * MM, 1)} mm")
    out(f"Re = {fmt(inp.yield_strength / 1e6, 1)} MPa, S = {fmt(inp.safety_factor, 2)}")


def _components(f: PointForce) -> str:
    return f"(düşey, yatay, eksenel) = ({fmt(f.fy)}; {fmt(f.fz)}; {fmt(f.fx)}) N"


def _print_gear(out: Callable[[str], None], e: ElementInput, mag: ElementForces, f: PointForce, torque: float,
                spin: int) -> None:
    beta, alpha = math.degrees(e.helix_angle), math.degrees(e.pressure_angle)
    radial = (-math.cos(e.mesh_angle), -math.sin(e.mesh_angle))
    tangential = (-spin * math.sin(e.mesh_angle), spin * math.cos(e.mesh_angle))
    out("  Ft = 2T/d")
    out(f"     = 2·{fmt(torque, 3)} / {fmt(e.pitch_diameter, 3)} = {fmt(mag.tangential)} N, "
        f"yönü {angle_text(*tangential)}")
    if e.helix_angle == 0:
        out("  Fr = Ft·tan(α)")
        out(f"     = {fmt(mag.tangential)}·tan({fmt(alpha, 1)}°) = {fmt(mag.radial)} N, yönü {angle_text(*radial)}")
    else:
        out("  Fr = Ft·tan(α_n)/cos(β)")
        out(f"     = {fmt(mag.tangential)}·tan({fmt(alpha, 1)}°)/cos({fmt(beta, 1)}°) = {fmt(mag.radial)} N, "
            f"yönü {angle_text(*radial)}")
        out("  Fa = Ft·tan(β)")
        out(f"     = {fmt(mag.tangential)}·tan({fmt(beta, 1)}°) → Fa = {fmt(mag.axial)} N, {axial_text(f.fx)}")
        out("  ΔM = (d/2)·Fa, Fa eksenden d/2 kaçık etkidiği için eğilme momenti burada sıçrar")
        out(f"     = {fmt(e.pitch_diameter / 2, 4)}·{fmt(mag.axial)} = {fmt(math.hypot(f.my, f.mz), 3)} N·m, "
            f"(düşey, yatay) = ({fmt(f.my, 3)}; {fmt(f.mz, 3)}) N·m")
    out(f"  {_components(f)}")


def _print_forces(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None]) -> None:
    if inp.basic:
        _heading(out, "2. Dişli kuvvetleri")
        d = inp.gear.pitch_diameter
        out("Ft = 2T/d")
        out(f"   = 2·{fmt(res.torque, 3)} / {fmt(d, 3)} = {fmt(res.tangential_force, 2)} N")
        out("Fr = Ft·tan(α)")
        out(f"   = {fmt(res.tangential_force, 2)}·tan({fmt(math.degrees(inp.gear.pressure_angle), 1)}°)"
            f" = {fmt(res.radial_force, 2)} N")
        return
    _heading(out, "2. Eleman kuvvetleri")
    out("Yönler mile sol uçtan bakınca: 0° yukarı, 90° sağa, 180° aşağı, 270° sola.")
    out("Bileşenlerde artı yönler: düşey yukarı, yatay sağa (sol uçtan bakınca), eksenel mil boyunca sağ uca doğru.")
    loads = iter(res.forces)
    for i, (name, e, mag) in enumerate(zip(element_names(inp), inp.elements, res.element_forces)):
        role = element_role(inp, i)
        if e.kind == "coupling":
            out("")
            out(f"■ {name} ({role})")
            out("  Yalnız tork iletir; kuvveti yok.")
            continue
        f = next(loads)
        out("")
        out(f"■ {name} ({role})")
        if e.kind == "pulley":
            out("  F = k·2T/D")
            out(f"    = {num(e.force_factor)}·2·{fmt(res.torque, 3)} / {fmt(e.diameter, 3)} = {fmt(mag.belt)} N, "
                f"yönü {angle_text(f.fy, f.fz)}")
            out(f"  {_components(f)}")
        else:
            _print_gear(out, e, mag, f, res.torque, inp.rotation * (1 if i + 1 == inp.power_input else -1))
    for f in loads:
        out("")
        out(f"■ Ek kuvvet: {f.label}")
        out(f"  {_components(f)}")


def _print_reactions(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None]) -> None:
    xa, xb = inp.bearing_a_x * MM, inp.bearing_b_x * MM
    _heading(out, "3. Yatak tepkileri")
    couples = any(f.my or f.mz for f in res.forces)
    if inp.basic:
        out("İşaret: Fr düşey düzlemde, Ft yatay düzlemde −yönde etkir; konumlar mm.")
    else:
        out("Kuvvetler N, konumlar mm" + (", ΔM N·mm." if couples else "."))
    if couples:
        out("ΣM_A = 0 → R_B = −[Σ F_i·(x_i − x_A) − Σ ΔM_i]/(x_B − x_A)")
    else:
        out("ΣM_A = 0 → R_B = −Σ F_i·(x_i − x_A)/(x_B − x_A)")
    out("ΣF   = 0 → R_A = −Σ F_i − R_B")
    planes = [
        ("Düşey düzlem" + (" (Fr)" if inp.basic else ""), "y", [(f.x * MM, f.fy, f.my * MM) for f in res.forces],
         res.reaction_a.ry, res.reaction_b.ry),
        ("Yatay düzlem" + (" (Ft)" if inp.basic else ""), "z", [(f.x * MM, f.fz, f.mz * MM) for f in res.forces],
         res.reaction_a.rz, res.reaction_b.rz),
    ]
    for title, axis, loads, ra, rb in planes:
        out(f"{title}:")
        terms = " + ".join(f"{fmt_signed(f)}·({fmt(x, 1)} − {fmt_signed(xa, 1)})" for x, f, _ in loads)
        moments = "".join(f" − {fmt_signed(m, 0)}" for _, _, m in loads if m)
        out(f"  R_B{axis} = −[{terms}{moments}] / ({fmt(xb, 1)} − {fmt_signed(xa, 1)}) = {fmt(rb)} N")
        fsum = " + ".join(fmt_signed(f) for _, f, _ in loads)
        out(f"  R_A{axis} = −[{fsum}] − {fmt_signed(rb)} = {fmt(ra)} N")
        residual_f = sum(f for _, f, _ in loads) + ra + rb
        residual_m = sum(f * (x - xa) - m for x, f, m in loads) + rb * (xb - xa)
        out(f"  Kontrol: ΣF = {fmt(residual_f, 6)} N, ΣM_A = {fmt(residual_m / MM, 6)} N·m")
    out("Bileşke tepkiler: R = √(R_y² + R_z²)")
    for name, r in (("A", res.reaction_a), ("B", res.reaction_b)):
        out(f"  R_{name} = √({fmt_signed(r.ry)}² + {fmt_signed(r.rz)}²) = {fmt(r.resultant)} N")
    axial = [f.fx for f in res.forces if f.fx]
    if axial:
        value = res.cases[0].axial_reaction
        towards = f" ({axial_text(value)})" if value else ""
        out(f"Eksenel tepki (sabit yatak {inp.locating}): R_x = −Σ Fx = −[{' + '.join(fmt_signed(v) for v in axial)}] = "
            f"{fmt(value)} N{towards}")


def _print_cases(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None]) -> None:
    out("")
    out("Yük durumları (r = T/T_max; dişli kuvvetleri torkla değişir, kayış kuvveti ve ek kuvvetler değişmez):")
    header = ["r", "|R_A| [N]", "|R_B| [N]", "M_max [N·m]", "x [mm]"]
    widths = [6, 11, 11, 12, 9]
    if res.has_axial:
        header, widths = [*header, "|R_x| [N]"], [*widths, 11]
    out(_table_row(header, widths))
    for c in res.cases:
        row = [num(c.ratio), fmt(c.reaction_a.resultant), fmt(c.reaction_b.resultant), fmt(c.max_moment),
               fmt(c.max_moment_x * MM, 1) if c.max_moment else "–"]
        out(_table_row([*row, fmt(abs(c.axial_reaction))] if res.has_axial else row, widths))


def _print_distributions(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None]) -> None:
    axial = res.has_axial
    couples = any(f.my or f.mz for f in res.forces)
    _heading(out, "4. Kesme, eğilme momenti ve tork dağılımı" if not axial
             else "4. Kesme, eğilme momenti, tork ve eksenel kuvvet dağılımı")
    moment = "Σ [F_i·(x − x_i) + ΔM_i]" if couples else "Σ F_i·(x − x_i)"
    out(f"V(x) = Σ F_i (x_i < x; x⁺ için x_i ≤ x),  M(x) = {moment},  M = √(M_y² + M_z²)")
    out("T(x) = kesitin sağındaki dış torkların toplamı")
    if axial:
        out("N(x) = −Σ Fx (kesitin solundakiler, sabit yatağın tepkisi dahil); çekme artı")
    dist = res.distributions
    m_res = dist.moment_resultant
    widths = [10, 10, 10, 10, 10, 9, 9]
    header = ["x [mm]", "V_y [N]", "V_z [N]", "M_y [N·m]", "M_z [N·m]", "M [N·m]", "T [N·m]"]
    out(_table_row([*header, "N [N]"], [*widths, 10]) if axial else _table_row(header, widths))
    for i in np.nonzero(dist.side != 0)[0]:
        row = [f"{fmt(dist.x[i] * MM, 1)}{side_label(int(dist.side[i]))}", fmt(dist.shear_y[i]), fmt(dist.shear_z[i]),
               fmt(dist.moment_y[i]), fmt(dist.moment_z[i]), fmt(m_res[i]), fmt(dist.torque[i])]
        out(_table_row([*row, fmt(dist.axial[i])], [*widths, 10]) if axial else _table_row(row, widths))
    first = res.cases[0]
    i_max = int(np.argmax(m_res))
    out(f"M_max = √(M_y² + M_z²) = √({fmt_signed(dist.moment_y[i_max])}² + {fmt_signed(dist.moment_z[i_max])}²)"
        f" = {fmt(first.max_moment)} N·m  (x = {fmt(first.max_moment_x * MM, 1)} mm)")
    if axial:
        out("Eksenel kuvvet bölgeleri:")
        for start, end, value in axial_zones(res):
            kind = "çekme" if value > 0 else "basma"
            out(f"  {fmt(start * MM, 1)}…{fmt(end * MM, 1)} mm: N = {fmt(value)} N ({kind})")
        if not axial_zones(res):
            out("  Tam torkta eksenel kuvvet yok.")
    if show_cases(inp, res):
        _print_cases(inp, res, out)
        if res.max_moment_ratio != 1:
            out(f"En büyük moment {ratio_name(res.max_moment_ratio)} durumundadır: {fmt(res.max_moment)} N·m, "
                f"x = {fmt(res.max_moment_x * MM, 1)} mm.")


def axial_zones(res: ShaftResult) -> list[tuple[float, float, float]]:
    """Tam torkta N ≠ 0 olan bölgeler: (başlangıç, bitiş, N)."""
    dist = res.distributions
    edges = np.nonzero(dist.side != 0)[0]
    zones: list[tuple[float, float, float]] = []
    for i, j in zip(edges, edges[1:]):
        if dist.side[i] == 1 and dist.side[j] == -1 and dist.axial[i] != 0:
            start, end, value = float(dist.x[i]), float(dist.x[j]), float(dist.axial[i])
            if zones and zones[-1][1] == start and abs(zones[-1][2] - value) <= 1e-9 * abs(value):
                start = zones.pop()[0]
            zones.append((start, end, value))
    return zones


def _print_diameter(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None]) -> None:
    c = res.critical
    dist = next(case for case in res.cases if case.ratio == c.ratio).distributions
    m_res = dist.moment_resultant
    axial = bool(np.any(dist.axial))
    out_ratio = "" if c.ratio == 1 else f"{ratio_name(c.ratio)}; "
    _heading(out, "5. Kritik kesit ve minimum dolu mil çapı (von Mises)")
    if axial:
        out("σ = 32M/(πd³) + 4|N|/(πd²), τ = 16T/(πd³), σ_eş = √(σ² + 3τ²) ≤ Re/S")
    else:
        out("σ = 32M/(πd³), τ = 16T/(πd³), σ_eş = √(σ² + 3τ²) = 16/(πd³)·√(4M² + 3T²) ≤ Re/S")
    out(f"Aday kesitler ({out_ratio}x⁻ ve x⁺ ayrı ayrı):")
    eq = equivalent_moment(m_res, dist.torque)
    for i in np.nonzero(dist.side != 0)[0]:
        xlabel = f"{fmt(dist.x[i] * MM, 1)}{side_label(int(dist.side[i]))}"
        if axial:
            d = min_solid_diameter(m_res[i], dist.torque[i], inp.yield_strength, inp.safety_factor, dist.axial[i])
            out(f"  x = {xlabel:>8} mm: M = {fmt(m_res[i])} N·m, T = {fmt(dist.torque[i])} N·m, "
                f"N = {fmt(dist.axial[i])} N → d = {fmt(d * MM)} mm")
        else:
            out(f"  x = {xlabel:>8} mm: √(4·{fmt(m_res[i])}² + 3·{fmt_signed(dist.torque[i])}²) = {fmt(eq[i])} N·m")
    normal = f", N = {fmt(c.axial)} N" if axial else ""
    out(f"Kritik kesit: x = {fmt(c.x * MM, 1)}{side_label(c.side)} mm, M = {fmt(c.moment)} N·m, "
        f"T = {fmt(c.torque)} N·m{normal}{case_note(c.ratio)}")
    if c.axial:
        out("d = [16·S/(π·Re) · √(4·(M + |N|·d/8)² + 3T²)]^(1/3), d iki tarafta da olduğu için yinelemeyle")
        out(f"  = [16·{fmt(inp.safety_factor)}/(π·{fmt(inp.yield_strength / 1e6, 1)}·10⁶) · "
            f"√(4·({fmt(c.moment)} + {fmt(abs(c.axial))}·{fmt(res.min_diameter, 5)}/8)² + 3·{fmt_signed(c.torque)}²)]^(1/3)")
    else:
        out("d = [16·S/(π·Re) · √(4M² + 3T²)]^(1/3)")
        out(f"  = [16·{fmt(inp.safety_factor)}/(π·{fmt(inp.yield_strength / 1e6, 1)}·10⁶) · "
            f"√(4·{fmt(c.moment)}² + 3·{fmt_signed(c.torque)}²)]^(1/3)")
    out(f"  = [{inp.safety_factor * 16 / (math.pi * inp.yield_strength):.4e} · {fmt(c.equivalent)}]^(1/3)".replace(".", ","))
    out(f"  = {fmt(res.min_diameter, 5)} m = {fmt(res.min_diameter * MM, 2)} mm")
    out("")
    out(f"SONUÇ: d_min = {fmt(res.min_diameter * MM, 2)} mm")


def print_report(inp: ShaftInput, res: ShaftResult, out: Callable[[str], None] = print) -> None:
    n_rpm = inp.omega * 60.0 / (2.0 * math.pi)
    out("=" * 64)
    out("MİL BOYUTLANDIRMA – 1. AŞAMA (statik, von Mises)")
    out("=" * 64)
    _print_inputs(inp, out, n_rpm)

    _heading(out, "1. Tork")
    out("ω = 2π·n/60")
    out(f"  = 2π·{fmt(n_rpm, 1)}/60 = {fmt(inp.omega, 3)} rad/s")
    out("T = P/ω")
    out(f"  = {fmt(inp.power, 0)} / {fmt(inp.omega, 3)} = {fmt(res.torque, 3)} N·m")

    _print_forces(inp, res, out)
    _print_reactions(inp, res, out)
    _print_distributions(inp, res, out)
    _print_diameter(inp, res, out)


STAGE1_COLUMNS = ("T [N·m]", "Ft [N]", "Fr [N]", "R_A [N]", "R_B [N]", "M_max [N·m]", "Kritik x [mm]", "d_min [mm]")


def stage1_table(inp: ShaftInput, res: ShaftResult) -> tuple[tuple[str, ...], list[str]]:
    """1. aşama özetinin (sütunlar, satır) içeriği (PDF ve arayüz). Kuvvetler force_rows'tadır."""
    if inp.basic:
        return STAGE1_COLUMNS, stage1_row(res)
    c = res.critical
    a = worst(res.cases, lambda case: case.reaction_a.resultant)
    b = worst(res.cases, lambda case: case.reaction_b.resultant)
    cells = [("T [N·m]", fmt(res.torque)),
             ("R_A [N]", fmt(a.reaction_a.resultant, 1) + case_note(a.ratio)),
             ("R_B [N]", fmt(b.reaction_b.resultant, 1) + case_note(b.ratio))]
    if res.has_axial:
        x = worst(res.cases, lambda case: abs(case.axial_reaction))
        cells.append((f"R_x [N], yatak {inp.locating}", fmt(abs(x.axial_reaction), 1) + case_note(x.ratio)))
    cells += [("M_max [N·m]", fmt(res.max_moment) + case_note(res.max_moment_ratio)),
              ("Kritik x [mm]", f"{fmt(c.x * MM, 1)}{side_label(c.side)}{case_note(c.ratio)}"),
              ("d_min [mm]", fmt(res.min_diameter * MM))]
    return tuple(name for name, _ in cells), [value for _, value in cells]


FORCE_COLUMNS = ("Yük", "x [mm]", "Ft [N]", "Fr [N]", "Fa [N]", "F [N]", "Düşey [N]", "Yatay [N]", "Eksenel [N]")


def force_rows(inp: ShaftInput, res: ShaftResult) -> list[list[str]]:
    """FORCE_COLUMNS sırasıyla tam torktaki kuvvetler; F kayış kuvveti ya da ek kuvvetin büyüklüğü."""
    rows, loads = [], iter(res.forces)
    for name, e, mag in zip(element_names(inp), inp.elements, res.element_forces):
        if e.kind == "coupling":
            continue
        f = next(loads)
        sizes = ["–", "–", "–", fmt(mag.belt, 1)] if e.kind == "pulley" else \
            [fmt(mag.tangential, 1), fmt(mag.radial, 1), fmt(mag.axial, 1) if mag.axial else "–", "–"]
        rows.append([name, fmt(e.x * MM, 1), *sizes, *(fmt(v, 1) for v in (f.fy, f.fz, f.fx))])
    for f in loads:
        size = math.sqrt(f.fy ** 2 + f.fz ** 2 + f.fx ** 2)
        rows.append([f.label, fmt(f.x * MM, 1), "–", "–", "–", fmt(size, 1),
                     *(fmt(v, 1) for v in (f.fy, f.fz, f.fx))])
    return rows


def stage1_row(res: ShaftResult) -> list[str]:
    """STAGE1_COLUMNS sırasıyla temel düzenin 1. aşama özeti."""
    c = res.critical
    return [fmt(res.torque), fmt(res.tangential_force, 1), fmt(res.radial_force, 1),
            fmt(res.reaction_a.resultant, 1), fmt(res.reaction_b.resultant, 1), fmt(res.max_moment),
            f"{fmt(c.x * MM, 1)}{side_label(c.side)}", fmt(res.min_diameter * MM)]

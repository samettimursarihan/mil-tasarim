"""5. aşama raporu: rijitlik hesabının adımları ve özet tabloları (terminal, PDF ve arayüz)."""

from __future__ import annotations

from collections.abc import Callable

from .assembly import num_mm
from .cad_checks import KIND_WARNING
from .elements import angle_text, genitive, locative
from .fatigue import STATUS_FAIL
from .models import ShaftInput
from .report import case_note, fmt, ratio_name
from .selection import STATUS_OK
from .spline import step_profiles
from .stiffness import (
    RPM,
    CaseBending,
    Peak,
    StiffnessResult,
    area,
    poisson_ratio,
    sci,
    second_moment,
    shear_coefficient,
    tr_g,
    tr_int,
)

UM = 1e6
NO_CHECK = "–"
STIFFNESS_COLUMNS = ("Büyüklük", "Değer", "Konum", "Sınır", "Durum")
CRITICAL_COLUMNS = ("Kritik devir", "n_kr [d/dk]", "n/n_kr", "Yasak bölge", "Durum")


def _heading(out: Callable[[str], None], text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


def _um(value: float) -> str:
    return f"{fmt(value * UM)} µm".replace("-", "−")


def _peak_um(p: Peak) -> str:
    return _um(p.value) + case_note(p.ratio)


def _between(r: StiffnessResult) -> str:
    """'dişli–kaplin arası'."""
    return f"{r.names[0].lower()}–{r.names[1].lower()} arası"


def _where(r: StiffnessResult, p: Peak) -> str:
    name = r.place(p.x).replace("-", "−")
    return name if name.startswith("x =") else f"{name} (x = {fmt(p.x * 1e3, 1)} mm)".replace("-", "−")


def stiffness_rows(r: StiffnessResult) -> list[list[str]]:
    """STIFFNESS_COLUMNS sırasıyla özet satırları."""
    x = dict(r.places)

    def at(name: str) -> str:
        return f"x = {fmt(x[name] * 1e3, 1)} mm"

    def state(ok: bool) -> str:
        return STATUS_OK if ok else STATUS_FAIL

    y_limit, t_limit = _um(r.deflection_limit), f"{tr_g(r.slope_limit)} rad"
    worst = r.twist_worst
    elements = [[f"{locative(name, kind)} sehim", _peak_um(p), at(name.lower()), NO_CHECK, NO_CHECK]
                for name, kind, p in zip(r.names, r.kinds, r.y_elements)]

    def slope(p: Peak) -> str:
        return f"{sci(p.value)} rad{case_note(p.ratio)}"

    return [
        *elements,
        ["Yataklar arası en büyük sehim", _peak_um(r.y_span), _where(r, r.y_span), NO_CHECK, NO_CHECK],
        ["En büyük |sehim|, tüm mil", _um(abs(r.y_max.value)) + case_note(r.y_max.ratio), _where(r, r.y_max), y_limit,
         state(r.deflection_ok)],
        ["A yatağında eğim", slope(r.at_a), at("A yatağı"), NO_CHECK, NO_CHECK],
        ["B yatağında eğim", slope(r.at_b), at("B yatağı"), NO_CHECK, NO_CHECK],
        ["En büyük |eğim|, tüm mil", slope(r.slope_max._replace(value=abs(r.slope_max.value))),
         _where(r, r.slope_max), t_limit, state(r.slope_ok)],
        ["Burulma, ortalama", f"{fmt(r.twist_mean, 5)} rad/m", _between(r), NO_CHECK, NO_CHECK],
        ["Burulma, en büyük yerel", f"{fmt(worst.rate, 5)} rad/m", worst.place,
         f"{tr_g(r.twist_limit)} rad/m", STATUS_OK if r.twist_ok else KIND_WARNING],
    ]


def critical_rows(r: StiffnessResult) -> list[list[str]]:
    """CRITICAL_COLUMNS sırasıyla kritik devirler."""
    return [[f"{c.mode}.", tr_int(c.speed), fmt(c.ratio, 4), r.zone_text, c.status] for c in r.critical]


def _print_table(out, columns: tuple[str, ...], rows: list[list[str]], widths: tuple[int, ...]) -> None:
    for row in (columns, *rows):
        out(" ".join(f"{c:<{w}}" for c, w in zip(row, widths)).rstrip())


def _print_basic_bending(inp: ShaftInput, r: StiffnessResult, out: Callable[[str], None]) -> None:
    """Tek dişlinin kuvvetiyle, yük düzleminde."""
    out("F = √(Ft² + Fr²); artı yön yük yönüdür. K·u = F çözülür, u = (y, θ).")
    out(f"F = {fmt(r.load)} N (x = {fmt(inp.gear.x * 1e3, 1)} mm)")
    out(f"  y_dişli  = {_um(r.y_gear)}")
    out(f"  y_kaplin = {_um(r.y_coupling)}")
    out(f"  yataklar arası en büyük: {_um(r.y_span.value)}, {_where(r, r.y_span)}")
    for title, p in (("A yatağının solunda", r.y_left), ("B yatağının sağında", r.y_right)):
        if p.value != 0:
            out(f"  {title} en büyük: {_um(p.value)}, {_where(r, p)}")
    out(f"  θ_A = {sci(r.slope_a)} rad, θ_B = {sci(r.slope_b)} rad")


def _print_bending(inp: ShaftInput, r: StiffnessResult, out: Callable[[str], None]) -> None:
    if r.two_planes:
        out("Düşey ve yatay düzlem ayrı çözülür: K·u = F, u = (δ, θ).")
        out("Kuvvetler δ serbestliğine, −ΔM dönme serbestliğine etkir." if any(e.kind == "gear" and e.helix_angle for e in inp.elements)
            else "Kuvvetler δ serbestliğine etkir.")
        out("|δ| = √(δ_y² + δ_z²), |θ| = √(θ_y² + θ_z²); y düşey, z yatay düzlem.")
    else:
        direction = r.cases[0].direction
        towards = "" if direction is None else f": {angle_text(*direction)}"
        out(f"Bütün kuvvetler aynı düzlemde. Artı yön ilk kuvvetin yönüdür{towards}. K·u = F çözülür, u = (δ, θ).")
    for case in r.cases:
        if len(r.cases) > 1:
            out(f"{ratio_name(case.ratio)}:")
        for name, p in zip(r.names, case.y_elements):
            out(f"  {name}: δ = {_resultant(case, 0, p, UM, 2)} µm")
        out(f"  yataklar arası en büyük: {_um(case.y_span.value)}, {_where(r, case.y_span)}")
        for title, p in (("A yatağının solunda", case.y_left), ("B yatağının sağında", case.y_right)):
            if p.value != 0:
                out(f"  {title} en büyük: {_um(p.value)}, {_where(r, p)}")
        for name, p in (("θ_A", case.slope_a), ("θ_B", case.slope_b)):
            out(f"  {name} = {_resultant(case, 1, p, 1e4, 4, '·10⁻⁴')} rad")
        out(f"  |θ|max = {sci(abs(case.slope_max.value))} rad, {_where(r, case.slope_max)}")
    if len(r.cases) > 1:
        out("Kararlar bütün yük durumlarının en büyüğüyle verilir.")


def _resultant(case: CaseBending, quantity: int, p: Peak, scale: float, digits: int, power: str = "") -> str:
    """İki düzlemde '√((3,91)² + (31,07)²) = 31,32', tek düzlemde yalnız değer. power: '·10⁻⁴' gibi çarpan."""
    value = fmt(p.value * scale, digits).replace("-", "−") + power
    parts = case.components(quantity, p.x)
    if len(parts) == 1:
        return value
    terms = " + ".join(f"({fmt(v * scale, digits)})²" for v in parts).replace("-", "−")
    return f"√({terms}){power} = {value}"


def _widths(columns: tuple[str, ...], rows: list[list[str]], widths: tuple[int, ...]) -> tuple[int, ...]:
    """En az verilen genişlik; uzun hücrede genişler."""
    return tuple(max(w, *(len(row[i]) + 1 for row in (columns, *rows))) for i, w in enumerate(widths))


def print_stiffness_report(inp: ShaftInput, r: StiffnessResult, overall: str,
                           out: Callable[[str], None] = print, details_only: bool = False) -> None:
    """details_only=True: özet tablo, uyarılar ve sonuç yazılmaz (PDF ve arayüz ayrıca gösterir)."""
    st, fat = inp.stiffness, inp.fatigue
    assert st is not None and fat is not None
    e_gpa, g_gpa = tr_g(st.e_modulus / 1e9), tr_g(st.g_modulus / 1e9)
    out("")
    out("=" * 64)
    out("5. AŞAMA – RİJİTLİK (SEHİM, EĞİM, KRİTİK DEVİR, BURULMA)")
    out("=" * 64)
    out(f"E = {e_gpa} GPa, G = {g_gpa} GPa, ρ = {tr_g(st.density)} kg/m³ ({st.density_source})")
    out(f"{r.names[0]} kütlesi = {tr_g(st.masses[0])} kg, {r.names[1].lower()} kütlesi = {tr_g(st.masses[1])} kg")

    _heading(out, "1. Kiriş modeli")
    mesh = f"{len(r.beam.x) - 1} eleman, {len(r.beam.x)} düğüm. Yataklar rijit basit mesnet (y = 0)."
    if r.simple is not None:
        nu = poisson_ratio(st.e_modulus, st.g_modulus)
        out(f"Timoshenko kiriş elemanları (kayma etkisi hesaba katıldı): {mesh}")
        out(f"ν = E/(2G) − 1 = {e_gpa}/(2·{g_gpa}) − 1 = {fmt(nu, 4)}")
        out(f"κ = 6(1 + ν)/(7 + 6ν) = {fmt(shear_coefficient(nu), 4)} (dolu dairesel kesit)")
        out("Elemanın kayma sayısı = 12·E·I/(κ·G·A·L²), L: eleman boyu. Eğim θ, kesitin dönmesidir.")
    else:
        out(f"Euler-Bernoulli kiriş elemanları (basit kiriş teorisi, kayma etkisi kapalı): {mesh}")
    out("I = πd⁴/64, A = πd²/4, kütle/boy = ρ·A")
    if inp.splines:
        out("Kamalı kademede d kamaların iç çapıdır; I, A ve kütle onunla hesaplanır.")
    for s, profile in step_profiles(inp):
        d = s.diameter if profile is None else profile.inner
        spline = "" if profile is None else f" ({profile.name}), iç çap Ø{num_mm(d)}"
        i = second_moment(d)
        out(f"  {num_mm(s.start)}…{num_mm(s.end)} mm, Ø{num_mm(s.diameter)}{spline}: I = {fmt(i * 1e12, 0)} mm⁴, "
            f"E·I = {fmt(st.e_modulus * i, 1)} N·m², kütle/boy = {fmt(st.density * area(d), 3)} kg/m")

    _heading(out, "2. Sehim ve eğim")
    if inp.basic:
        _print_basic_bending(inp, r, out)
    else:
        _print_bending(inp, r, out)
    symbol = "|y|max" if inp.basic else "|δ|max"
    out(f"Sehim sınırı = {tr_g(st.deflection_ratio)}·l = {tr_g(st.deflection_ratio)}·{num_mm(r.span)} mm = "
        f"{_um(r.deflection_limit)}")
    out(f"  {symbol} = {_um(abs(r.y_max.value))}{case_note(r.y_max.ratio)} {'≤' if r.deflection_ok else '>'} {_um(r.deflection_limit)} "
        f"→ {STATUS_OK if r.deflection_ok else STATUS_FAIL}")
    out(f"  |θ|max = {sci(abs(r.slope_max.value))} rad ({_where(r, r.slope_max)}){case_note(r.slope_max.ratio)} "
        f"{'≤' if r.slope_ok else '>'} {tr_g(r.slope_limit)} rad → {STATUS_OK if r.slope_ok else STATUS_FAIL}")
    if r.simple is not None:
        main = locative(r.names[r.main_index].lower(), r.kinds[r.main_index])
        out(f"Kayma etkisi olmasaydı: {main} sehim {_um(r.simple.y_gear)}, en büyük sehim "
            f"{_um(abs(r.simple.y_max.value))}, n_kr1 {tr_int(r.simple.first_speed)} d/dk")

    _heading(out, "3. Kritik devirler")
    out("det(K − ω²·M) = 0, n_kr = 60·ω/(2π)")
    rotary = " ve kesitlerin dönme eylemsizliği" if r.simple is not None else ""
    out(f"M: milin yayılı kütlesi (tutarlı kütle matrisi){rotary} + {r.names[0].lower()} ve {genitive(r.names[1])} "
        "noktasal kütleleri")
    for c in r.critical:
        out(f"  n_kr{c.mode} = {tr_int(c.speed)} d/dk, n/n_kr{c.mode} = {fmt(r.speed, 1)}/{tr_int(c.speed)} = "
            f"{fmt(c.ratio, 4)} → {'KRİTİK BÖLGEDE' if c.in_zone else 'bölge dışında'}")
    out(f"Yasak bölge: n/n_kr = {r.zone_text} (sınırlar dahil) → {STATUS_OK if r.speed_ok else STATUS_FAIL}")
    if r.hand_index is None:
        out("El kontrolü yapılmadı: dişli ya da kasnak yok.")
    elif r.hand_speed is None:
        out(f"El kontrolü yapılmadı: {r.names[r.hand_index].lower()} kütlesi 0.")
    else:
        out(f"El kontrolü (yalnız {r.names[r.hand_index].lower()} kütlesi; karara katılmaz):")
        if inp.basic:
            out(f"  c = F/y = {fmt(r.load)}/({fmt(r.y_gear * UM)}·10⁻⁶) = {sci(r.hand_stiffness)} N/m")
        else:
            out("  δ₁₁: elemanın yerindeki birim kuvvetin aynı yerdeki sehmi")
            out(f"  c = 1/δ₁₁ = 1/({sci(1 / r.hand_stiffness)}) = {sci(r.hand_stiffness)} N/m")
        out(f"  ω = √(c/m) = √({sci(r.hand_stiffness)}/{tr_g(st.masses[r.hand_index])}) = "
            f"{fmt(r.hand_speed / RPM, 1)} rad/s → n = {tr_int(r.hand_speed)} d/dk")

    _heading(out, f"4. Burulma açısı ({_between(r)})")
    torque = r.twist[0].rate * st.g_modulus * 2 * second_moment(r.twist[0].diameter)
    out("φ = Σ T·L/(G·Ip), Ip = πd⁴/32, yerel değer = T/(G·Ip)")
    for s in r.twist:
        spline = f" ({s.profile} kademesi, iç çap)" if s.profile else ""
        out(f"  {num_mm(s.start)}…{num_mm(s.end)} mm, Ø{num_mm(s.diameter)}{spline}: T/(G·Ip) = {fmt(torque, 3)}/({g_gpa}·10⁹·"
            f"{sci(2 * second_moment(s.diameter))}) = {fmt(s.rate, 5)} rad/m, φ = {sci(s.angle)} rad")
    length = sum(s.end - s.start for s in r.twist)
    out(f"  φ = {sci(r.angle)} rad, ortalama = φ/L = {sci(r.angle)}/{fmt(length, 3)} = {fmt(r.twist_mean, 5)} rad/m")
    worst = r.twist_worst
    out(f"  en büyük yerel = {fmt(worst.rate, 5)} rad/m ({worst.place}) "
        f"{'≤' if r.twist_ok else '>'} {tr_g(r.twist_limit)} rad/m → {STATUS_OK if r.twist_ok else KIND_WARNING}")
    out(f"  Sınırı sağlayan düz mil çapı: d = [32T/(π·G·φ')]^(1/4) = {fmt(r.twist_diameter * 1e3)} mm")
    out("  Burulma sınırı öneridir; aşılması genel sonucu değiştirmez.")

    if details_only:
        return
    _heading(out, "5. Rijitlik özeti")
    rows, widths = stiffness_rows(r), (31, 16, 24, 13, 8)
    _print_table(out, STIFFNESS_COLUMNS, rows, widths if inp.basic else _widths(STIFFNESS_COLUMNS, rows, widths))
    out("")
    _print_table(out, CRITICAL_COLUMNS, critical_rows(r), (13, 12, 8, 12, 8))
    if r.reasons:
        out("")
        out("YETERSİZ gerekçeleri:")
        for text in r.reasons:
            out(f"  • {text}")
    if r.notices:
        out("")
        out("Rijitlik uyarıları:")
        for n in r.notices:
            out(f"  • {n.kind}: {n.text}")
    out("")
    out(f"5. AŞAMA SONUCU: {r.status}")
    out(f"GENEL SONUÇ (TÜM AŞAMALAR): {overall}")

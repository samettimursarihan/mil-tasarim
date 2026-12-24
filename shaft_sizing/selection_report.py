"""3. aşama terminal raporu: rulmanlar, federler, montaj, çakışma, omuzlar, parça listesi, genel sonuç."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

from .assembly import AxialSupport, num_mm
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
from .fatigue import STATUS_FAIL, FatigueResult
from .fatigue_report import fmt_safety
from .input_loader import DEFAULT_CATALOG
from .keys import KeyResult
from .models import ShaftInput
from .report import case_note, fmt, key_axial_note, key_torsion_note, num, ratio_name
from .selection import SelectionResult
from .stiffness import StiffnessResult

MM = 1e3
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
    out("3. AŞAMA – RULMAN VE FEDER SEÇİMİ")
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

    if sres.keys:
        _heading(out, "2. Federler")
        if (note := key_torsion_note(inp)) is not None:
            out(f"Not: {note}")
        if (note := key_axial_note(inp)) is not None:
            out(f"Not: {note}")
        for k in sres.keys:
            _print_key(out, k)

    _heading(out, "3. Montaj kontrolü")
    out("Koşul: oturma kademesinden mil ucuna kadar o taraftaki hiçbir kademe çapı oturma çapından büyük olmamalı.")
    for m in sres.mounting:
        left = "uygun" if m.from_left else "engel var"
        right = "uygun" if m.from_right else "engel var"
        result = f"{m.side} uçtan takılır" if m.side else "monte edilemez → YETERSİZ"
        out(f"  {m.label:<8} x = {fmt(m.x * MM, 1):>6} mm, Ø{num_mm(m.seat_diameter)}: "
            f"sol {left}, sağ {right} → {result}")

    _heading(out, "4. Çakışma kontrolü (rulman ve göbek genişlikleri)")
    for s in sres.spans:
        out(f"  {s.label:<28} {fmt(s.start * MM, 1):>7} … {fmt(s.end * MM, 1):>7} mm")
    if sres.collisions:
        for a, b in sres.collisions:
            out(f"  ÇAKIŞMA: {a.label} ile {b.label} üst üste biniyor → YETERSİZ")
    else:
        out("  Çakışma yok.")

    if sres.supports:
        _heading(out, "5. Eksenel kuvvetin dayandığı yüzeyler")
        out("Boşluk varsa araya burç konur ya da kademe sınırı kaydırılır.")
        for s in sres.supports:
            out(f"  {_support_text(s)}")
        if sres.shoulder_note is not None:
            out(f"Not: {sres.shoulder_note}")

    if details_only:
        return
    _heading(out, f"{6 if sres.supports else 5}. Parça listesi")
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
        reasons += [f"{k.spec.name}: {'; '.join(k.reasons)}" for k in sres.keys if k.status == STATUS_FAIL]
        reasons += [f"{m.label}: monte edilemez" for m in sres.mounting if m.status == STATUS_FAIL]
        reasons += [f"{a.label} ile {b.label} çakışıyor" for a, b in sres.collisions]
    if stiff is not None:
        reasons += stiff.reasons
    return reasons

"""Dişli çiftinin terminal raporu: formül, sayıların yerine konması, sonuç."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from shaft_sizing.report import fmt, fmt_signed

from .design import (
    COMPUTED,
    GIVEN,
    MIN_TOTAL_CONTACT,
    UNDERCUT_TOL,
    corner_text,
    factor_sources,
    required_module_exponents,
    tip_limit,
)
from .body import MIN_RIM, RIM_CONSTANTS, RIM_FAIL, RIM_OK, THIN_RIM, bore_reach, keyway_area, keyway_size, rim_state
from .formatting import plain, significant as _sig
from .geometry import involute, tool_tip_half_width
from .models import GEAR_NAMES, WARNING, GearDesign, GearMaterial, GearPairInput, GearPairResult, Pair
from .strength import low_load_rule
from .tables import KV_CONSTANTS, QUALITY_FACTORS, SIZE_FACTORS
from .transfer import shaft_values

Out = Callable[[str], None]
NAMES = tuple(n.capitalize() for n in GEAR_NAMES)
SIZE_CLASS_NAMES = {"normal": "normal", "hard": "sert", "cast": "döküm"}

ASSUMPTIONS = (
    "Sürekli çalışma (sonsuz ömür) ve sabit yük; zamanla değişen yük KA ile hesaba girer.",
    "Tablodaki malzemede mukavemet aralığının alt sınırı kullanılır.",
    "Ölçüler boşluksuz anma ölçüleridir; diş kalınlığı payı ve yan boşluk yok.",
)
SOLID_BODY = "Dişliler dolu gövdelidir; feder yuvasıyla diş dibi arasındaki kalınlık denetlenmez."
BORED_BODY = ("Delik ile diş dibi arasındaki kalınlık (sR) denetlenir ve ince gövde YB ile hesaba katılır; milin göbeği "
              "desteklemesi sayılmaz, bu güvenli taraftadır.")
NO_BORE = "Deliği girilmeyen dişli ({}) dolu gövdeli sayılır, gövdesi denetlenmez."
PLAIN_DISC = "Kütle, gövdesi boşaltılmamış (düz disk) dişli içindir."
RIGID_SHAFT = "KHβ = 1,25 rijit mil ve yatak içindir; esnek milde ya da konsol dişlide factors.kh_beta girin."
NO_LUBRICATION = "Yağ ve yüzey pürüzlülüğü girilmedi: ZL = ZV = ZR = 1."
NO_MODULE = "Serideki hiçbir modül yetmiyor."
OUT_OF_SCOPE = ("Kapsam dışı: iç dişli, konik dişli, sonsuz vida, planet dişli; yenme (scuffing), aşınma ve ısınma "
                "hesaplanmaz.")


# ------------------------------------------------------------------ yazım yardımcıları

def _deg(angle: float, digits: int = 4) -> str:
    return f"{fmt(math.degrees(angle), digits)}°"


def exact_deg(angle: float) -> str:
    """Girilen açı, gereksiz sıfır yazmadan."""
    return f"{plain(round(math.degrees(angle), 6))}°"


def _signed(value: float, digits: int = 4) -> str:
    return fmt_signed(value, digits)


def _heading(out: Out, text: str) -> None:
    out("")
    out(text)
    out("-" * len(text))


class JoinedLine(str):
    """Üstündekinden ayrılmayan satır (tablo satırı, formülün altındaki sayılar); PDF'te sayfa bununla başlamaz."""
    joined = True


def _table(out: Out, rows: Sequence[Sequence[str]], left: int = 1) -> None:
    """Sütunları hizalı tablo; ilk `left` sütun sola, ötekiler sağa dayalı."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for number, row in enumerate(rows):
        cells = [c.ljust(w) if i < left else c.rjust(w) for i, (c, w) in enumerate(zip(row, widths))]
        text = "  ".join(cells).rstrip()
        out(JoinedLine(text) if number else text)


def _formula(out: Out, name: str, formula: str, *steps: str, indent: str = "") -> None:
    """'ad = formül' satırı, altında '= sayılar = sonuç' satırları."""
    out(f"{indent}{name} = {formula}")
    for step in steps:
        out(f"{indent}{' ' * len(name)} = {step}")


def _pair_steps(out: Out, name: str, formula: str, steps: Sequence[str], indent: str = "") -> None:
    """İki dişli için ayrı hesaplanan büyüklük: formül bir kez, sayılar pinyon ve çark için."""
    out(f"{indent}{name} = {formula}")
    width = max(map(len, GEAR_NAMES))
    for gear, step in zip(GEAR_NAMES, steps):
        out(JoinedLine(f"{indent}  {gear.ljust(width)}: {step}"))


# ------------------------------------------------------------------ girdiler

def material_text(m: GearMaterial) -> str:
    """Malzemenin adı, aralıkları ve kullanılan değerler."""
    if m.root_range is None or m.contact_range is None:
        values = f"σFM = {plain(m.root_strength)} MPa, pHlim = {plain(m.contact_strength)} MPa (girildi)"
    else:
        parts = []
        for symbol, (low, high) in (("σFM", m.root_range), ("pHlim", m.contact_range)):
            interval = f"{plain(low)}…{plain(high)} MPa, alt sınır " if high > low else ""
            parts.append(f"{symbol} = {interval}{plain(low)} MPa")
        values = f"{m.group}; {'; '.join(parts)} (tablodan)"
    name = f"{m.name}: " if m.root_range is not None else ""
    return (f"{name}{values}; E = {plain(m.e_modulus / 1e3)} GPa, ν = {plain(m.poisson)}, "
            f"ρ = {plain(m.density)} kg/m³; "
            f"{'sertleştirilmiş' if m.hardened else 'sertleştirilmemiş'}, YX grubu {SIZE_CLASS_NAMES[m.size_class]}")


def application_text(inp: GearPairInput) -> str:
    if inp.application is None:
        return f"KA = {plain(inp.application_factor)} (girildi)"
    driver, machine = inp.application
    return f"KA = {plain(inp.application_factor)} (tablodan: {driver}, {machine} iş makinesi)"


def hand_text(inp: GearPairInput) -> str:
    """'(pinyon sağ, çark sol)': helis yönleri"""
    first, second = ("sağ", "sol") if inp.pinion_hand == "right" else ("sol", "sağ")
    return f"(pinyon {first}, çark {second})"


def body_text(inp: GearPairInput, i: int) -> str:
    """'delik 28 mm, feder yuvası b = 8 mm, t2 = 3,3 mm (DIN 6885)'"""
    if not inp.bore[i]:
        return "deliksiz"
    if not inp.keyway[i]:
        return f"delik {plain(inp.bore[i])} mm, feder yuvası yok"
    width, depth = keyway_size(inp.bore[i])
    return f"delik {plain(inp.bore[i])} mm, feder yuvası b = {plain(width)} mm, t2 = {plain(depth)} mm (DIN 6885)"


def _print_inputs(inp: GearPairInput, out: Out) -> None:
    load = f"Güç P = {plain(inp.power_kw)} kW" if inp.torque is None else f"Pinyondaki tork T1 = {plain(inp.torque / 1e3)} N·m"
    out(f"{load}, pinyonun devri n1 = {plain(inp.speed_rpm)} d/dk")
    kind = "düz dişli" if inp.helix_angle == 0 else f"helis dişli, β = {exact_deg(inp.helix_angle)} {hand_text(inp)}"
    out(f"Diş sayıları: z1 = {inp.teeth[0]} (pinyon), z2 = {inp.teeth[1]} (çark); {kind}; "
        f"αn = {exact_deg(inp.pressure_angle)}; kalite {inp.quality} (DIN 3961)")
    module = "modülü program seçer" if inp.module is None else f"mn = {plain(inp.module)} mm"
    width = f"b = {plain(inp.width)} mm" if inp.width_ratio is None else f"genişlik oranı ψ = b/(π·mn) = {plain(inp.width_ratio)}"
    out(f"Modül ve genişlik: {module}, {width}")
    if inp.center_distance is None:
        out(f"Profil kaydırma: x1 = {plain(inp.profile_shift[0])}, x2 = {plain(inp.profile_shift[1])}")
    else:
        share = "x1'i program böler" if inp.pinion_shift is None else f"x1 = {plain(inp.pinion_shift)} (girildi)"
        out(f"Eksen aralığı a = {plain(inp.center_distance)} mm (girildi); profil kaydırma bundan hesaplanır, {share}")
    e = tool_tip_half_width(inp.pressure_angle, inp.tool.dedendum, inp.tool.tip_radius)
    out(f"Takım: hf = {plain(inp.tool.dedendum)}, ρf = {plain(inp.tool.tip_radius)} (mn'in katı)")
    out(f"  E = π/4 − hf·tan(αn) − (1 − sin(αn))·ρf/cos(αn) = π/4 − {plain(inp.tool.dedendum)}·tan({exact_deg(inp.pressure_angle)}) "
        f"− (1 − sin({exact_deg(inp.pressure_angle)}))·{plain(inp.tool.tip_radius)}/cos({exact_deg(inp.pressure_angle)}) = "
        f"{fmt(e, 5)}")
    for name, material in zip(NAMES, inp.materials):
        out(f"{name}: {material_text(material)}")
    if any(inp.bore):
        for i, name in enumerate(NAMES):
            out(f"{name} gövdesi: {body_text(inp, i)}")
    out(application_text(inp))
    lubrication = []
    if inp.lubrication.viscosity_40 is not None:
        lubrication.append(f"ν40 = {plain(inp.lubrication.viscosity_40)} mm²/s")
    if inp.lubrication.roughness is not None:
        lubrication.append("Rz = " + " / ".join(plain(r) for r in inp.lubrication.roughness) + " µm (pinyon / çark)")
    if lubrication:
        out(f"Yağlama: {', '.join(lubrication)}")
    loading = "dişler iki yönde de zorlanıyor" if inp.reversing else "dişler tek yönde zorlanıyor"
    out(f"Hedef emniyet: SFmin = {plain(inp.root_safety)}, SHmin = {plain(inp.flank_safety)}; {loading}")


def _print_torque(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    """Modülden bağımsız büyüklükler."""
    t1 = _sig(r.torque / 1e3, 7)
    if inp.torque is None:
        _formula(out, "T1", "60·10⁶·P/(2π·n1)", f"60·10⁶·{plain(inp.power_kw)}/(2π·{plain(inp.speed_rpm)}) = {_sig(r.torque, 7)} "
                                               f"N·mm = {t1} N·m")
    else:
        out(f"T1 = {plain(inp.torque / 1e3)} N·m = {_sig(r.torque, 7)} N·mm (girildi)")
    out(f"u = z2/z1 = {inp.teeth[1]}/{inp.teeth[0]} = {fmt(r.ratio, 5)}")
    out(f"n2 = n1/u = {plain(inp.speed_rpm)}/{fmt(r.ratio, 5)} = {_sig(r.speed_rpm[1], 6)} d/dk")
    out(f"T2 = T1·u = {t1}·{fmt(r.ratio, 5)} = {_sig(r.torque_wheel / 1e3, 6)} N·m (kayıpsız)")


# ------------------------------------------------------------------ modül seçimi

CANDIDATE_COLUMNS = ("m [mm]", "b [mm]", "a [mm]", "v [m/s]", "SF1", "SF2", "SH1", "SH2", "Durum")


def candidate_columns(inp: GearPairInput) -> list[str]:
    """CANDIDATE_COLUMNS; delikli dişlinin gövde oranı da yazılır."""
    *columns, status = CANDIDATE_COLUMNS
    return [*columns, *(f"sR{i}/h" for i, bore in enumerate(inp.bore, start=1) if bore), status]


def candidate_rows(design: GearDesign) -> list[list[str]]:
    """candidate_columns sırasıyla denenen modüller."""
    return [[plain(c.module), plain(c.width), fmt(c.center_distance, 3), fmt(c.speed, 3),
             *(fmt(s, 3) for s in (*c.s_f, *c.s_h)), *(fmt(s / c.tooth_height, 3) for s in c.rim if s is not None),
             c.status] for c in design.candidates]


def _print_selection(design: GearDesign, out: Out) -> None:
    out("DIN 780, 1. seri küçükten büyüğe denenir; bütün hesap her modülde yeniden yapılır.")
    out(f"Aranan: iki dişlide de SF ≥ {plain(design.inp.root_safety)} ve SH ≥ {plain(design.inp.flank_safety)}"
        + (f"; delikli dişlide sR/h > {plain(MIN_RIM)}" if any(design.inp.bore) else ""))
    if design.inp.width_ratio is not None:
        out("b = ψ·π·mn, tam mm'ye yukarı yuvarlanır.")
    _table(out, [candidate_columns(design.inp), *candidate_rows(design)], left=0)
    if design.result is None:
        out(NO_MODULE)
    else:
        for c in design.candidates:
            for i, name in enumerate(GEAR_NAMES):
                if c.corner[i] and rim_state(c.rim[i], c.tooth_height) != RIM_FAIL:
                    out(f"mn = {plain(c.module)} mm: {name}da feder yuvasının köşesi diş dibine ulaşıyor "
                        f"({corner_text(design.inp, c.df[i], i)}).")
        out(f"Seçilen modül: mn = {plain(design.result.module)} mm. Bundan sonraki bölümler bu modülle.")


# ------------------------------------------------------------------ geometri

GEOMETRY_COLUMNS = ("Büyüklük", "Formül", *NAMES)


def geometry_rows(inp: GearPairInput, r: GearPairResult) -> list[list[str]]:
    """GEOMETRY_COLUMNS sırasıyla iki dişlinin ölçüleri."""
    def row(name: str, formula: str, values: Pair, digits: int = 3) -> list[str]:
        return [name, formula, *(fmt(v, digits) for v in values)]
    return [
        ["Diş sayısı z", "–", *(str(z) for z in inp.teeth)],
        row("Profil kaydırma x", "–", r.x, 4),
        row("Eşdeğer diş sayısı zn", "z/(cos²βb·cosβ)", r.virtual_teeth, 4),
        row("Taksimat dairesi d [mm]", "z·mt", r.d),
        row("Temel daire db [mm]", "d·cos(αt)", r.db),
        row("Yuvarlanma dairesi dw [mm]", "2a/(u + 1); u·dw1", r.dw),
        row("Diş başı dairesi da [mm]", "d + 2mn·(1 + x − k)", r.da),
        row("Diş dibi dairesi df [mm]", "d − 2mn·(hf − x)", r.df),
        row("Diş yüksekliği h [mm]", "(da − df)/2", (r.tooth_height, r.tooth_height)),
    ]


def _print_geometry(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    mn, alpha, beta = plain(r.module), exact_deg(inp.pressure_angle), exact_deg(inp.helix_angle)
    z1, z2 = inp.teeth
    z_sum, x_sum = z1 + z2, r.x[0] + r.x[1]
    inv_t, inv_wt = involute(r.alpha_t), involute(r.alpha_wt)
    at, awt, a_d = _deg(r.alpha_t), _deg(r.alpha_wt), fmt(r.reference_distance, 4)
    if inp.width_ratio is not None:
        out(f"b = ψ·π·mn = {plain(inp.width_ratio)}·π·{mn} = {fmt(inp.width_ratio * math.pi * r.module, 3)} mm → "
            f"yukarı yuvarlanır, b = {plain(r.width)} mm")
    out(f"mt = mn/cos(β) = {mn}/cos({beta}) = {fmt(r.transverse_module, 5)} mm")
    out(f"αt = atan(tan(αn)/cos(β)) = atan(tan({alpha})/cos({beta})) = {at}")
    out(f"βb = asin(sin(β)·cos(αn)) = asin(sin({beta})·cos({alpha})) = {_deg(r.base_helix)}")
    out(f"a_d = (z1 + z2)·mt/2 = ({z1} + {z2})·{fmt(r.transverse_module, 5)}/2 = {a_d} mm")
    out("inv(α) = tan(α) − α (α radyan)")
    if inp.center_distance is None:
        _formula(out, "inv(αwt)", "inv(αt) + 2(x1 + x2)·tan(αn)/(z1 + z2)",
                 f"inv({at}) + 2·({_signed(r.x[0])} + {_signed(r.x[1])})·tan({alpha})/({z1} + {z2}) = {fmt(inv_wt, 7)} "
                 f"→ αwt = {awt}")
        out(f"a = a_d·cos(αt)/cos(αwt) = {a_d}·cos({at})/cos({awt}) = {fmt(r.center_distance, 4)} mm")
    else:
        a = plain(inp.center_distance)
        out(f"αwt = acos(a_d·cos(αt)/a) = acos({a_d}·cos({at})/{a}) = {awt}")
        _formula(out, "x1 + x2", "[inv(αwt) − inv(αt)]·(z1 + z2)/(2·tan(αn))",
                 f"[{fmt(inv_wt, 7)} − {fmt(inv_t, 7)}]·{z_sum}/(2·tan({alpha})) = {fmt(x_sum, 5)}")
        if r.shift_balance is None:
            out(f"x1 = {plain(r.x[0])} (girildi)")
        else:
            q, half = fmt(r.shift_balance, 5), f"{_signed(x_sum, 5)}/2"
            p = math.log10(r.virtual_teeth[0] * r.virtual_teeth[1] / 100)
            zn1, zn2 = (fmt(z, 4) for z in r.virtual_teeth)
            out("x1'in payı: q = min(1; lg(u)/p), p = lg(zn1·zn2/100); p ≤ 0 ise q = 0")
            out(f"  p = lg({zn1}·{zn2}/100) = {fmt(p, 5)}")
            if p > 0:
                out(f"  q = min(1; lg({fmt(r.ratio, 5)})/{fmt(p, 5)}) = {q}")
            else:
                out("  p ≤ 0 → q = 0")
            out(f"x1 = (x1 + x2)/2 + [0,5 − (x1 + x2)/2]·q = {half} + [0,5 − {half}]·{q} = {fmt(r.x[0], 5)}")
        out(f"x2 = (x1 + x2) − x1 = {_signed(x_sum, 5)} − {_signed(r.x[0], 5)} = {fmt(r.x[1], 5)}")
    out("k: diş başı kısaltması; profil kaydırmalı çiftte diş başı boşluğunu korur (mn'in katı)")
    out(f"k = x1 + x2 − (a − a_d)/mn = {_signed(r.x[0], 5)} + {_signed(r.x[1], 5)} − ({fmt(r.center_distance, 4)} − "
        f"{a_d})/{mn} = {fmt(r.tip_shortening, 5)}")
    out("")
    _table(out, [GEOMETRY_COLUMNS, *geometry_rows(inp, r)], left=2)
    _print_mass(inp, r, out)


def _print_mass(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    out("")
    out("Kütle: m = ρ·b·A_net/10⁹" + (", A_net = A − π·delik²/4 − yuva" if any(inp.bore) else ", A_net = A")
        + " (gövdesi boşaltılmamış dişli; alanlar mm²)")
    out("  A, diş profilinin çevrelediği enine kesit alanıdır: baş yayı, evolvent, dip eğrisi (sayısal) ve dip yayı")
    if any(inp.keyway):
        out("  yuva = b·(R + t2) − [b/2·√(R² − b²/4) + R²·asin(b/(2R))], R = delik/2: yuvanın delik dışında kalan alanı; b yuvanın "
            "genişliği")
    for i, name in enumerate(NAMES):
        out(f"  {name}: A = {_sig(r.area[i], 7)}")
        bore, holes = plain(inp.bore[i]), ""
        if inp.bore[i]:
            holes = f" − π·{bore}²/4"
        if inp.keyway[i]:
            (width, depth), radius = keyway_size(inp.bore[i]), plain(inp.bore[i] / 2)
            b, area = plain(width), _sig(keyway_area(inp.bore[i], True))
            out(f"    yuva = {b}·({radius} + {plain(depth)}) − [{b}/2·√({radius}² − {b}²/4) + {radius}²·asin({b}/(2·{radius}))] = "
                f"{area}")
            holes += f" − {area}"
        if r.mass[i] is None:
            out("    m = –: " + ("delik ya da yuva diş dibine ulaşıyor, sR ≤ 0" if r.rim[i] <= 0 else
                                 "feder yuvasının köşesi diş dibine ulaşıyor"))
        else:
            total = f"({_sig(r.area[i], 7)}{holes})" if holes else _sig(r.area[i], 7)
            out(f"    m = {plain(inp.materials[i].density)}·{plain(r.width)}·{total}/10⁹ = {_sig(r.mass[i])} kg")


# ------------------------------------------------------------------ diş kontrolleri

def _print_checks(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    mn, tool, alpha = plain(r.module), inp.tool, exact_deg(inp.pressure_angle)
    beta, at, awt = exact_deg(inp.helix_angle), _deg(r.alpha_t), _deg(r.alpha_wt)
    codes = {n.code for n in r.notices}

    out("Alttan kesme:")
    base = f"{plain(tool.dedendum)} − {plain(tool.tip_radius)}·(1 − sin({alpha}))"
    _pair_steps(out, "x_min", "hf − ρf·(1 − sin(αn)) − z·sin²(αt)/(2·cos(β))",
                [f"{base} − {z}·sin({at})²/(2·cos({beta})) = {fmt(low, 4)}; x = {fmt(x, 4)} → "
                 + ("alttan kesiliyor" if f"undercut_{i}" in codes else
                    "uygun" if x >= low else f"en çok {plain(UNDERCUT_TOL)} altında, uygun")
                 for i, (z, x, low) in enumerate(zip(inp.teeth, r.x, r.x_min), start=1)], "  ")

    out("Diş başı kalınlığı:")
    out("  αat = acos(db/da), tan(βa) = tan(β)·da/d")
    out("  sat = da·[(π/2 + 2x·tan(αn))/z + inv(αt) − inv(αat)], sa = sat·cos(βa)")
    for i, name in enumerate(NAMES):
        aat, ba, da = _deg(r.tip_pressure_angle[i], 5), _deg(r.tip_helix[i]), fmt(r.da[i], 4)
        sat = r.tip_thickness[i] / math.cos(r.tip_helix[i])
        limit = tip_limit(inp.materials[i])
        out(f"  {name}: αat = acos({fmt(r.db[i], 4)}/{da}) = {aat}")
        out(f"    βa = atan(tan({beta})·{da}/{fmt(r.d[i], 4)}) = {ba}")
        out(f"    sat = {da}·[(π/2 + 2·{_signed(r.x[i], 5)}·tan({alpha}))/{inp.teeth[i]} + {fmt(involute(r.alpha_t), 7)} − "
            f"{fmt(involute(r.tip_pressure_angle[i]), 7)}] = {fmt(sat, 4)} mm")
        out(f"    sa = {fmt(sat, 4)}·cos({ba}) = {fmt(r.tip_thickness[i], 4)} mm; sınır {plain(limit)}·mn = {plain(limit)}·{mn} = "
            f"{fmt(limit * r.module, 4)} mm → " + ("ince" if f"thin_tip_{i + 1}" in codes else "uygun"))

    out("Kavrama oranı (uzaklıklar kavrama doğrusunda, pinyonun temel daireye teğet noktası N1'den):")
    out(f"  pet = π·mt·cos(αt) = π·{fmt(r.transverse_module, 5)}·cos({at}) = {fmt(r.base_pitch, 4)} mm")
    out(f"  Y = N1N2 = a·sin(αwt) = {fmt(r.center_distance, 4)}·sin({awt}) = {fmt(r.line_length, 4)} mm")
    _pair_steps(out, "L", "√[(da/2)² − (db/2)²]",
                [f"√[({fmt(da, 4)}/2)² − ({fmt(db, 4)}/2)²] = {fmt(reach, 4)} mm"
                 for da, db, reach in zip(r.da, r.db, r.tip_reach)], "  ")
    out("  L0: evolventin başladığı yer (mn'in katı); LF = r·sin(αt) − [hf − x − ρf·(1 − sin(αn))]/sin(αt), r = z/(2·cos(β))")
    for i, name in enumerate(GEAR_NAMES):
        lf, l0 = r.tool_limit[i], r.involute_start[i]
        text = (f"  LF{i + 1} = {inp.teeth[i]}/(2·cos({beta}))·sin({at}) − [{plain(tool.dedendum)} − {_signed(r.x[i], 5)} − "
                f"{plain(tool.tip_radius)}·(1 − sin({alpha}))]/sin({at}) = {fmt(lf, 4)}")
        if lf >= 0:
            out(f"{text} → L0{i + 1} = LF{i + 1}")
        else:
            out(f"{text} < 0 → takımın ucu evolventin dibini kesiyor ({name})")
            out(f"    evolvent, takım ucunun açtığı eğriyle kesiştiği yerde başlar (sayısal çözüm): L0{i + 1} = {fmt(l0, 4)}")
    out(f"  sA = max(Y − L2; mn·L01) = max({fmt(r.line_length, 4)} − {fmt(r.tip_reach[1], 4)}; "
        f"{mn}·{fmt(r.involute_start[0], 4)}) = {fmt(r.contact_start, 4)} mm")
    out(f"  sE = min(L1; Y − mn·L02) = min({fmt(r.tip_reach[0], 4)}; {fmt(r.line_length, 4)} − "
        f"{mn}·{fmt(r.involute_start[1], 4)}) = {fmt(r.contact_end, 4)} mm")
    out(f"  εα = (sE − sA)/pet = ({fmt(r.contact_end, 4)} − {fmt(r.contact_start, 4)})/{fmt(r.base_pitch, 4)} = "
        f"{fmt(r.eps_alpha, 4)}")
    out(f"  εβ = b·sin(β)/(π·mn) = {plain(r.width)}·sin({beta})/(π·{mn}) = {fmt(r.eps_beta, 4)}")
    out(f"  εαn = εα/cos²(βb) = {fmt(r.eps_alpha, 4)}/cos({_deg(r.base_helix)})² = {fmt(r.eps_alpha_n, 4)}")
    total = r.eps_alpha + r.eps_beta
    out(f"  εα + εβ = {fmt(r.eps_alpha, 4)} + {fmt(r.eps_beta, 4)} = {fmt(total, 4)}"
        + (f" ≥ {plain(MIN_TOTAL_CONTACT)} → uygun" if total >= MIN_TOTAL_CONTACT else f" < {plain(MIN_TOTAL_CONTACT)} → düşük"))

    out("Girişim: öteki dişlinin başı, dişi açan takımdan daha derine inmemeli; Y − L_öteki ≥ mn·LF")
    for i, name in enumerate(GEAR_NAMES):
        reach, needed = r.line_length - r.tip_reach[1 - i], r.module * r.tool_limit[i]
        failed = f"interference_{i + 1}" in codes
        digits = 4
        while failed and fmt(reach, digits) == fmt(needed, digits) and digits < 12:
            digits += 1
        out(f"  {name.ljust(6)}: Y − L{2 - i} = {fmt(r.line_length, digits)} − {fmt(r.tip_reach[1 - i], digits)} = "
            f"{fmt(reach, digits)} mm; mn·LF{i + 1} = {mn}·{_signed(r.tool_limit[i], digits)} = {fmt(needed, digits)} mm → "
            + ("girişim" if failed else "uygun"))

    if any(inp.bore):
        _print_rim(inp, r, out)


RIM_TEXTS = {RIM_OK: f"≥ {plain(THIN_RIM)} → uygun", RIM_FAIL: f"≤ {plain(MIN_RIM)} → YETERSİZ"}


def _print_rim(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    h = fmt(r.tooth_height, 4)
    out(f"Gövde: delik ile diş dibi arası, h = {h} mm")
    out(f"  sR = (df − delik)/2 − t2; sR/h ≥ {plain(THIN_RIM)} uygun, {plain(MIN_RIM)} < sR/h < {plain(THIN_RIM)} ince (YB > 1), "
        f"sR/h ≤ {plain(MIN_RIM)} YETERSİZ")
    for i, (name, rim) in enumerate(zip(GEAR_NAMES, r.rim)):
        if rim is None:
            out(f"  {name.ljust(6)}: deliksiz, denetlenmez")
            continue
        depth = f" − {plain(keyway_size(inp.bore[i])[1])}" if inp.keyway[i] else ""
        text = RIM_TEXTS.get(rim_state(rim, r.tooth_height), "→ ince")
        out(f"  {name.ljust(6)}: sR = ({fmt(r.df[i], 4)} − {plain(inp.bore[i])})/2{depth} = {fmt(rim, 4)} mm; sR/h = "
            f"{_signed(rim)}/{h} = {fmt(rim / r.tooth_height, 4)} {text}")
        if r.corner[i]:
            (width, t2), reach, limit = keyway_size(inp.bore[i]), bore_reach(inp.bore[i], True), r.df[i] / 2
            digits = 4
            while reach > limit and fmt(reach, digits) == fmt(limit, digits) and digits < 12:
                digits += 1
            out(JoinedLine(f"    yuvanın köşesi = √[(delik/2 + t2)² + (b/2)²] = √[({plain(inp.bore[i])}/2 + {plain(t2)})² + "
                           f"({plain(width)}/2)²] = {fmt(reach, digits)} mm ≥ df/2 = {fmt(limit, digits)} mm → YETERSİZ"))


# ------------------------------------------------------------------ kuvvetler

def _print_forces(design: GearDesign, out: Out) -> None:
    inp, r = design.inp, design.result
    beta, awt, t1 = exact_deg(inp.helix_angle), _deg(r.alpha_wt), _sig(r.torque, 7)
    out(f"v = π·d1·n1/60000 = π·{fmt(r.d[0], 4)}·{plain(inp.speed_rpm)}/60000 = {_sig(r.speed)} m/s")
    out(f"Ft = 2T1/d1 = 2·{t1}/{fmt(r.d[0], 4)} = {_sig(r.ft, 6)} N (taksimat dairesinde; mukavemet hesabı bunu kullanır)")
    out(f"Ftw = 2T1/dw1 = 2·{t1}/{fmt(r.dw[0], 4)} = {_sig(r.ft_w, 6)} N (yuvarlanma dairesinde; mile etkiyen)")
    out(f"Fr = Ftw·tan(αwt) = {_sig(r.ft_w, 6)}·tan({awt}) = {_sig(r.fr, 6)} N")
    out(f"Fa = Ft·tan(β) = {_sig(r.ft, 6)}·tan({beta}) = {_sig(r.fa, 6)} N")
    out(f"Fn = √(Ftw² + Fr² + Fa²) = √({_sig(r.ft_w, 6)}² + {_sig(r.fr, 6)}² + {_sig(r.fa, 6)}²) = {_sig(r.fn, 6)} N")
    out("Yuvarlanma dairesindeki açılar:")
    out(f"  βw = atan(tan(β)·dw1/d1) = atan(tan({beta})·{fmt(r.dw[0], 4)}/{fmt(r.d[0], 4)}) = {_deg(r.beta_w)}")
    out(f"  αwn = atan(tan(αwt)·cos(βw)) = atan(tan({awt})·cos({_deg(r.beta_w)})) = {_deg(r.alpha_wn)}")
    out("Mil hesabına (shaft_sizing) bu değerleri girin; aynı Ft, Fr ve Fa bulunur:")
    _table(out, [("  Mil tasarımındaki alan", *NAMES), *((f"  {name}", *values) for name, values in shaft_inputs(design))])


def shaft_inputs(design: GearDesign) -> list[tuple[str, tuple[str, str]]]:
    """Mil tasarımının alanları ve iki dişli için değerleri; helis yönü yalnız helis dişlide yazılır."""
    values = [shaft_values(design, i) for i in (0, 1)]
    rows = [(name, tuple(plain(v[name]) for v in values)) for name in ("power_kw", "speed_rpm")]
    if values[0]["hand"] is not None:
        rows.append(("hand", tuple(v["hand"] for v in values)))
    return rows + [(name, tuple(fmt(v[name], 4) for v in values))
                   for name in ("pitch_diameter_mm", "pressure_angle_deg", "helix_angle_deg")]


# ------------------------------------------------------------------ yük faktörleri

def _print_load_factors(inp: GearPairInput, r: GearPairResult, src: dict[str, str], out: Out) -> None:
    helical, given = inp.helix_angle > 0, inp.factors
    ea, eb, ean = fmt(r.eps_alpha, 4), fmt(r.eps_beta, 4), fmt(r.eps_alpha_n, 4)
    w, xv, u = _sig(r.line_load, 6), _sig(r.xv), fmt(r.ratio, 5)
    out(f"KA = {plain(r.k_a)} ({src['k_a']})")
    out(f"w = KA·Ft/b = {plain(r.k_a)}·{_sig(r.ft, 6)}/{plain(r.width)} = {w} N/mm")

    if given.kv is None:
        out("KV (hesaplandı):")
        out(f"  xv = (v·z1/100)·√[u²/(1 + u²)] = ({_sig(r.speed)}·{inp.teeth[0]}/100)·√[{u}²/(1 + {u}²)] = {xv}")
        out("  K3 = 2 (xv ≤ 0,2)" if r.xv <= 0.2 else
            f"  K3 = max(1; 2,071 − 0,357·xv) = max(1; 2,071 − 0,357·{xv}) = {fmt(r.k3, 4)}")
        values = zip(("Kd", "Kh"), QUALITY_FACTORS[inp.quality], KV_CONSTANTS, ("KV_düz", "KV_helis"),
                     (r.k_v_spur, r.k_v_helical))
        for symbol, factor, constant, name, value in list(values)[:2 if helical else 1]:
            out(f"  {name} = 1 + [{symbol}/max(w; 100) + {plain(constant)}]·xv·K3, {symbol} = {plain(factor)} (kalite {inp.quality})")
            out(f"  {' ' * len(name)} = 1 + [{plain(factor)}/max({w}; 100) + {plain(constant)}]·{xv}·{fmt(r.k3, 4)} = {fmt(value, 4)}")
        if helical:
            s, h = fmt(r.k_v_spur, 4), fmt(r.k_v_helical, 4)
            out(f"  KV = KV_düz − min(εβ; 1)·(KV_düz − KV_helis) = {s} − min({eb}; 1)·({s} − {h}) = {fmt(r.k_v, 4)}")
        else:
            out(f"  düz dişlide KV = KV_düz = {fmt(r.k_v, 4)}")
    else:
        out(f"KV = {plain(r.k_v)} (girildi)")

    out(f"KHβ = {plain(r.k_h_beta)} ({src['k_h_beta']})")
    if given.kf_beta is None:
        raw = r.width / r.tooth_height
        g = fmt(r.face_ratio, 4)
        out("KFβ = KHβ^N (hesaplandı), N = g²/(1 + g + g²), g = b/h, en az 3")
        out(f"  g = max({plain(r.width)}/{fmt(r.tooth_height, 4)}; 3) = max({fmt(raw, 4)}; 3) = {g}")
        out(f"  N = {g}²/(1 + {g} + {g}²) = {fmt(r.face_exponent, 4)}")
        out(f"  KFβ = {plain(r.k_h_beta)}^{fmt(r.face_exponent, 4)} = {fmt(r.k_f_beta, 4)}")
    else:
        out(f"KFβ = {plain(r.k_f_beta)} (girildi)")

    out(f"Yε = 0,25 + 0,75/εαn = 0,25 + 0,75/{ean} = {fmt(r.y_eps, 4)} (hesaplandı)")
    if r.eps_beta >= 1:
        out(f"Zε = √(1/εα) = √(1/{ea}) = {fmt(r.z_eps, 4)} (εβ ≥ 1; hesaplandı)")
    else:
        out(f"Zε = √[(4 − εα)/3·(1 − εβ) + εβ/εα] = √[(4 − {ea})/3·(1 − {eb}) + {eb}/{ea}] = {fmt(r.z_eps, 4)} (hesaplandı)")

    kind = "helis" if helical else "düz"
    if given.kh_alpha is None or given.kf_alpha is None:
        if not low_load_rule(inp, r.line_load):
            out(f"KHα ve KFα tablodan: w ≥ 100 N/mm, kalite {inp.quality}, {kind} dişli")
        else:
            reason = "w < 100 N/mm" if r.line_load < 100 else f"kalite {inp.quality} ≥ 10"
            out(f"KHα ve KFα kavrama oranından: {reason}, {kind} dişli")
    for name, field, value in (("KHα", "k_h_alpha", r.k_h_alpha), ("KFα", "k_f_alpha", r.k_f_alpha)):
        if src[field] != COMPUTED:
            out(f"{name} = {plain(value)} ({src[field]})")
        elif helical:
            out(f"{name} = max(1,4; εαn) = max(1,4; {ean}) = {fmt(value, 4)} (hesaplandı)")
        elif name == "KHα":
            out(f"KHα = max(1,2; 1/Zε²) = max(1,2; 1/{fmt(r.z_eps, 4)}²) = {fmt(value, 4)} (hesaplandı)")
        else:
            out(f"KFα = max(1,2; 1/Yε) = max(1,2; 1/{fmt(r.y_eps, 4)}) = {fmt(value, 4)} (hesaplandı)")


# ------------------------------------------------------------------ diş dibi

def _factor_text(value: float, source: str) -> str:
    """Hesaplanan faktör dört basamakla, girilen ve varsayılan olduğu gibi."""
    return fmt(value, 4) if source == COMPUTED and value != 1 else plain(value)


def _size_factor_text(r: GearPairResult, m: GearMaterial, value: float) -> str:
    if r.module <= 5:
        return "1 (mn ≤ 5 mm)"
    low, constant, slope = (plain(v) for v in SIZE_FACTORS[m.size_class])
    return (f"max({low}; {constant} − {slope}·mn) = max({low}; {constant} − {slope}·{plain(r.module)}) = {fmt(value, 4)} "
            f"({SIZE_CLASS_NAMES[m.size_class]})")


def _print_unit_factors(out: Out, src: dict[str, str], items: Sequence[tuple[str, str, Pair]]) -> None:
    """Pinyon ve çark değeri olan, hesaplanmayan faktörler."""
    for name, field, values in items:
        text = plain(values[0]) if values[0] == values[1] else f"{plain(values[0])} / {plain(values[1])} (pinyon / çark)"
        out(f"{name} = {text} ({src[field]})")


def _print_rim_factor(r: GearPairResult, out: Out) -> None:
    factor, constant = map(plain, RIM_CONSTANTS)
    h = fmt(r.tooth_height, 4)
    out(f"YB, ince gövde faktörü: YB = {factor}·ln({constant}·h/sR), sR/h ≥ {plain(THIN_RIM)} ise 1")
    for name, rim, state, value in zip(GEAR_NAMES, r.rim, r.rim_state, r.y_b):
        if rim is None:
            text = "1 (deliksiz)"
        elif state == RIM_OK:
            text = f"1 (sR/h ≥ {plain(THIN_RIM)})"
        elif state == RIM_FAIL:
            reason = f"sR/h ≤ {plain(MIN_RIM)}" if rim_state(rim, r.tooth_height) == RIM_FAIL else "yuvanın köşesi diş dibinde"
            text = (f"{factor}·ln({constant}/{plain(MIN_RIM)}) = {fmt(value, 4)} (hesaplandı; {reason}, formülün "
                    "sınırdaki değeri)")
        else:
            text = f"{factor}·ln({constant}·{h}/{fmt(rim, 4)}) = {fmt(value, 4)} (hesaplandı)"
        out(f"  {name.ljust(6)}: YB = {text}")


def _print_root(inp: GearPairInput, r: GearPairResult, src: dict[str, str], out: Out) -> None:
    mn, tool, an = plain(r.module), inp.tool, exact_deg(inp.pressure_angle)
    hf, rf = plain(tool.dedendum), plain(tool.tip_radius)
    e = tool_tip_half_width(inp.pressure_angle, tool.dedendum, tool.tip_radius)
    out("Kesit: diş eksenine 30° eğimli teğetin diş dibi eğrisine değdiği yer. Uzunluklar mn'in katı.")
    out("  G = ρf − hf + x,  H = (2/zn)·(π/2 − E) − π/3,  θ = (2G/zn)·tan(θ) − H (yinelemeyle)")
    out("  sFn = zn·sin(π/3 − θ) + √3·(G/cos(θ) − ρf),  ρF = ρf + 2G²/[cos(θ)·(zn·cos²(θ) − 2G)]")
    out("  dan = zn + (da − d)/mn,  αan = acos(zn·cos(αn)/dan)")
    out("  γa = (π/2 + 2x·tan(αn))/zn + inv(αn) − inv(αan),  αF = αan − γa")
    out("  hFa = ½·[(cos(γa) − sin(γa)·tan(αF))·dan − zn·cos(π/3 − θ) − (G/cos(θ) − ρf)]")
    out("  YFa = 6·hFa·cos(αF)/(sFn²·cos(αn))")
    out("  La = sFn/hFa,  qs = sFn/(2ρF),  YSa = (1,2 + 0,13·La)·qs^[1/(1,21 + 2,3/La)]")
    for i, (name, t) in enumerate(zip(NAMES, r.tooth)):
        zn, x = fmt(r.virtual_teeth[i], 4), _signed(r.x[i], 5)
        g, theta, gamma = _signed(t.g, 5), _deg(t.theta), _deg(t.gamma)
        aan, af, dan = _deg(t.tip_angle), _deg(t.load_angle), fmt(t.tip_diameter, 4)
        s, h, rho, la, qs = (fmt(v, 4) for v in (t.s_fn, t.h_fa, t.rho_f, t.s_fn / t.h_fa, t.q_s))
        out(f"{name}:")
        out(f"  G = {rf} − {hf} + {x} = {fmt(t.g, 5)}")
        out(f"  H = (2/{zn})·(π/2 − {fmt(e, 5)}) − π/3 = {fmt(t.h, 5)}")
        out(f"  θ = (2·{g}/{zn})·tan({theta}) − {_signed(t.h, 5)} = {fmt(t.theta, 5)} rad = {theta}")
        out(f"  sFn = {zn}·sin(π/3 − {fmt(t.theta, 5)}) + √3·({g}/cos({theta}) − {rf}) = {s}")
        out(f"  ρF = {rf} + 2·{g}²/[cos({theta})·({zn}·cos({theta})² − 2·{g})] = {rho}")
        out(f"  dan = {zn} + ({fmt(r.da[i], 4)} − {fmt(r.d[i], 4)})/{mn} = {dan}")
        out(f"  αan = acos({zn}·cos({an})/{dan}) = {aan}")
        out(f"  γa = (π/2 + 2·{x}·tan({an}))/{zn} + inv({an}) − inv({aan}) = {fmt(t.gamma, 5)} rad = {gamma}")
        out(f"  αF = {aan} − {_wrap(gamma)} = {af}")
        out(f"  hFa = 0,5·[(cos({gamma}) − sin({gamma})·tan({af}))·{dan} − {zn}·cos(π/3 − {fmt(t.theta, 5)}) − "
            f"({g}/cos({theta}) − {rf})] = {h}")
        out(f"  YFa = 6·{h}·cos({af})/({s}²·cos({an})) = {fmt(t.y_fa, 4)} (hesaplandı)")
        out(f"  La = {s}/{h} = {la}")
        out(f"  qs = {s}/(2·{rho}) = {qs}")
        out(f"  YSa = (1,2 + 0,13·{la})·{qs}^[1/(1,21 + 2,3/{la})] = {fmt(t.y_sa, 4)} (hesaplandı)")

    beta = plain(round(math.degrees(inp.helix_angle), 6))
    out(f"Yβ = 1 − min(εβ; 1)·β°/120 = 1 − min({fmt(r.eps_beta, 4)}; 1)·{beta}/120 = {fmt(r.y_beta, 4)} (hesaplandı)")
    bored = any(inp.bore)
    if bored:
        _print_rim_factor(r, out)
    rim_factors = [f"·{_factor_text(y, COMPUTED)}" if bored else "" for y in r.y_b]
    _pair_steps(out, "σF0", "Ft/(b·mn)·YFa·YSa·Yε·Yβ" + ("·YB" if bored else ""),
                [f"{_sig(r.ft, 6)}/({plain(r.width)}·{mn})·{fmt(r.y_fa[i], 4)}·{fmt(r.y_sa[i], 4)}·{fmt(r.y_eps, 4)}·"
                 f"{fmt(r.y_beta, 4)}{rim_factors[i]} = {_sig(r.sigma_f0[i])} MPa" for i in (0, 1)])
    kv, kfb, kfa = (_factor_text(v, src[f]) for v, f in ((r.k_v, "k_v"), (r.k_f_beta, "k_f_beta"), (r.k_f_alpha, "k_f_alpha")))
    _pair_steps(out, "σF", "σF0·KA·KV·KFβ·KFα",
                [f"{_sig(r.sigma_f0[i])}·{plain(r.k_a)}·{kv}·{kfb}·{kfa} = {_sig(r.sigma_f[i])} MPa" for i in (0, 1)])
    if src["y_x"] == GIVEN:
        _print_unit_factors(out, src, [("YX", "y_x", r.y_x)])
    else:
        out("YX, boyut faktörü (hesaplandı):")
        for name, m, value in zip(GEAR_NAMES, inp.materials, r.y_x):
            out(f"  {name.ljust(6)}: YX = {_size_factor_text(r, m, value)}")
    _print_unit_factors(out, src, [("YNT", "y_nt", r.y_nt), ("YδrelT", "y_delta_rel", r.y_delta_rel),
                                   ("YRrelT", "y_r_rel", r.y_r_rel)])
    sf_min = plain(inp.root_safety)
    _pair_steps(out, "σF_em", "σFM/SFmin·YNT·YδrelT·YRrelT·YX",
                [f"{plain(m.root_strength)}/{sf_min}·{plain(r.y_nt[i])}·{plain(r.y_delta_rel[i])}·{plain(r.y_r_rel[i])}·"
                 f"{_factor_text(r.y_x[i], src['y_x'])} = {_sig(r.sigma_f_allow[i])} MPa" for i, m in enumerate(inp.materials)])
    _pair_steps(out, "SF", "SFmin·σF_em/σF",
                [f"{sf_min}·{_sig(r.sigma_f_allow[i])}/{_sig(r.sigma_f[i])} = "
                 f"{_verdict(r.s_f[i], inp.root_safety)}" for i in (0, 1)])


def _wrap(angle: str) -> str:
    return f"({angle})" if angle.startswith("-") else angle


def _verdict(value: float, limit: float) -> str:
    """'2,5701 ≥ 1,4 → UYGUN'"""
    return f"{_sig(value)} " + (f"≥ {plain(limit)} → UYGUN" if value >= limit else f"< {plain(limit)} → YETERSİZ")


# ------------------------------------------------------------------ yüzey basıncı

def _print_lubrication_factors(inp: GearPairInput, r: GearPairResult, src: dict[str, str], out: Out) -> None:
    viscosity, roughness = inp.lubrication.viscosity_40, inp.lubrication.roughness
    computed = [f for f in ("z_l", "z_v", "z_r") if src[f] == COMPUTED]
    s = _sig(r.sigma_clipped)
    if computed:
        out(f"Yağlama faktörleri: σ* = min(pHlim1; pHlim2) = min({plain(inp.materials[0].contact_strength)}; "
            f"{plain(inp.materials[1].contact_strength)}) = {plain(r.sigma_star)} MPa; 850…1200 arasına kırpılınca s = "
            f"{plain(r.sigma_clipped)} MPa")
    if {"z_l", "z_v"} & set(computed):
        cl, cv = fmt(r.c_l, 5), fmt(r.c_v, 5)
        out(f"  CL = 0,83 + 0,08·(s − 850)/350 = 0,83 + 0,08·({s} − 850)/350 = {cl}")
        if "z_l" in computed:
            out(f"  ZL = CL + 4·(1 − CL)/(1,2 + 134/ν40)² = {cl} + 4·(1 − {cl})/(1,2 + 134/{plain(viscosity)})² = "
                f"{fmt(r.z_l, 4)} (hesaplandı)")
        if "z_v" in computed:
            out(f"  CV = CL + 0,02 = {cl} + 0,02 = {cv}")
            out(f"  ZV = CV + 2·(1 − CV)/√(0,8 + 32/v) = {cv} + 2·(1 − {cv})/√(0,8 + 32/{_sig(r.speed)}) = "
                f"{fmt(r.z_v, 4)} (hesaplandı)")
    if "z_r" in computed:
        c1, c2 = (fmt(c, 4) for c in r.curvature)
        out(f"  ρred = ρC1·ρC2/(ρC1 + ρC2) = {c1}·{c2}/({c1} + {c2}) = {fmt(r.reduced_radius, 4)} mm")
        out(f"  Rz10 = (Rz1 + Rz2)/2·(10/ρred)^(1/3) = ({plain(roughness[0])} + {plain(roughness[1])})/2·"
            f"(10/{fmt(r.reduced_radius, 4)})^(1/3) = {fmt(r.rz10, 4)} µm")
        out(f"  ZR = (3/Rz10)^(0,32 − 0,0002·s) = (3/{fmt(r.rz10, 4)})^(0,32 − 0,0002·{s}) = {fmt(r.z_r, 4)} (hesaplandı)")
    for name, field, value in (("ZL", "z_l", r.z_l), ("ZV", "z_v", r.z_v), ("ZR", "z_r", r.z_r)):
        if field not in computed:
            out(f"{name} = {plain(value)} ({src[field]})")


def _print_flank(inp: GearPairInput, r: GearPairResult, src: dict[str, str], out: Out) -> None:
    at, awt, bb, beta = _deg(r.alpha_t), _deg(r.alpha_wt), _deg(r.base_helix), exact_deg(inp.helix_angle)
    m1, m2 = inp.materials
    _formula(out, "ZH", "√[2·cos(βb)·cos(αwt)/(cos²(αt)·sin(αwt))]",
             f"√[2·cos({bb})·cos({awt})/(cos({at})²·sin({awt}))] = {fmt(r.z_h, 4)} (hesaplandı)")
    _formula(out, "ZE", "√{1/(π·[(1 − ν1²)/E1 + (1 − ν2²)/E2])}",
             f"√(1/(π·[(1 − {plain(m1.poisson)}²)/{fmt(m1.e_modulus, 0)} + (1 − {plain(m2.poisson)}²)/{fmt(m2.e_modulus, 0)}])) = "
             f"{fmt(r.z_e, 3)} √MPa (hesaplandı)")
    out(f"Zβ = √cos(β) = √(cos({beta})) = {fmt(r.z_beta, 4)} (hesaplandı)")

    c1, c2 = fmt(r.curvature[0], 4), fmt(r.curvature[1], 4)
    out("Yuvarlanma noktasındaki eğrilik yarıçapları: ρC = (db/2)·tan(αwt)")
    out(f"  ρC1 = {fmt(r.db[0], 4)}/2·tan({awt}) = {c1} mm; ρC2 = {fmt(r.db[1], 4)}/2·tan({awt}) = {c2} mm")
    if src["z_bd"] == COMPUTED:
        pet, y = fmt(r.base_pitch, 4), fmt(r.line_length, 4)
        overlap = fmt(r.eps_beta, 4)
        out("ZB ve ZD: yuvarlanma noktasından tek çift kavramanın iç (B, pinyon) ve dış (D, çark) noktasına geçiş (hesaplandı)")
        out("  eğrilik yarıçapları: ρB1 = sE − pet, ρB2 = Y − ρB1; ρD1 = sA + pet, ρD2 = Y − ρD1")
        for point, start, sign, rho in (("B", r.contact_end, "−", r.curvature_b), ("D", r.contact_start, "+", r.curvature_d)):
            out(f"  ρ{point}1 = {fmt(start, 4)} {sign} {pet} = {fmt(rho[0], 4)} mm; ρ{point}2 = {y} − {fmt(rho[0], 4)} = "
                f"{fmt(rho[1], 4)} mm")
        for i, (point, rho) in enumerate((("B", r.curvature_b), ("D", r.curvature_d)), start=1):
            m, z = fmt(r.m_bd[i - 1], 4), _factor_text(r.z_bd[i - 1], COMPUTED)
            out(f"  M{i} = √[ρC1·ρC2/(ρ{point}1·ρ{point}2)] = √[{c1}·{c2}/({fmt(rho[0], 4)}·{fmt(rho[1], 4)})] = {m}")
            out(f"  Z{point} = max[1; M{i} − min(εβ; 1)·(M{i} − 1)] = max[1; {m} − min({overlap}; 1)·({m} − 1)] = {z}")
    else:
        out(f"ZB = {plain(r.z_bd[0])}, ZD = {plain(r.z_bd[1])} (girildi)")

    ph0 = _sig(r.p_h0, 6)
    _formula(out, "pH0", "ZH·ZE·Zε·Zβ·√[Ft/(d1·b)·(u + 1)/u]",
             f"{fmt(r.z_h, 4)}·{fmt(r.z_e, 3)}·{fmt(r.z_eps, 4)}·{fmt(r.z_beta, 4)}·√[{_sig(r.ft, 6)}/({fmt(r.d[0], 4)}·"
             f"{plain(r.width)})·({fmt(r.ratio, 5)} + 1)/{fmt(r.ratio, 5)}] = {ph0} MPa")
    kv, kha = _factor_text(r.k_v, src["k_v"]), _factor_text(r.k_h_alpha, src["k_h_alpha"])
    _pair_steps(out, "pH", "Z·pH0·√(KA·KV·KHβ·KHα), Z pinyonda ZB, çarkta ZD",
                [f"{_factor_text(z, src['z_bd'])}·{ph0}·√({plain(r.k_a)}·{kv}·{plain(r.k_h_beta)}·{kha}) = {_sig(p, 6)} MPa"
                 for z, p in zip(r.z_bd, r.p_h)])

    _print_lubrication_factors(inp, r, src, out)
    _print_unit_factors(out, src, [("ZNT", "z_nt", r.z_nt), ("ZW", "z_w", r.z_w), ("ZX", "z_x", r.z_x)])
    sh_min = plain(inp.flank_safety)
    zl, zv, zr = (_factor_text(v, src[f]) for v, f in ((r.z_l, "z_l"), (r.z_v, "z_v"), (r.z_r, "z_r")))
    _pair_steps(out, "pH_em", "pHlim/SHmin·ZNT·ZL·ZV·ZR·ZW·ZX",
                [f"{plain(m.contact_strength)}/{sh_min}·{plain(r.z_nt[i])}·{zl}·{zv}·{zr}·{plain(r.z_w[i])}·{plain(r.z_x[i])} = "
                 f"{_sig(r.p_h_allow[i], 6)} MPa" for i, m in enumerate(inp.materials)])
    _pair_steps(out, "SH", "SHmin·pH_em/pH",
                [f"{sh_min}·{_sig(r.p_h_allow[i], 6)}/{_sig(r.p_h[i], 6)} = {_verdict(r.s_h[i], inp.flank_safety)}" for i in (0, 1)])


# ------------------------------------------------------------------ gerekli modül, özet

EXPONENT_TEXTS = {1 / 2: "1/2", 1.0: "1", 1 / 3: "1/3", 2 / 3: "2/3"}


def _print_required_module(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    exponents = [EXPONENT_TEXTS[e] for e in required_module_exponents(inp)]
    basis = "b sabit" if inp.width_ratio is None else "ψ sabit, b modülle büyür"
    out(f"Modül formülünden ({basis}); faktörler mn = {plain(r.module)} mm'deki değerleriyle, SF ve SH iki dişlinin küçüğü.")
    for name, symbol, limit, values, power, value in (
            ("dibe göre", "SF", inp.root_safety, r.s_f, exponents[0], r.required_module[0]),
            ("yüzeye göre", "SH", inp.flank_safety, r.s_h, exponents[1], r.required_module[1])):
        suffix, numeric = ("", "") if power == "1" else (f"^({power})", f"^({power})")
        out(f"{name}: mn·({symbol}min/{symbol}){suffix} = {plain(r.module)}·({plain(limit)}/{_sig(min(values))}){numeric} = "
            f"{fmt(value, 4)} mm")
    if any(inp.bore):
        out("Gövde (sR) bu iki değere girmez; ayrıca denetlenir.")


SUMMARY_COLUMNS = ("Büyüklük", *NAMES)


def summary_rows(inp: GearPairInput, r: GearPairResult) -> list[list[str]]:
    """SUMMARY_COLUMNS sırasıyla özet."""
    def row(name: str, values: Pair, digits: int) -> list[str]:
        return [name, *(fmt(v, digits) for v in values)]
    status = ["UYGUN" if f >= inp.root_safety and h >= inp.flank_safety and s != RIM_FAIL
              else "YETERSİZ" for f, h, s in zip(r.s_f, r.s_h, r.rim_state)]
    return [
        ["Malzeme", *(m.name for m in inp.materials)],
        ["Diş sayısı z", *(str(z) for z in inp.teeth)],
        row("Profil kaydırma x", r.x, 4), row("d [mm]", r.d, 3), row("da [mm]", r.da, 3), row("df [mm]", r.df, 3),
        ["Kütle [kg]", *("–" if m is None else fmt(m, 3) for m in r.mass)],
        row("n [d/dk]", r.speed_rpm, 1), row("T [N·m]", (r.torque / 1e3, r.torque_wheel / 1e3), 2),
        row("σF [MPa]", r.sigma_f, 1), row("σF_em [MPa]", r.sigma_f_allow, 1),
        row(f"SF (en az {plain(inp.root_safety)})", r.s_f, 3),
        row("pH [MPa]", r.p_h, 1), row("pH_em [MPa]", r.p_h_allow, 1),
        row(f"SH (en az {plain(inp.flank_safety)})", r.s_h, 3),
        ["Durum", *status],
    ]


def _print_summary(inp: GearPairInput, r: GearPairResult, out: Out) -> None:
    out(f"mn = {plain(r.module)} mm, b = {plain(r.width)} mm, a = {fmt(r.center_distance, 3)} mm, u = {fmt(r.ratio, 3)}, "
        f"εα = {fmt(r.eps_alpha, 3)}, εβ = {fmt(r.eps_beta, 3)}")
    _table(out, [SUMMARY_COLUMNS, *summary_rows(inp, r)])
    warnings = [n.text for n in r.notices if n.kind == WARNING]
    notes = [n.text for n in r.notices if n.kind != WARNING]
    for title, label, texts in (("Uyarılar (kararı değiştirmez):", "UYARI", warnings), ("Notlar:", "Not", notes)):
        if texts:
            out("")
            out(title)
            for text in texts:
                out(f"  • {label}: {text}")


def assumption_lines(inp: GearPairInput) -> list[str]:
    no_oil = inp.lubrication.viscosity_40 is None and inp.lubrication.roughness is None and \
        inp.factors.z_l is None and inp.factors.z_v is None and inp.factors.z_r is None
    if all(inp.bore):
        body = [BORED_BODY]
    elif any(inp.bore):
        body = [BORED_BODY, NO_BORE.format(GEAR_NAMES[inp.bore.index(0)])]
    else:
        body = [SOLID_BODY]
    return [*ASSUMPTIONS, *body, PLAIN_DISC, *([RIGID_SHAFT] if inp.factors.kh_beta is None else []), *([NO_LUBRICATION] if no_oil else []), OUT_OF_SCOPE]


Section = tuple[str, Callable[[Out], None]]


def calculation_sections(design: GearDesign) -> list[Section]:
    """Hesap bölümleri sırayla: (numarasız başlık, satırları yazan fonksiyon)."""
    inp, r = design.inp, design.result
    sections: list[Section] = [("Tork ve hız", lambda out: _print_torque(inp, design.candidates[0], out))]
    if inp.module is None:
        sections.append(("Modül seçimi", lambda out: _print_selection(design, out)))
    if r is not None:
        src = factor_sources(inp, r)
        sections += [
            ("Geometri", lambda out: _print_geometry(inp, r, out)),
            ("Diş kontrolleri", lambda out: _print_checks(inp, r, out)),
            ("Kuvvetler ve mil hesabına girilecek değerler", lambda out: _print_forces(design, out)),
            ("Yük faktörleri (ISO 6336-1, C yöntemi)", lambda out: _print_load_factors(inp, r, src, out)),
            ("Diş dibi (DIN 3990-3, kuvvet diş başında)", lambda out: _print_root(inp, r, src, out)),
            ("Yüzey basıncı (DIN 3990-2)", lambda out: _print_flank(inp, r, src, out)),
            ("Gerekli modül", lambda out: _print_required_module(inp, r, out)),
        ]
    return sections


def print_sections(sections: Sequence[Section], out: Out) -> None:
    """Bölümleri kesintisiz numarayla yazar."""
    for number, (title, body) in enumerate(sections, start=1):
        _heading(out, f"{number}. {title}")
        body(out)


def print_gear_report(design: GearDesign, out: Out = print) -> None:
    inp, r = design.inp, design.result
    out("=" * 64)
    out("DİŞLİ ÇİFTİ HESABI (diş dibi ve yüzey basıncı)")
    out("=" * 64)
    _print_inputs(inp, out)
    summary = [("Özet", lambda out: _print_summary(inp, r, out))] if r is not None else []
    print_sections([*calculation_sections(design), *summary], out)
    if r is not None:
        out("")
        out("Varsayımlar:")
        for line in assumption_lines(inp):
            out(f"  • {line}")
        if r.failures:
            out("")
            out("Sağlanmayan koşullar:")
            for text in r.failures:
                out(f"  • {text}")
    out("")
    out(f"SONUÇ: {design.status}")

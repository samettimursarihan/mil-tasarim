"""Kayış-kasnak hesabının terminal raporu: formül, sayıların yerine konması, sonuç."""

from __future__ import annotations

import math
from collections.abc import Callable
from decimal import Decimal

from shaft_sizing.report import fmt
from shaft_sizing.text_report import JoinedLine, Out, Section, _formula, _table, plain, print_sections, significant

from .design import compare, design_power, large_teeth, small_torque
from .geometry import TOL, belt_geometry
from .models import (
    STATUS_OK,
    TYPE_NAMES,
    WARNING,
    BeltDesign,
    BeltInput,
    BeltResult,
    Candidate,
    FlatInput,
    FlatMaterial,
    FlatResult,
    TimingInput,
    TimingResult,
    VInput,
    VResult,
)
from .power import FULL_MESH, WIDTH_EXPONENT, timing_power, width_factor
from .tables import (
    PITCHES,
    PROFILES,
    TIMING_BOUNDARIES,
    TIMING_SERVICE,
    V_BOUNDARIES,
    V_MAX_FREQUENCY,
    V_MAX_SPEED,
    boundary_power,
    boundary_segment,
    min_teeth,
    ratio_factor,
    service_factor,
    start_index,
)

NAMES = ("Küçük kasnak", "Büyük kasnak")
GIVEN, FROM_TABLE, ASSUMED = "girildi", "tablodan", "varsayılan"
MOUNTING, TENSIONING = 0.015, 0.03       # V kayışında ayar payı, L'nin katı

NO_SELECTION = {VInput: "Denenen kesit ve çapların hiçbiri uygun değil.",
                TimingInput: "Denenen hatve ve diş sayılarının hiçbiri uygun değil."}
ASSUMPTIONS = (
    "Ön gerilme hesap gücüne (Ph) göre ayarlanır ve korunur.",
    "İki kasnak vardır, gergi kasnağı yoktur.",
    "Verim kaybı yoktur: iki kasnaktaki güç aynıdır.",
    "Küçük kasnak döndürür; kayma yalnız n2'yi düşürür.",
)
CATALOGUE = "Güç değerleri üreticiye göre değişir; sipariş öncesi kayışın kataloğuna bakılmalıdır."
OUT_OF_SCOPE = "Kapsam dışı: klasik V kayışı (A, B, C…), poli-V, gergi kasnağı, çok kasnaklı düzen, kayış ömrü."


# ------------------------------------------------------------------ yazım yardımcıları

def _sig(value: float) -> str:
    return significant(value, 6)


def _size(value: float) -> str:
    """Girilen ya da standart ölçü olduğu gibi, hesaplanan dört basamakla."""
    return plain(value) if abs(value - round(value, 3)) < 1e-9 else fmt(value, 4)


def _exact(value: float) -> str:
    """Tablodaki sabit, bütün basamaklarıyla: '0,000068435'."""
    return format(Decimal(repr(value)), "f").replace(".", ",")


def _deg(angle: float) -> str:
    return f"{fmt(math.degrees(angle), 4)}°"


def _source(inp: BeltInput, name: str) -> str:
    return GIVEN if name in inp.given else ASSUMED


# ------------------------------------------------------------------ girdiler

def material_text(m: FlatMaterial) -> str:
    """Malzemenin adı ve değerleri."""
    modulus = "E yok (elastik kayma hesaplanmaz)" if m.modulus is None else f"E = {plain(m.modulus)} MPa"
    speed = "Vmax yok" if m.max_speed is None else f"Vmax = {plain(m.max_speed)} m/s"
    frequency = "fmax yok" if m.max_frequency is None else f"fmax = {plain(m.max_frequency)} 1/s"
    values = (f"σem = {plain(m.allowable_stress)} MPa, Eb = {plain(m.bending_modulus)} MPa, {modulus}, "
              f"ρ = {plain(m.density)} kg/m³, {speed}, {frequency}")
    return f"{values} ({GIVEN})" if m.given else f"{m.name}: {values} ({FROM_TABLE})"


def service_text(inp: BeltInput) -> str:
    """'C = 1,3 (tablodan: normal kalkış, ağır iş makinesi, günde 12 saat)'"""
    if inp.service is None:
        return f"İşletme faktörü C = {plain(inp.service_factor)} ({GIVEN})"
    driver, machine, hours = inp.service
    base, where = service_factor(driver, machine, hours), f"{driver}, {machine} iş makinesi, günde {plain(hours)} saat"
    if not isinstance(inp, TimingInput):
        return f"İşletme faktörü C = {plain(inp.service_factor)} ({FROM_TABLE}: {where})"
    return (f"İşletme faktörü C = {plain(base)}·{plain(TIMING_SERVICE)} = {plain(inp.service_factor)} ({FROM_TABLE}: {where}; "
            f"dişli kayışta tablo değeri {plain(TIMING_SERVICE)} ile çarpılır)")


def _diameter_text(inp: FlatInput | VInput) -> str:
    small = "d1'i program seçer" if inp.small_diameter is None else f"d1 = {plain(inp.small_diameter)} mm ({GIVEN})"
    large = (f"d2 = {plain(inp.large_diameter)} mm ({GIVEN})" if inp.large_diameter is not None else
             f"istenen oran d2/d1 = {plain(inp.ratio)} ({GIVEN}), d2 standart çaplardan")
    return f"Kasnak çapları: {small}; {large}"


def _length_text(inp: BeltInput) -> str:
    if isinstance(inp, VInput) and inp.belt_length is not None:
        return f"Eldeki kayışın etken boyu L = {plain(inp.belt_length)} mm ({GIVEN}); eksen aralığı bundan bulunur"
    if isinstance(inp, TimingInput) and inp.belt_teeth is not None:
        return f"Eldeki kayışın diş sayısı zb = {inp.belt_teeth} ({GIVEN}); eksen aralığı bundan bulunur"
    if inp.center_distance is None:
        return "Eksen aralığı: d1 + d2 dolayında, program seçer"
    if isinstance(inp, FlatInput):
        return f"Eksen aralığı a = {plain(inp.center_distance)} mm ({GIVEN})"
    return f"Eksen aralığı a0 = {plain(inp.center_distance)} mm ({GIVEN}); en yakın standart boy seçilir, a ondan bulunur"


def _print_inputs(inp: BeltInput, out: Out) -> None:
    load = (f"Güç P = {plain(inp.power_kw)} kW" if inp.torque is None else
            f"Küçük kasnaktaki tork T1 = {plain(inp.torque / 1e3)} N·m")
    out(f"{load} ({GIVEN}), küçük kasnağın devri n1 = {plain(inp.speed_rpm)} d/dk ({GIVEN})")
    out(service_text(inp))
    if isinstance(inp, FlatInput):
        out(f"Malzeme: {material_text(inp.material)}")
        source = GIVEN if "friction" in inp.given else FROM_TABLE
        out(f"Sürtünme katsayısı μ = {plain(inp.friction)} ({source}); kalınlık s = {plain(inp.thickness)} mm ({GIVEN}); "
            + ("genişliği program seçer" if inp.width is None else f"genişlik b = {plain(inp.width)} mm ({GIVEN})"))
        out(f"Sarılış: {'çapraz' if inp.crossed else 'düz'} ({_source(inp, 'crossed')})")
        out(_diameter_text(inp))
    elif isinstance(inp, VInput):
        profile = "program seçer" if inp.profile is None else f"{inp.profile} ({GIVEN})"
        out(f"Kesit: {profile}")
        out(_diameter_text(inp))
        out(f"Kayış sayısı: program seçer, en çok {inp.max_belts} ({_source(inp, 'max_belts')})" if inp.belts is None else
            f"Kayış sayısı z = {inp.belts} ({GIVEN})")
    else:
        out("Hatve: " + ("program seçer" if inp.pitch is None else
                         f"{inp.pitch}, p = {plain(PITCHES[inp.pitch].pitch)} mm ({GIVEN})"))
        out(f"Diş sayıları: program seçer; istenen oran z2/z1 = {plain(inp.ratio)} ({GIVEN})" if inp.teeth is None else
            f"Diş sayıları: z1 = {inp.teeth[0]}, z2 = {inp.teeth[1]} ({GIVEN})")
        out("Genişlik: program seçer" if inp.width is None else f"Genişlik b = {plain(inp.width)} mm ({GIVEN})")
    out(_length_text(inp))


# ------------------------------------------------------------------ 1. tork ve hesap gücü

def _print_power(design: BeltDesign, power: float, designed: float, torque: float, out: Out) -> None:
    inp, n1 = design.inp, plain(design.inp.speed_rpm)
    if inp.torque is None:
        shown = plain(power)
        _formula(out, "T1", "60·10⁶·P/(2π·n1)", f"60·10⁶·{shown}/(2π·{n1}) = {_sig(torque)} N·mm = {_sig(torque / 1e3)} N·m")
    else:
        shown = _sig(power)
        out(f"T1 = {plain(inp.torque / 1e3)} N·m = {plain(inp.torque)} N·mm ({GIVEN})")
        out(f"P = 2π·n1·T1/(60·10⁶) = 2π·{n1}·{plain(inp.torque)}/(60·10⁶) = {shown} kW")
    out(f"Ph = C·P = {plain(inp.service_factor)}·{shown} = {_sig(designed)} kW (hesap gücü; kayış ve kuvvetler bununla)")


# ------------------------------------------------------------------ 2. seçim

V_COLUMNS = ("Kesit", "d1 [mm]", "d2 [mm]", "a [mm]", "L [mm]", "V [m/s]", "P1 [kW]", "gerekli z", "z", "Durum")
TIMING_COLUMNS = ("Hatve", "z1", "z2", "d1 [mm]", "a [mm]", "zb", "V [m/s]", "ze", "b [mm]", "P(b) [kW]", "Durum")


def candidate_columns(inp: BeltInput) -> tuple[str, ...]:
    return V_COLUMNS if isinstance(inp, VInput) else TIMING_COLUMNS


def _candidate_values(c: Candidate) -> list[str]:
    r = c.result
    if isinstance(r, VResult):
        return [fmt(r.center_distance, 1), plain(r.length), fmt(r.speed), fmt(r.belt_power, 3), fmt(r.belts_required, 3),
                str(r.belts)]
    return [fmt(r.diameter[0]), fmt(r.center_distance, 1), str(r.belt_teeth), fmt(r.speed), str(r.teeth_in_mesh),
            plain(r.width), fmt(r.capacity, 3)]


def candidate_rows(design: BeltDesign) -> list[list[str]]:
    """candidate_columns sırasıyla denemeler; hesaplanamayanda nedeni yazar."""
    empty = ["–"] * (len(candidate_columns(design.inp)) - 4)
    return [[c.size, plain(c.small), "–" if c.large is None else plain(c.large),
             *(empty if c.result is None else _candidate_values(c)),
             STATUS_OK if c.ok else f"{'hesaplanamaz' if c.result is None else 'uygun değil'}: {c.reason}"]
            for c in design.candidates]


def _print_region(inp: BeltInput, designed: float, out: Out) -> None:
    """Seçim diyagramı: komşu bölgelerin sınırları ve noktanın düştüğü bölge."""
    boundaries, names = (V_BOUNDARIES, tuple(PROFILES)) if isinstance(inp, VInput) else (TIMING_BOUNDARIES, tuple(PITCHES))
    out(f"Seçim diyagramı, n1 = {plain(inp.speed_rpm)} d/dk'daki sınır güçleri (n1 ve güç logaritmik, noktaların arası doğru):")
    out("  sınır = Pa·(n1/na)^[lg(Pb/Pa)/lg(nb/na)], (na, Pa) ve (nb, Pb) sınırın iki noktası")
    for points, low, high in zip(boundaries, names, names[1:]):
        (n_a, p_a), (n_b, p_b) = boundary_segment(points, inp.speed_rpm)
        a, b = plain(n_a), plain(p_a)
        out(JoinedLine(f"  {low}|{high} = {b}·({plain(inp.speed_rpm)}/{a})^[lg({plain(p_b)}/{b})/lg({plain(n_b)}/{a})] = "
                       f"{_sig(boundary_power(points, inp.speed_rpm))} kW"))
    region = names[start_index(boundaries, inp.speed_rpm, designed)]
    out(f"Ph = {_sig(designed)} kW → {region} bölgesi. Önce {region}, sonra büyükleri, sonra küçükleri büyükten küçüğe denenir.")


def _print_selection(design: BeltDesign, designed: float, out: Out) -> None:
    inp = design.inp
    if isinstance(inp, VInput):
        if inp.profile is None:
            _print_region(inp, designed, out)
        if inp.small_diameter is None:
            out(f"Her kesitte standart çaplar küçükten büyüğe denenir. İstenen orandaki d2 kesitin en büyük "
                f"çapını aşınca ya da V > {plain(V_MAX_SPEED)} m/s olunca o kesit bırakılır.")
        allowed = f"{inp.max_belts}" if inp.belts is None else f"{inp.belts}"
        out(f"Aranan: gerekli z ≤ {allowed}, V ≤ {plain(V_MAX_SPEED)} m/s, fb ≤ {plain(V_MAX_FREQUENCY)} 1/s; uygun olan ilk "
            "deneme seçilir.")
    else:
        if inp.pitch is None:
            _print_region(inp, designed, out)
        if inp.teeth is None:
            out("Her hatvede z1, tablodaki en küçük diş sayısından (zmin) başlayarak büyütülür; V > Vmax olunca hatve bırakılır.")
            if skipped := [name for name in PITCHES if inp.pitch in (None, name) and min_teeth(name, inp.speed_rpm) is None]:
                out(f"Bu devir için zmin'i olmayan hatve atlanır: {', '.join(skipped)}.")
            out("Aranan: P(b) ≥ Ph, V ≤ Vmax ve b ≤ d1; uygun olan ilk deneme seçilir.")
        else:
            out("Aranan: P(b) ≥ Ph, V ≤ Vmax ve z1 ≥ zmin; uygun olan ilk deneme seçilir.")
    if design.candidates:
        _table(out, [candidate_columns(inp), *candidate_rows(design)], left=1)
    if design.result is None:
        out(NO_SELECTION[type(inp)] if design.candidates else "Denenebilecek kesit ve çap yok." if isinstance(inp, VInput) else
            "Bu devirde denenebilecek hatve yok.")
    else:
        r = design.result
        chosen = (f"{r.size}, z1 = {r.teeth[0]}, z2 = {r.teeth[1]}, b = {plain(r.width)} mm" if isinstance(r, TimingResult) else
                  f"{r.size}, d1 = {plain(r.diameter[0])} mm, d2 = {plain(r.diameter[1])} mm, {r.belts} kayış")
        out(f"Seçilen: {chosen}. Bundan sonraki bölümler bu seçimle.")


# ------------------------------------------------------------------ 3. geometri ve hız

def _print_sizes(inp: BeltInput, r: BeltResult, out: Out) -> None:
    """Büyük kasnağın seçimi, dişli kayışta çaplar."""
    (d1, d2), kind = r.diameter, r.teeth if isinstance(r, TimingResult) else None
    if kind is not None:
        z1, z2 = kind
        if inp.ratio is not None:
            out(f"z2 = {plain(inp.ratio)}·{z1} = {fmt(inp.ratio * z1, 4)} → en yakın tam sayı {large_teeth(inp.ratio, z1)}")
        p = plain(PITCHES[r.size].pitch)
        out(f"d1 = p·z1/π = {p}·{z1}/π = {_size(d1)} mm (taksimat dairesi)")
        out(f"d2 = p·z2/π = {p}·{z2}/π = {_size(d2)} mm")
    elif inp.ratio is not None:
        out(f"d2 = {plain(inp.ratio)}·d1 = {plain(inp.ratio)}·{plain(d1)} = {fmt(inp.ratio * d1, 4)} mm → en yakın standart çap "
            f"{plain(d2)} mm")
    else:
        out(f"d1 = {plain(d1)} mm, d2 = {plain(d2)} mm ({GIVEN})")


def _length_steps(d1: float, d2: float, a: float) -> tuple[float, str]:
    """(L, 'sayılar'): düz sarılışta verilen eksen aralığındaki boy."""
    wrap1, wrap2, length = belt_geometry(d1, d2, a)
    return length, (f"2·{_size(a)}·sin({_deg(wrap1)}/2) + ({_size(d1)}·{fmt(wrap1, 6)} + {_size(d2)}·{fmt(wrap2, 6)})/2")


def _print_standard_length(inp: BeltInput, r: BeltResult, out: Out) -> None:
    """V ve dişli kayış: standart boyun seçimi ve ondan bulunan eksen aralığı."""
    (d1, d2), timing = r.diameter, isinstance(r, TimingResult)
    pitch = plain(PITCHES[r.size].pitch) if timing else ""
    own = inp.belt_teeth if timing else inp.belt_length
    if own is not None:
        out(f"L = p·zb = {pitch}·{own} = {_size(r.length)} mm" if timing else f"L = {plain(own)} mm ({GIVEN})")
    else:
        start = r.start_distance
        out(f"a0 = d1 + d2 = {_size(d1)} + {_size(d2)} = {_size(start)} mm" if inp.center_distance is None else
            f"a0 = {plain(start)} mm ({GIVEN})")
        out(f"β1(a0) = 2·acos[(d2 − d1)/(2·a0)] = 2·acos[({_size(d2)} − {_size(d1)})/(2·{_size(start)})] = "
            f"{_deg(belt_geometry(d1, d2, start)[0])}")
        length, steps = _length_steps(d1, d2, start)
        chosen = f"zb = {r.belt_teeth}, L = p·zb = {pitch}·{r.belt_teeth} = {_size(r.length)} mm" if timing else \
            f"L = {plain(r.length)} mm"
        _formula(out, "L(a0)", "2·a0·sin(β1/2) + (d1·β1 + d2·β2)/2, β2 = 2π − β1 (toplamda β radyan)",
                 f"{steps} = {fmt(length, 3)} mm → en yakın standart boy {chosen}")
    out(f"a, L(a) = {_size(r.length)} mm denkleminin çözümüdür (sayısal): a = {fmt(r.center_distance, 4)} mm > a_min")


def _print_geometry(inp: BeltInput, r: BeltResult, out: Out) -> None:
    (d1, d2), (wrap1, wrap2) = r.diameter, r.wrap
    flat = isinstance(r, FlatResult)
    crossed = flat and inp.crossed
    _print_sizes(inp, r, out)
    first, second, a = _size(d1), _size(d2), fmt(r.center_distance, 4)
    if isinstance(r, VResult):
        groove = plain(PROFILES[r.size].groove)
        out(f"a_min = (d1 + d2)/2 + 2c = ({first} + {second})/2 + 2·{groove} = {fmt(r.min_distance, 4)} mm (c: etken çaptan dış "
            "çapa)")
    else:
        out(f"a_min = (d1 + d2)/2 = ({first} + {second})/2 = {fmt(r.min_distance, 4)} mm")
    if not flat:
        _print_standard_length(inp, r, out)
    elif inp.center_distance is None:
        a = plain(r.center_distance)
        out(f"a = d1 + d2 = {first} + {second} = {fmt(d1 + d2, 4)} mm → tam mm'ye yukarı yuvarlanır, a = {a} mm > a_min")
    else:
        a = plain(r.center_distance)
        out(f"a = {a} mm > a_min ({GIVEN})")

    if crossed:
        _formula(out, "β1 = β2", "2π − 2·acos[(d1 + d2)/(2a)]",
                 f"2π − 2·acos[({first} + {second})/(2·{a})] = {_deg(wrap1)} = {fmt(wrap1, 6)} rad (çapraz sarılış)")
    else:
        out(f"β1 = 2·acos[(d2 − d1)/(2a)] = 2·acos[({second} − {first})/(2·{a})] = {_deg(wrap1)} = {fmt(wrap1, 6)} rad")
        out(f"β2 = 2π − β1 = 2π − {fmt(wrap1, 6)} = {fmt(wrap2, 6)} rad = {_deg(wrap2)}")
    _formula(out, "L", "2a·sin(β1/2) + (d1·β1 + d2·β2)/2 (toplamda β radyan)",
             f"2·{a}·sin({_deg(wrap1)}/2) + ({first}·{fmt(wrap1, 6)} + {second}·{fmt(wrap2, 6)})/2 = {fmt(r.length, 3)} mm")
    out(f"Lt = a·sin(β1/2) = {a}·sin({_deg(wrap1)}/2) = {_sig(r.span)} mm (serbest kol boyu)")
    if isinstance(r, VResult):
        length = plain(r.length)
        out("Ayar payı: kayışı takmak için a − 0,015·L, germek için a + 0,03·L'ye kadar ayar gerekir")
        out(f"  a − 0,015·L = {a} − 0,015·{length} = {fmt(r.center_distance - MOUNTING * r.length)} mm")
        out(f"  a + 0,03·L = {a} + 0,03·{length} = {fmt(r.center_distance + TENSIONING * r.length)} mm")
    v = _sig(r.speed)
    out(f"V = π·d1·n1/60000 = π·{first}·{plain(inp.speed_rpm)}/60000 = {v} m/s")
    out(f"fb = 2000·V/L = 2000·{v}/{fmt(r.length, 3)} = {_sig(r.bend_frequency)} 1/s (eğilme frekansı, iki kasnak)")
    if not flat:
        text = f"z2/z1 = {r.teeth[1]}/{r.teeth[0]}" if isinstance(r, TimingResult) else f"d2/d1 = {second}/{first}"
        out(f"n1/n2 = {text} = {_sig(r.ratio)}")
        _print_second_shaft(inp, r, out)


def _print_second_shaft(inp: BeltInput, r: BeltResult, out: Out) -> None:
    n2, power = _sig(r.rpm[1]), _shown_power(inp, r)
    out(f"n2 = n1/(n1/n2) = {plain(inp.speed_rpm)}/{_sig(r.ratio)} = {n2} d/dk")
    out(f"T2 = 60·10⁶·P/(2π·n2) = 60·10⁶·{power}/(2π·{n2}) = {_sig(r.torque[1])} N·mm = {_sig(r.torque[1] / 1e3)} N·m (kayıpsız)")


def _shown_power(inp: BeltInput, r: BeltResult) -> str:
    return plain(inp.power_kw) if inp.torque is None else _sig(r.power)


# ------------------------------------------------------------------ 4. kayışın hesabı

def _print_flat(inp: FlatInput, r: FlatResult, out: Out) -> None:
    m, s, d1, v, ft = inp.material, plain(inp.thickness), plain(r.diameter[0]), _sig(r.speed), _sig(r.ft)
    allow, bend, spin, free = plain(r.sigma_allow), fmt(r.sigma_bend, 5), fmt(r.sigma_centrifugal, 5), fmt(r.sigma_available, 5)
    grip, b, area = fmt(r.tension_ratio, 5), plain(r.width), r.width * inp.thickness
    out(f"Ft = 1000·Ph/V = 1000·{_sig(r.design_power)}/{v} = {ft} N")
    out(f"σe = Eb·s/d1 = {plain(m.bending_modulus)}·{s}/{d1} = {bend} MPa (küçük kasnakta eğilme)")
    out(f"σs = ρ·V²/10⁶ = {plain(m.density)}·{v}²/10⁶ = {spin} MPa (santrifüj)")
    out(f"m = e^(μ·β1) = e^({plain(inp.friction)}·{fmt(r.wrap[0], 6)}) = {grip}")
    out(f"σ_pay = σem − σe − σs = {allow} − {bend} − {spin} = {free} MPa (güç iletmeye kalan)")
    if r.required_width is None:
        out("Gerekli b yok: σ_pay ≤ 0, bu çapta ve hızda hiçbir genişlik yetmez.")
    else:
        _formula(out, "gerekli b", "Ft·m/[(m − 1)·s·σ_pay]",
                 f"{ft}·{grip}/[({grip} − 1)·{s}·{free}] = {_sig(r.required_width)} mm")
    if inp.width is not None:
        out(f"b = {b} mm ({GIVEN})")
    elif r.required_width is not None and r.width >= r.required_width * (1 - TOL):
        out(f"b = {b} mm (yeten en dar standart genişlik)")
    else:
        out(f"b = {b} mm (yeten standart genişlik yok, en genişi alındı)")
    shown = _size(area)
    out(f"A = b·s = {b}·{s} = {shown} mm²")
    out(f"σ1 = Ft·m/[(m − 1)·A] = {ft}·{grip}/[({grip} − 1)·{shown}] = {fmt(r.sigma_tight, 5)} MPa (gergin kol)")
    out(f"σtop = σ1 + σs + σe = {fmt(r.sigma_tight, 5)} + {spin} + {bend} = {fmt(r.sigma_total, 5)} MPa (küçük kasnağa sarılmanın "
        "başladığı yerde)")
    if r.capacity > 0:
        _formula(out, "kapasite", "σ_pay·(m − 1)/m·A·V/1000",
                 f"{free}·({grip} − 1)/{grip}·{shown}·{v}/1000 = {_sig(r.capacity)} kW")
    else:
        out("kapasite = 0 kW (σ_pay ≤ 0)")
    if r.speed_limit > 0:
        limit = _sig(r.speed_limit)
        out(f"Vlim = √[(σem − σe)·10⁶/ρ] = √[({allow} − {bend})·10⁶/{plain(m.density)}] = {limit} m/s (santrifüj yüzünden güç "
            "iletilemeyen hız)")
        out(f"Vopt = Vlim/√3 = {limit}/√3 = {_sig(r.speed_optimum)} m/s (iletilen gücün en büyük olduğu hız)")
    else:
        out("Vlim = Vopt = 0 m/s: σem ≤ σe, kayış bu kasnakta hiçbir hızda güç iletemez")
    text = f"n1/n2 = (d2/d1)/(1 − ψ) = ({plain(r.diameter[1])}/{d1})/(1 − "
    if r.creep is None:
        out("Elastik kayma: E verilmediği için hesaplanmaz, ψ = 0 sayılır")
        out(f"{text}0) = {_sig(r.ratio)}")
    else:
        creep = significant(r.creep, 6)
        out(f"ψ = Ft/(A·E) = {ft}/({shown}·{plain(m.modulus)}) = {creep} (elastik kayma)")
        if r.creep < 1:
            out(f"{text}{creep}) = {_sig(r.ratio)}")
        else:
            out(f"ψ ≥ 1: kayış bu yükü taşıyamaz; n2 kaymasız yazıldı, n1/n2 = d2/d1 = {plain(r.diameter[1])}/{d1} = "
                f"{_sig(r.ratio)}")
    _print_second_shaft(inp, r, out)


def _print_length_factor(r: VResult, out: Out) -> None:
    table, length, value = PROFILES[r.size].lengths, plain(r.length), fmt(r.length_factor, 5)
    if r.length in table:
        out(f"C3 = {plain(r.length_factor)} ({FROM_TABLE}: {r.size}, L = {length} mm; boy faktörü)")
        return
    low, high = max(v for v in table if v < r.length), min(v for v in table if v > r.length)
    c_low, c_high = plain(table[low]), plain(table[high])
    out(f"C3, boy faktörü; tabloda {low} mm'de {c_low}, {high} mm'de {c_high}, arada doğrusal:")
    out(f"C3 = {c_low} + ({c_high} − {c_low})·({length} − {low})/({high} − {low}) = {value}")


def _print_v(inp: VInput, r: VResult, out: Out) -> None:
    profile, d1, v = PROFILES[r.size], plain(r.diameter[0]), _sig(r.speed)
    ratio = r.diameter[1] / r.diameter[0]
    phi = plain(ratio_factor(ratio))
    k1, k2, k3, k4 = map(_exact, profile.k)
    c1, c3 = fmt(r.wrap_factor, 6), plain(round(r.length_factor, 5))
    p1, wrap = _sig(r.belt_power), _deg(r.wrap[0])
    out(f"{r.size}: k1 = {k1}, k2 = {k2}, k3 = {k3}, k4 = {k4} ({FROM_TABLE}); φ = {phi} (d2/d1 = {fmt(ratio, 4)} için)")
    _formula(out, "P1", "V·[k1 − k2·(1 − φ)/d1 − k3·V² − k4·lg(V)] (bir kayışın gücü, β1 = 180° ve C3 = 1 iken)",
             f"{v}·[{k1} − {k2}·(1 − {phi})/{d1} − {k3}·{v}² − {k4}·lg({v})] = {p1} kW")
    out(f"C1 = 1,25·(1 − 5^(−β1/180°)) = 1,25·(1 − 5^(−{wrap}/180°)) = {c1} (sarılma açısı faktörü)")
    _print_length_factor(r, out)
    out(f"gerekli z = Ph/(P1·C1·C3) = {_sig(r.design_power)}/({p1}·{c1}·{c3}) = {_sig(r.belts_required)}")
    out(f"z = {r.belts} (yukarı yuvarlandı)" if inp.belts is None else f"z = {r.belts} ({GIVEN})")
    out(f"kapasite = z·P1·C1·C3 = {r.belts}·{p1}·{c1}·{c3} = {_sig(r.capacity)} kW")
    e, f = plain(profile.spacing), plain(profile.edge)
    out(f"B = (z − 1)·e + 2f = ({r.belts} − 1)·{e} + 2·{f} = {plain(r.face_width)} mm (kasnağın genişliği)")


def _print_timing(inp: TimingInput, r: TimingResult, out: Out) -> None:
    pitch, z1, ph = PITCHES[r.size], r.teeth[0], _sig(r.design_power)
    raw = z1 * r.wrap[0] / (2 * math.pi)
    out(f"{r.size}: p = {plain(pitch.pitch)} mm, b0 = {plain(pitch.base_width)} mm, Ta = {plain(pitch.tension)} N, "
        f"mb = {plain(pitch.mass)} kg/m, Vmax = {plain(pitch.max_speed)} m/s ({FROM_TABLE})")
    smallest = "tabloda yok" if r.min_teeth is None else str(r.min_teeth)
    out(f"Bu devirde en küçük diş sayısı zmin: {smallest}" + ("" if r.min_teeth is None else f" ({FROM_TABLE})"))
    out(f"ze = z1·β1/(2π) = {z1}·{fmt(r.wrap[0], 6)}/(2π) = {fmt(raw, 4)} → aşağı yuvarlanır, kavrayan diş sayısı "
        f"ze = {r.teeth_in_mesh}")
    kz, v = plain(r.mesh_factor), _sig(r.speed)
    if r.teeth_in_mesh >= FULL_MESH:
        out(f"kz = 1 (ze ≥ {FULL_MESH})")
    else:
        out(f"kz = 1 − 0,2·(6 − ze) = 1 − 0,2·(6 − {r.teeth_in_mesh}) = {kz} (ze < {FULL_MESH})")
    if inp.width is None:
        out(f"Standart genişlikler; P(b) ≥ Ph = {ph} kW olan en dar kayış aranır:")
        _table(out, [("  b [mm]", "kw", "P(b) [kW]", ""), *(
            (f"  {plain(b)}", fmt(width_factor(r.size, b), 4), fmt(timing_power(r.size, b, r.speed, r.teeth_in_mesh), 4),
             "← seçilen" if b == r.width else "") for b in pitch.widths)], left=0)
        if r.capacity < r.design_power * (1 - TOL):
            out("Yeten standart genişlik yok, en genişi alındı.")
    b, b0, kw = plain(r.width), plain(pitch.base_width), fmt(r.width_factor, 6)
    out(f"b = {b} mm" + ("" if inp.width is None else f" ({GIVEN})"))
    out(f"kw = (b/b0)^{plain(WIDTH_EXPONENT)} = ({b}/{b0})^{plain(WIDTH_EXPONENT)} = {kw}")
    if r.capacity > 0:
        _formula(out, "P(b)", "[kz·kw·Ta − (b/b0)·mb·V²]·V/1000",
                 f"[{kz}·{kw}·{plain(pitch.tension)} − ({b}/{b0})·{plain(pitch.mass)}·{v}²]·{v}/1000 = {_sig(r.capacity)} kW "
                 "(kapasite)")
    else:
        out("P(b) = 0 kW: santrifüj kuvveti kayışın taşıyabildiği çekmeyi aşıyor")


# ------------------------------------------------------------------ 5. kuvvetler

def _print_forces(inp: BeltInput, r: BeltResult, out: Out) -> None:
    v, ft, f1, f2, wrap = _sig(r.speed), _sig(r.ft), _sig(r.tight), _sig(r.slack), _deg(r.wrap[0])
    out("Kuvvetler hesap gücüyle (Ph)" + (f", {r.belts} kayışın toplamı." if isinstance(r, VResult) else "."))
    if not isinstance(r, FlatResult):
        out(f"Ft = 1000·Ph/V = 1000·{_sig(r.design_power)}/{v} = {ft} N (çevre kuvveti)")
    if isinstance(r, TimingResult):
        out(f"F1 = Ft = {f1} N (gergin kol)")
        out("F2 = 0 N (gevşek kol)")
    else:
        grip = fmt(r.tension_ratio, 5)
        if isinstance(r, VResult):
            out(f"m = 5^(β1/180°) = 5^({wrap}/180°) = {grip}")
        out(f"F1 = Ft·m/(m − 1) = {ft}·{grip}/({grip} − 1) = {f1} N (gergin kol)")
        out(f"F2 = F1 − Ft = {f1} − {ft} = {f2} N (gevşek kol)")
    mass = significant(r.belt_mass)
    if isinstance(r, FlatResult):
        area = _size(r.width * inp.thickness)
        out(f"qt = ρ·A/10⁶ = {plain(inp.material.density)}·{area}/10⁶ = {mass} kg/m (kayışın birim kütlesi)")
    elif isinstance(r, VResult):
        out(f"qt = z·q = {r.belts}·{plain(PROFILES[r.size].mass)} = {mass} kg/m (kayışların birim kütlesi)")
    else:
        pitch = PITCHES[r.size]
        out(f"qt = (b/b0)·mb = ({plain(r.width)}/{plain(pitch.base_width)})·{plain(pitch.mass)} = {mass} kg/m (kayışın birim "
            "kütlesi)")
    fs, f0, fr = _sig(r.centrifugal), _sig(r.pretension), _sig(r.shaft_force)
    out(f"Fs = qt·V² = {mass}·{v}² = {fs} N (santrifüj payı; mile gelmez)")
    out(f"F1 + Fs = {f1} + {fs} = {_sig(r.tight + r.centrifugal)} N (gergin koldaki toplam çekme)")
    out(f"F2 + Fs = {f2} + {fs} = {_sig(r.slack + r.centrifugal)} N (gevşek koldaki toplam çekme)")
    out(f"F0 = (F1 + F2)/2 + Fs = ({f1} + {f2})/2 + {fs} = {f0} N (dururken bir koldaki ön gerilme)")
    span = _sig(r.span)
    _formula(out, "fkol", "√(F0/qt)/(2·Lt/1000)", f"√({f0}/{mass})/(2·{span}/1000) = {_sig(r.span_frequency)} Hz")
    out("  Ön gerilmeyi ayarlamak için dururken kola vurulur ve titreşim frekansı ölçülür; fkol okununca kayış doğru gerilmiştir.")
    out("Mile gelen kuvvet:")
    _formula(out, "Fr", "√(F1² + F2² − 2·F1·F2·cos(β1))",
             f"√({f1}² + {f2}² − 2·{f1}·{f2}·cos({wrap})) = {fr} N (çalışırken)", indent="  ")
    out(f"  Fr0 = 2·F0·sin(β1/2) = 2·{f0}·sin({wrap}/2) = {_sig(r.shaft_force_static)} N (dururken)")
    _formula(out, "δ", "atan[(F1 − F2)/(F1 + F2)·tan((180° − β1)/2)]",
             f"atan[({f1} − {f2})/({f1} + {f2})·tan((180° − {wrap})/2)] = {_deg(r.shaft_angle)}", indent="  ")
    out(f"  {direction_text(r)}")

    out("Mil hesabına (shaft_sizing) kasnağı şu değerlerle girin; aynı Fr bulunur:")
    for i, (d, k, t) in enumerate(zip(r.diameter, r.force_factor, r.torque), start=1):
        out(f"  k{i} = Fr·d{i}/(2·T{i}) = {fr}·{_size(d)}/(2·{_sig(t)}) = {_sig(k)}")
    _table(out, [("  Mil tasarımındaki alan", *NAMES), *((f"  {name}", *values) for name, values in shaft_inputs(inp, r))])
    if min(r.force_factor) < 1:
        out("  Mil programı k'yi en az 1 kabul eder: 1'den küçük çıkan k yerine 1 yazın; kuvvet biraz büyük, güvenli yanda kalır.")
    out("  Çekme yönü (pull_angle_deg): kasnağın merkezinden öteki kasnağın merkezine doğru; yukarı 0°, z yönü 90°.")
    out(f"  Fr bu yönden δ = {fmt(math.degrees(r.shaft_angle))}° sapar; merkez doğrusu girilince kuvvetin büyüklüğü aynı "
        "kalır, yalnız yönü bu kadar farklı olur.")


def direction_text(r: BeltResult) -> str:
    """Fr'nin merkez doğrusundan sapması, sözle."""
    angle = math.degrees(r.shaft_angle)
    if abs(angle) < 0.5e-4:
        return "Fr merkez doğrusu üzerindedir: küçük kasnakta büyük kasnağa, büyük kasnakta küçük kasnağa doğru."
    side = "gergin" if angle > 0 else "gevşek"
    return (f"Fr, küçük kasnakta merkez doğrusundan {side} kola doğru {fmt(abs(angle))}° sapar; büyük kasnakta aynı kuvvet ters "
            "yöndedir.")


def shaft_inputs(inp: BeltInput, r: BeltResult) -> list[tuple[str, tuple[str, str]]]:
    """Mil tasarımının alanları ve iki kasnak için değerleri."""
    power = _shown_power(inp, r)
    return [("power_kw", (power, power)), ("speed_rpm", (plain(r.rpm[0]), _size(r.rpm[1]))),
            ("diameter_mm", tuple(_size(d) for d in r.diameter)), ("force_factor", tuple(fmt(k, 5) for k in r.force_factor))]


# ------------------------------------------------------------------ 6. kontroller

def _check(name: str, symbol: str, value: float, limit: float | None, unit: str, bound: str = "", at_least: bool = False) -> str:
    """'hız: V = 8,50 ≤ 42 m/s → uygun'; limit None ise sınır verilmemiştir."""
    if limit is None:
        return f"{name}: {symbol} = {fmt(value, 3)} {unit}; sınır girilmedi, denetlenmez"
    ok = value >= limit * (1 - TOL) if at_least else value <= limit * (1 + TOL)
    shown, limit_text = compare(value, limit, 3)
    sign = ("≥" if ok else "<") if at_least else ("≤" if ok else ">")
    return f"{name}: {symbol} = {shown} {sign} {bound}{limit_text} {unit} → {'uygun' if ok else 'SAĞLANMIYOR'}"


def check_lines(inp: BeltInput, r: BeltResult) -> list[str]:
    """Kararın koşulları, sınırlarıyla."""
    if isinstance(r, FlatResult):
        m = inp.material
        lines = [_check("gerilme", "σtop", r.sigma_total, r.sigma_allow, "MPa", "σem = "),
                 _check("hız", "V", r.speed, m.max_speed, "m/s", "Vmax = "),
                 _check("eğilme frekansı", "fb", r.bend_frequency, m.max_frequency, "1/s", "fmax = ")]
        if r.creep is not None and r.creep >= 1:
            lines.append(f"elastik kayma: ψ = {fmt(r.creep, 3)} ≥ 1 → SAĞLANMIYOR")
        return lines
    if isinstance(r, VResult):
        allowed, source = (inp.max_belts, "zmax = ") if inp.belts is None else (inp.belts, "z = ")
        return [_check("kayış sayısı", "gerekli z", r.belts_required, allowed, "adet", source),
                _check("hız", "V", r.speed, V_MAX_SPEED, "m/s", "Vmax = "),
                _check("eğilme frekansı", "fb", r.bend_frequency, V_MAX_FREQUENCY, "1/s", "fmax = ")]
    lines = [_check("güç", "kapasite", r.capacity, r.design_power, "kW", "Ph = ", at_least=True),
             _check("hız", "V", r.speed, PITCHES[r.size].max_speed, "m/s", "Vmax = ")]
    if inp.teeth is None:
        lines.append(_check("seçim koşulu, genişlik", "b", r.width, r.diameter[0], "mm", "d1 = "))
    elif inp.pitch is None:
        lines.append(f"seçim koşulu, en az diş: z1 = {r.teeth[0]} ≥ zmin = {r.min_teeth} → uygun")
    return lines


def _print_checks(inp: BeltInput, r: BeltResult, out: Out) -> None:
    for line in check_lines(inp, r):
        out(line)


# ------------------------------------------------------------------ 7. özet

SUMMARY_COLUMNS = ("Büyüklük", *NAMES)


def summary_rows(inp: BeltInput, r: BeltResult) -> list[list[str]]:
    """SUMMARY_COLUMNS sırasıyla iki kasnağın değerleri."""
    teeth = [["Diş sayısı z", *map(str, r.teeth)]] if isinstance(r, TimingResult) else []
    kind = "Taksimat çapı" if teeth else "Etken çap" if isinstance(r, VResult) else "Çap"
    return [*teeth, [f"{kind} d [mm]", *(_size(d) for d in r.diameter)],
            ["Sarılma açısı β [°]", *(fmt(math.degrees(b)) for b in r.wrap)],
            ["n [d/dk]", *(fmt(n, 1) for n in r.rpm)], ["T [N·m]", *(fmt(t / 1e3) for t in r.torque)],
            ["Mil kuvveti Fr [N]", *([fmt(r.shaft_force, 1)] * 2)],
            ["Mil kuvveti katsayısı k", *(fmt(k, 4) for k in r.force_factor)]]


def summary_text(inp: BeltInput, r: BeltResult) -> str:
    """'SPZ dar V kayışı, L = 1400 mm, 5 adet; kapasite 14,52 kW'"""
    if isinstance(r, VResult):
        belt = (f"{r.size} dar V kayışı, L = {plain(r.length)} mm, z = {r.belts} adet, kasnak genişliği "
                f"B = {plain(r.face_width)} mm")
    elif isinstance(r, TimingResult):
        belt = f"{r.size} dişli kayış, zb = {r.belt_teeth} diş, L = {_size(r.length)} mm, b = {plain(r.width)} mm"
    else:
        name = "Düz kayış" if inp.material.given else f"{r.size} düz kayış"
        belt = f"{name}, b = {plain(r.width)} mm, L = {fmt(r.length, 1)} mm"
    return (f"{belt}; a = {fmt(r.center_distance, 1)} mm, V = {fmt(r.speed)} m/s; kapasite {fmt(r.capacity)} kW, "
            f"Ph = {fmt(r.design_power)} kW")


def _print_summary(inp: BeltInput, r: BeltResult, out: Out) -> None:
    out(summary_text(inp, r))
    _table(out, [SUMMARY_COLUMNS, *summary_rows(inp, r)])
    warnings = [n.text for n in r.notices if n.kind == WARNING]
    notes = [n.text for n in r.notices if n.kind != WARNING]
    for title, label, texts in (("Uyarılar (kararı değiştirmez):", "UYARI", warnings), ("Notlar:", "Not", notes)):
        if texts:
            out("")
            out(title)
            for text in texts:
                out(f"  • {label}: {text}")


def assumption_lines(inp: BeltInput) -> list[str]:
    return [*ASSUMPTIONS, *([CATALOGUE] if isinstance(inp, VInput) else []), OUT_OF_SCOPE]


# ------------------------------------------------------------------ rapor

BELT_SECTIONS: dict[type, tuple[str, Callable]] = {
    FlatResult: ("Gerilmeler ve genişlik", _print_flat), VResult: ("Kayış sayısı", _print_v),
    TimingResult: ("Kayış genişliği", _print_timing)}


def needs_selection(inp: BeltInput) -> bool:
    """Kesiti, hatveyi, küçük kasnağı ya da diş sayılarını program seçiyor."""
    if isinstance(inp, VInput):
        return inp.profile is None or inp.small_diameter is None
    return isinstance(inp, TimingInput) and (inp.pitch is None or inp.teeth is None)


def calculation_sections(design: BeltDesign) -> list[Section]:
    """Hesap bölümleri sırayla: (numarasız başlık, satırları yazan fonksiyon)."""
    inp, r = design.inp, design.result
    power, designed = design_power(inp)
    sections: list[Section] = [
        ("Tork ve hesap gücü", lambda out: _print_power(design, power, designed, small_torque(inp), out))]
    if needs_selection(inp):
        sections.append(("Seçim", lambda out: _print_selection(design, designed, out)))
    if r is not None:
        title, body = BELT_SECTIONS[type(r)]
        sections += [("Geometri ve hız", lambda out: _print_geometry(inp, r, out)), (title, lambda out: body(inp, r, out)),
                     ("Kuvvetler, ön gerilme ve mil hesabına girilecek değerler", lambda out: _print_forces(inp, r, out)),
                     ("Kontroller", lambda out: _print_checks(inp, r, out))]
    return sections


def print_belt_report(design: BeltDesign, out: Out = print) -> None:
    inp, r = design.inp, design.result
    out("=" * 64)
    out(f"KAYIŞ-KASNAK HESABI ({TYPE_NAMES[inp.type]})")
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

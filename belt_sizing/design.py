"""Karar: verilen kayışın denetimi ya da kesit, hatve, çap ve diş sayısı seçimi; uyarı ve notlar."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import fields, replace

from shaft_sizing.input_loader import DesignError
from shaft_sizing.report import fmt
from shaft_sizing.text_report import plain

from .geometry import TOL, belt_geometry, center_distance, minimum_distance, nearest, round_down, round_up
from .models import (
    NOTE,
    STATUS_FAIL,
    STATUS_OK,
    WARNING,
    BeltDesign,
    BeltInput,
    BeltResult,
    Candidate,
    Drive,
    FlatInput,
    FlatResult,
    Notice,
    Pair,
    TimingInput,
    TimingResult,
    VInput,
    VResult,
)
from .power import (
    MIN_MESH,
    V_TENSION_BASE,
    belt_forces,
    belt_speed,
    length_factor,
    mesh_factor,
    power_from_torque,
    timing_power,
    torque,
    v_belt_power,
    width_factor,
    wrap_factor,
)
from .tables import (
    FLAT_DIAMETERS,
    FLAT_WIDTHS,
    PITCHES,
    PROFILES,
    PULLEY_TEETH,
    TIMING_BOUNDARIES,
    V_BOUNDARIES,
    V_MAX_FREQUENCY,
    V_MAX_SPEED,
    min_teeth,
    start_index,
)

SMALL_WRAP = 120.0                       # β1 [°]
DISTANCE_RANGE = (0.7, 2.0)              # a/(d1 + d2)
MAX_DISTANCE_SHIFT = 0.10
MAX_RATIO_DEVIATION = 0.05

# Hesaplanamayan denemenin nedeni, deneme tablosundaki yazılışıyla
PROBLEMS = {
    "touching": "kasnaklar birbirine değiyor",
    "no_length": "yeten standart boy yok",
    "no_large_pulley": "büyük kasnak standart çapların dışında",
    "no_power": "bu devirde güç iletmiyor",
    "few_mesh": "kavrayan diş 3'ten az",
}


class NotComputable(DesignError):
    """Bu kasnaklarla hesap yapılamıyor."""

    def __init__(self, code: str, message: str, large: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.large = large                # seçilebildiyse büyük kasnağın çapı ya da diş sayısı


# ------------------------------------------------------------------ yazım

def compare(value: float, limit: float, digits: int = 2) -> tuple[str, str]:
    """(değer, sınır) yazılışı; yuvarlanınca aynı görünüyorlarsa basamak artar. Sınırda gereksiz sıfır yazılmaz."""
    while value != limit and digits < 12 and fmt(value, digits) == fmt(limit, digits):
        digits += 1
    return fmt(value, digits), fmt(limit, digits).rstrip("0").rstrip(",")


def _above(name: str, symbol: str, value: float, limit: float, unit: str, digits: int = 2) -> str | None:
    """'hız: V = 43,25 > 42 m/s'; sınır aşılmıyorsa None."""
    if value <= limit * (1 + TOL):
        return None
    shown, bound = compare(value, limit, digits)
    return f"{name}: {symbol} = {shown} > {bound} {unit}"


def _joined(*items: str | None) -> tuple[str, ...]:
    return tuple(item for item in items if item is not None)


# ------------------------------------------------------------------ ortak hesap

def _fields(part: object) -> dict:
    return {f.name: getattr(part, f.name) for f in fields(part)}


def design_power(inp: BeltInput) -> tuple[float, float]:
    """(P, Ph) [kW]"""
    power = power_from_torque(inp.torque, inp.speed_rpm) if inp.power_kw is None else inp.power_kw
    return power, inp.service_factor * power


def small_torque(inp: BeltInput) -> float:
    """T1 [N·mm]"""
    return torque(inp.power_kw, inp.speed_rpm) if inp.torque is None else inp.torque


def large_diameter(ratio: float, d1: float, sizes: Sequence[int]) -> float:
    """ratio·d1'e en yakın standart çap."""
    target = ratio * d1
    if target > sizes[-1] * (1 + TOL):
        raise NotComputable("no_large_pulley", (
            f"Büyük kasnak seçilemiyor: d2 = {plain(ratio)}·{plain(d1)} = {fmt(target)} mm, standart çapların sonunu "
            f"({plain(sizes[-1])} mm) aşıyor. Oranı ya da küçük kasnağı küçültün ya da çapı 'belt_drive.large_diameter_mm' ile "
            "kendiniz yazın."))
    return nearest([d for d in sizes if d >= d1 * (1 - TOL)], target)


def _touching(given: str, low: float, advice: str, large: float) -> NotComputable:
    return NotComputable("touching", f"Kasnaklar birbirine değiyor: {given}; eksen aralığı {fmt(low)} mm'den büyük olmalı. "
                                     f"{advice}", large)


def _drive(inp: BeltInput, d1: float, d2: float, a: float, start: float, low: float, crossed: bool = False) -> Drive:
    wrap1, wrap2, length = belt_geometry(d1, d2, a, crossed)
    return Drive(diameter=(d1, d2), center_distance=a, wrap=(wrap1, wrap2), length=length,
                 speed=belt_speed(d1, inp.speed_rpm), start_distance=start, min_distance=low)


def _fitted_drive(inp: BeltInput, d1: float, d2: float, low: float, own: float | None, own_text: str,
                  lengths: Sequence[float], large: float) -> Drive:
    """Boyu standart olan kayış: a, eldeki (own) ya da a0'a en yakın standart boydan bulunur."""
    shortest = belt_geometry(d1, d2, low)[2]
    start = d1 + d2 if inp.center_distance is None else inp.center_distance
    if own is not None:
        if own <= shortest * (1 + TOL):
            raise _touching(f"{own_text} L = {fmt(own)} mm boyundadır, bu kasnaklara L > {fmt(shortest)} mm gerekir", low,
                            "Daha uzun bir kayış ya da daha küçük kasnaklar seçin.", large)
        length = own
    else:
        if start <= low * (1 + TOL):
            raise _touching(f"a0 = {fmt(start)} mm", low, "'belt_drive.center_distance_mm' değerini büyütün ya da auto yazın.",
                            large)
        usable = [value for value in lengths if value > shortest * (1 + TOL)]
        if not usable:
            raise NotComputable("no_length", (
                f"Bu kasnaklara yeten standart boy yok: L > {fmt(shortest)} mm gerekir, en uzun standart kayış "
                f"{fmt(max(lengths))} mm. Daha küçük kasnaklar ya da daha büyük bir kesit (hatve) seçin."), large)
        length = nearest(usable, belt_geometry(d1, d2, start)[2])
    drive = _drive(inp, d1, d2, center_distance(length, d1, d2), start, low)
    return replace(drive, length=length)


def _common(inp: BeltInput, drive: Drive, ratio: float, tension_ratio: float | None, belt_mass: float) -> dict:
    """BeltResult'ın kayış türüne bağlı olmayan alanları."""
    power, designed = design_power(inp)
    rpm = (inp.speed_rpm, inp.speed_rpm / ratio)
    torques = (small_torque(inp), torque(power, rpm[1]))
    return _fields(drive) | _fields(belt_forces(drive, designed, torques, tension_ratio, belt_mass)) | dict(
        ratio=ratio, rpm=rpm, torque=torques, service_factor=inp.service_factor, power=power, design_power=designed)


# ------------------------------------------------------------------ uyarı ve notlar

def _general_notices(inp: BeltInput, drive: Drive, reached: float, symbol: str) -> Iterator[Notice]:
    """reached: gerçekleşen büyük/küçük oranı."""
    wrap, (d1, d2), a = math.degrees(drive.wrap[0]), drive.diameter, drive.center_distance
    if wrap < SMALL_WRAP * (1 - TOL):
        yield Notice(WARNING, "small_wrap", f"Küçük kasnaktaki sarılma açısı küçük: β1 = {compare(wrap, SMALL_WRAP, 1)[0]}° < "
                                            "120°. Eksen aralığını büyütün ya da oranı küçültün.")
    low, high = (share * (d1 + d2) for share in DISTANCE_RANGE)
    if not low * (1 - TOL) <= a <= high * (1 + TOL):
        yield Notice(WARNING, "center_distance", f"Eksen aralığı a = {fmt(a, 1)} mm, önerilen (0,7…2)·(d1 + d2) = "
                                                 f"{fmt(low, 1)}…{fmt(high, 1)} mm aralığının dışında.")
    if inp.center_distance is not None and abs(a - inp.center_distance) > MAX_DISTANCE_SHIFT * inp.center_distance * (1 + TOL):
        change = 100 * (a / inp.center_distance - 1)
        yield Notice(WARNING, "center_distance_shift",
                     f"Eksen aralığı standart boy yüzünden {plain(inp.center_distance)} mm yerine {fmt(a, 1)} mm oldu "
                     f"(%{fmt(abs(change), 1)} {'büyüdü' if change > 0 else 'küçüldü'}).")
    if inp.ratio is not None and abs(reached / inp.ratio - 1) > MAX_RATIO_DEVIATION * (1 + TOL):
        yield Notice(WARNING, "ratio_deviation", f"{symbol} = {fmt(reached, 3)}, istenen {plain(inp.ratio)} oranından "
                                                 f"%{fmt(100 * abs(reached / inp.ratio - 1), 1)} sapıyor.")


def _diameter_notice(diameters: Pair, sizes: Sequence[int], where: str) -> Iterator[Notice]:
    if odd := [f"d{i} = {plain(d)} mm" for i, d in enumerate(diameters, start=1) if d not in sizes]:
        yield Notice(NOTE, "nonstandard_diameter", f"{' ve '.join(odd)}, {where} standart çapları (R20, "
                                                   f"{sizes[0]}…{sizes[-1]} mm) arasında yok.")


# ------------------------------------------------------------------ düz kayış

def evaluate_flat(inp: FlatInput) -> FlatResult:
    m, s, d1 = inp.material, inp.thickness, inp.small_diameter
    d2 = inp.large_diameter or large_diameter(inp.ratio, d1, FLAT_DIAMETERS)
    low = minimum_distance(d1, d2)
    a = float(round_up(d1 + d2)) if inp.center_distance is None else inp.center_distance
    if a <= low * (1 + TOL):
        raise _touching(f"a = {fmt(a)} mm", low, "'belt_drive.center_distance_mm' değerini büyütün ya da auto yazın.", d2)
    drive = _drive(inp, d1, d2, a, a, low, inp.crossed)
    v, designed = drive.speed, design_power(inp)[1]
    ft = 1000 * designed / v

    sigma_bend = m.bending_modulus * s / d1
    sigma_centrifugal = m.density * v * v / 1e6
    available = m.allowable_stress - sigma_bend - sigma_centrifugal
    grip = math.exp(inp.friction * drive.wrap[0])
    required = ft * grip / ((grip - 1) * s * available) if available > 0 else None
    width = inp.width
    if width is None:
        width = next((float(b) for b in FLAT_WIDTHS if required is not None and b >= required * (1 - TOL)),
                     float(FLAT_WIDTHS[-1]))
    area = width * s
    sigma_tight = ft * grip / ((grip - 1) * area)
    total = sigma_tight + sigma_centrifugal + sigma_bend
    creep = None if m.modulus is None else ft / (area * m.modulus)
    slips = creep is not None and creep >= 1         # kayış kendi boyu kadar uzar: kayma formülünün anlamı yok
    limit = math.sqrt(max(0.0, m.allowable_stress - sigma_bend) * 1e6 / m.density)
    common = _common(inp, drive, d2 / d1 / (1 - (0.0 if creep is None or slips else creep)), grip, m.density * area / 1e6)

    failures = _joined(
        _above("gerilme", "σtop", total, m.allowable_stress, "MPa"),
        _above("hız", "V", v, m.max_speed, "m/s") if m.max_speed is not None else None,
        _above("eğilme frekansı", "fb", common["bend_frequency"], m.max_frequency, "1/s", 1)
        if m.max_frequency is not None else None,
        f"elastik kayma: ψ = {fmt(creep)} ≥ 1" if slips else None)
    return FlatResult(
        size=m.name, **common, width=width, required_width=required, sigma_bend=sigma_bend,
        sigma_centrifugal=sigma_centrifugal, sigma_tight=sigma_tight, sigma_total=total, sigma_allow=m.allowable_stress,
        sigma_available=available, tension_ratio=grip, friction=inp.friction, creep=creep, speed_limit=limit,
        speed_optimum=limit / math.sqrt(3), capacity=max(0.0, available * (grip - 1) / grip * area * v / 1000),
        failures=failures, notices=(*_general_notices(inp, drive, d2 / d1, "d2/d1"),
                                    *_diameter_notice(drive.diameter, FLAT_DIAMETERS, "düz kayış kasnağının")),
        status=STATUS_FAIL if failures else STATUS_OK)


# ------------------------------------------------------------------ dar V kayışı

def evaluate_v(inp: VInput, name: str, d1: float) -> VResult:
    profile = PROFILES[name]
    d2 = inp.large_diameter or large_diameter(inp.ratio, d1, profile.pulleys)
    drive = _fitted_drive(inp, d1, d2, minimum_distance(d1, d2, profile.groove), inp.belt_length, "Eldeki kayış",
                          tuple(profile.lengths), d2)
    ratio, wrap = d2 / d1, drive.wrap[0]
    one = v_belt_power(name, d1, inp.speed_rpm, ratio)
    if one <= 0:
        raise NotComputable("no_power", (
            f"{name} kayışı bu devirde güç iletmiyor: d1 = {plain(d1)} mm ve V = {fmt(drive.speed)} m/s iken P1 = "
            f"{fmt(one, 3)} kW ≤ 0. Devri düşürün ya da başka bir çap ya da kesit seçin."), d2)
    c1, c3 = wrap_factor(wrap), length_factor(name, drive.length)
    required = design_power(inp)[1] / (one * c1 * c3)
    allowed = inp.max_belts if inp.belts is None else inp.belts
    belts = max(1, round_up(required)) if inp.belts is None else inp.belts
    grip = V_TENSION_BASE ** (wrap / math.pi)
    common = _common(inp, drive, ratio, grip, belts * profile.mass)

    failures = _joined(_above("kayış sayısı", "gerekli z", required, allowed, "adet"),
                       _above("hız", "V", drive.speed, V_MAX_SPEED, "m/s"),
                       _above("eğilme frekansı", "fb", common["bend_frequency"], V_MAX_FREQUENCY, "1/s", 1))
    notices = [*_general_notices(inp, drive, ratio, "d2/d1"),
               *_diameter_notice(drive.diameter, profile.pulleys, f"{name} kesitinin")]
    if drive.length not in profile.lengths:
        notices.append(Notice(NOTE, "nonstandard_length", f"L = {plain(drive.length)} mm, {name} kayışının standart boyları "
                                                          "arasında yok."))
    return VResult(
        size=name, **common, belts=belts, belts_required=required, belt_power=one, wrap_factor=c1, length_factor=c3,
        tension_ratio=grip, face_width=(belts - 1) * profile.spacing + 2 * profile.edge, capacity=belts * one * c1 * c3,
        failures=failures, notices=tuple(notices), status=STATUS_FAIL if failures else STATUS_OK)


# ------------------------------------------------------------------ dişli kayış

def large_teeth(ratio: float, z1: int) -> int:
    """ratio·z1'e en yakın tam sayı, buçuk yukarı."""
    return round_down(ratio * z1 + 0.5)


def evaluate_timing(inp: TimingInput, name: str, teeth: tuple[int, int]) -> TimingResult:
    pitch, (z1, z2) = PITCHES[name], teeth
    d1, d2 = (pitch.pitch * z / math.pi for z in teeth)
    own = None if inp.belt_teeth is None else pitch.pitch * inp.belt_teeth
    drive = _fitted_drive(inp, d1, d2, minimum_distance(d1, d2), own, f"zb = {inp.belt_teeth} dişli kayış",
                          [pitch.pitch * zb for zb in pitch.belts], z2)
    mesh = round_down(z1 * drive.wrap[0] / (2 * math.pi))
    if mesh < MIN_MESH:
        raise NotComputable("few_mesh", (
            f"Küçük kasnakta yalnız {mesh} diş kavrıyor (β1 = {fmt(math.degrees(drive.wrap[0]), 1)}°, z1 = {z1}); en az "
            f"{MIN_MESH} diş kavramalı. z1'i ya da eksen aralığını büyütün."), z2)
    designed = design_power(inp)[1]
    powers = {b: timing_power(name, b, drive.speed, mesh) for b in (pitch.widths if inp.width is None else (inp.width,))}
    width = float(next((b for b, power in powers.items() if power >= designed * (1 - TOL)), max(powers)))
    capacity = powers[width]
    common = _common(inp, drive, z2 / z1, None, width / pitch.base_width * pitch.mass)

    low_power = None
    if capacity < designed * (1 - TOL):
        shown = compare(capacity, designed)
        low_power = f"güç: kapasite = {shown[0]} < Ph = {shown[1]} kW"
    failures = _joined(low_power, _above("hız", "V", drive.speed, pitch.max_speed, "m/s"))
    smallest = min_teeth(name, inp.speed_rpm)
    notices = [*_general_notices(inp, drive, z2 / z1, "z2/z1"),
               *_timing_notices(inp, name, teeth, d1, width, smallest, round(drive.length / pitch.pitch))]
    return TimingResult(
        size=name, **common, teeth=teeth, belt_teeth=round(drive.length / pitch.pitch), teeth_in_mesh=mesh,
        mesh_factor=mesh_factor(mesh), width_factor=width_factor(name, width), width=width, min_teeth=smallest,
        capacity=capacity, failures=failures, notices=tuple(notices), status=STATUS_FAIL if failures else STATUS_OK)


def _timing_notices(inp: TimingInput, name: str, teeth: tuple[int, int], d1: float, width: float, smallest: int | None,
                    belt_teeth: int) -> Iterator[Notice]:
    pitch = PITCHES[name]
    if smallest is None:
        yield Notice(WARNING, "speed_table", f"{name} hatvesi için n1 = {plain(inp.speed_rpm)} d/dk'da en küçük diş sayısı "
                                             "tabloda yok; bu devirde önerilmez.")
    elif teeth[0] < smallest:
        yield Notice(WARNING, "few_teeth", f"z1 = {teeth[0]} < zmin = {smallest} ({name}, n1 = {plain(inp.speed_rpm)} d/dk): "
                                           "dişler küçük kasnakta çok bükülür, kayışın ömrü kısalır.")
    if width > d1 * (1 + TOL):
        shown = compare(width, d1, 1)
        yield Notice(WARNING, "wide_belt", f"Kayış küçük kasnağın çapından geniş: b = {plain(width)} mm > d1 = {shown[1]} mm. "
                                           "Daha çok diş ya da daha büyük hatve seçin.")
    if belt_teeth not in pitch.belts:
        yield Notice(NOTE, "nonstandard_length", f"zb = {belt_teeth}, {name} hatvesinin standart kayışları arasında yok.")
    if width not in pitch.widths:
        yield Notice(NOTE, "nonstandard_width", f"b = {plain(width)} mm, {name} hatvesinin standart genişlikleri arasında yok.")


# ------------------------------------------------------------------ seçim

def _checked(r: BeltResult, extra: str | None = None) -> Candidate:
    """Hesaplanan deneme. extra: karardan ayrı aranan seçim koşulu sağlanmıyorsa nedeni."""
    for value in _fields(r).values():
        if any(isinstance(v, float) and not math.isfinite(v) for v in (value if isinstance(value, tuple) else (value,))):
            raise OverflowError
    small, large = r.teeth if isinstance(r, TimingResult) else r.diameter
    reasons = [*(failure.partition(":")[0] for failure in r.failures), *([] if extra is None else [extra])]
    return Candidate(r.size, small, large, r, ok=not reasons, reason=", ".join(reasons))


def _attempt(size: str, small: float, evaluate: Callable[[], BeltResult],
             missing: Callable[[BeltResult], str | None] = lambda result: None) -> Candidate:
    """Seçimdeki bir deneme; hesaplanamıyorsa nedeniyle."""
    try:
        result = evaluate()
    except NotComputable as problem:
        return Candidate(size, small, problem.large, problem=problem.code, reason=PROBLEMS[problem.code])
    return _checked(result, missing(result))


def search_order(names: Sequence[str], start: int) -> tuple[str, ...]:
    """Bölgenin kendisi, sonra büyükleri, sonra küçükleri büyükten küçüğe."""
    return (*names[start:], *reversed(names[:start]))


def _v_candidates(inp: VInput) -> Iterator[Candidate]:
    names = (inp.profile,) if inp.profile is not None else search_order(
        tuple(PROFILES), start_index(V_BOUNDARIES, inp.speed_rpm, design_power(inp)[1]))
    for name in names:
        profile = PROFILES[name]
        if inp.small_diameter is not None:
            if inp.small_diameter >= profile.diameters[0]:
                yield _attempt(name, inp.small_diameter, lambda: evaluate_v(inp, name, inp.small_diameter))
            continue
        for d1 in profile.pulleys:
            if inp.ratio * d1 > profile.diameters[1] * (1 + TOL):
                break
            yield _attempt(name, d1, lambda: evaluate_v(inp, name, d1))
            if belt_speed(d1, inp.speed_rpm) > V_MAX_SPEED * (1 + TOL):
                break                     # daha büyük çap daha da hızlı


def _timing_candidates(inp: TimingInput) -> Iterator[Candidate]:
    names = (inp.pitch,) if inp.pitch is not None else search_order(
        tuple(PITCHES), start_index(TIMING_BOUNDARIES, inp.speed_rpm, design_power(inp)[1]))
    for name in names:
        smallest = min_teeth(name, inp.speed_rpm)

        def missing(r: TimingResult) -> str | None:
            if inp.teeth is None:
                return "b > d1" if r.width > r.diameter[0] * (1 + TOL) else None
            if smallest is None:
                return "bu devir için zmin yok"
            return f"z1 < zmin = {smallest}" if r.teeth[0] < smallest else None

        if inp.teeth is not None:
            yield _attempt(name, inp.teeth[0], lambda: evaluate_timing(inp, name, inp.teeth), missing)
            continue
        if smallest is None:
            continue
        for z1 in (z for z in PULLEY_TEETH if z >= smallest):
            yield _attempt(name, z1, lambda: evaluate_timing(inp, name, (z1, large_teeth(inp.ratio, z1))), missing)
            if belt_speed(PITCHES[name].pitch * z1 / math.pi, inp.speed_rpm) > PITCHES[name].max_speed * (1 + TOL):
                break


def _only_attempt(inp: BeltInput) -> BeltResult | None:
    """Kesit (hatve) ve küçük kasnak verilmişse tek denemenin sonucu, yetersiz de olsa; seçim gerekiyorsa None."""
    if isinstance(inp, FlatInput):
        return evaluate_flat(inp)
    if isinstance(inp, VInput) and inp.profile is not None and inp.small_diameter is not None:
        return evaluate_v(inp, inp.profile, inp.small_diameter)
    if isinstance(inp, TimingInput) and inp.pitch is not None and inp.teeth is not None:
        return evaluate_timing(inp, inp.pitch, inp.teeth)
    return None


def design_belt(inp: BeltInput) -> BeltDesign:
    """Verilen kayışı denetler; kesit, hatve ya da küçük kasnak auto ise uygun olan ilk denemeyi seçer."""
    try:
        return _design(inp)
    except DesignError:
        raise
    except (ArithmeticError, ValueError) as exc:         # 1e200 N·m gibi: sayı taşar ya da sıfıra iner
        raise DesignError("Girilen değerler hesap yapılamayacak kadar büyük ya da küçük; birimlerini denetleyin.") from exc


def _design(inp: BeltInput) -> BeltDesign:
    if not all(map(math.isfinite, (*design_power(inp), small_torque(inp)))):
        raise OverflowError
    if (result := _only_attempt(inp)) is not None:
        return BeltDesign(inp, (_checked(result),), result, result.status)
    tried: list[Candidate] = []
    for candidate in _v_candidates(inp) if isinstance(inp, VInput) else _timing_candidates(inp):
        tried.append(candidate)
        if candidate.ok:
            return BeltDesign(inp, tuple(tried), candidate.result, STATUS_OK)
    return BeltDesign(inp, tuple(tried), None, STATUS_FAIL)

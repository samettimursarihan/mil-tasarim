"""3. aşama: rulman ve mil-göbek bağlantısı seçimi, montaj, çakışma ve omuz kontrolü, genel sonuç."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .assembly import (
    GEOM_TOL,
    AxialSpan,
    AxialSupport,
    axial_support,
    find_collisions,
    mm,
    mounting_sides,
    seat_step_index,
    side_text,
    sorted_steps,
)
from .bearings import BearingLoad, BearingResult, select_bearing
from .calculations import worst
from .elements import element_names, genitive
from .fatigue import MISSING_SUFFIX, STATUS_FAIL, FatigueResult, section_cases
from .keys import KeyResult, select_key
from .models import ShaftInput, ShaftResult
from .press_fit import (
    LEFT_EDGE,
    MIDDLE,
    RIGHT_EDGE,
    PressFitResult,
    SeatLoad,
    ShaftMaterial,
    select_press_fit,
)
from .spline import SplineResult, select_splines, spline_ends

STATUS_OK = "UYGUN"


@dataclass(frozen=True)
class MountResult:
    label: str                   # 'Yatak A', 'Dişli', ...
    x: float
    seat_diameter: float
    from_left: bool
    from_right: bool
    bore: float | None = None    # kamalı göbeğin deliği; öbür parçalarda delik oturma çapındadır

    @property
    def side(self) -> str | None:
        return side_text(self.from_left, self.from_right)

    @property
    def status(self) -> str:
        return STATUS_OK if self.side else STATUS_FAIL


@dataclass(frozen=True)
class CarriedAxial:
    """Sıkı geçmenin sürtünmeyle taşıdığı eksenel kuvvet, bir yöndeki en büyüğü."""
    label: str
    force: float                 # [N]
    ratio: float                 # hangi yük durumu
    direction: int               # +1 sağa, −1 sola


@dataclass(frozen=True)
class SelectionResult:
    bearings: tuple[BearingResult, ...]
    keys: tuple[KeyResult, ...]
    mounting: tuple[MountResult, ...]
    spans: tuple[AxialSpan, ...]
    collisions: tuple[tuple[AxialSpan, AxialSpan], ...]
    coverage_warnings: tuple[str, ...]   # 2. aşama uyarıları + mil-göbek bağlantılarının yerleri
    overall_status: str
    supports: tuple[AxialSupport, ...] = ()     # eksenel kuvvetin dayandığı yüzeyler; karara girmez
    press_fits: tuple[PressFitResult, ...] = ()
    carried: tuple[CarriedAxial, ...] = ()      # sıkı geçmelerin taşıdığı eksenel kuvvetler
    splines: tuple[SplineResult, ...] = ()

    @property
    def shoulder_note(self) -> str | None:
        """Omzu olmayan yüzeyler için not; hepsinin omzu varsa None."""
        missing = [f"{s.owner} {'sağında' if s.side > 0 else 'solunda'}" for s in self.supports if not s.has_shoulder]
        if not missing:
            return None
        return f"Eksenel kuvvet için omuz yok: {', '.join(missing)}. Burç, segman ya da somun gerekir."

    def mount_side(self, label: str) -> str | None:
        for m in self.mounting:
            if m.label == label:
                return m.side
        return None

    def part_status(self, part: BearingResult | KeyResult | PressFitResult | SplineResult) -> str:
        """Parça listesindeki durum: elemanı monte edilemeyen parça da YETERSİZ sayılır."""
        label = f"Yatak {part.label}" if isinstance(part, BearingResult) else part.element
        return part.status if self.mount_side(label) else STATUS_FAIL


def element_positions(inp: ShaftInput) -> list[tuple[str, float]]:
    names = element_names(inp)
    return [
        ("Yatak A", inp.bearing_a_x),
        (names[0], inp.elements[0].x),
        ("Yatak B", inp.bearing_b_x),
        (names[1], inp.elements[1].x),
    ]


def bearing_loads(inp: ShaftInput, res: ShaftResult, label: str) -> tuple[BearingLoad, ...]:
    """Yatağın yük durumlarındaki radyal ve eksenel yükleri; eksenel yükü yalnız sabit yatak alır."""
    result = []
    for case in res.cases:
        a, b = case.reaction_a.resultant, case.reaction_b.resultant
        force = a if label == "A" else b
        if force < 1e-9 * max(a, b, 1.0):
            force = 0.0
        result.append(BearingLoad(case.ratio, force, abs(case.axial_reaction) if label == inp.locating else 0.0))
    return tuple(result)


def element_axial_loads(inp: ShaftInput, res: ShaftResult) -> list[list[tuple[float, float]]]:
    """Her elemanın yük durumlarındaki eksenel kuvveti: (r, Fx)."""
    result: list[list[tuple[float, float]]] = [[], []]
    for case in res.cases:
        forces = iter(case.forces)                           # önce kaplin dışındaki elemanlar, sonra ek kuvvetler
        for i, element in enumerate(inp.elements):
            fx = next(forces).fx if element.kind != "coupling" else 0.0
            result[i].append((case.ratio, fx))
    return result


def _by_direction(loads: list[tuple[float, float]]) -> list[tuple[int, float, float]]:
    """Kuvvetin her yönü için (yön, r, en büyük kuvvet)."""
    result = []
    for direction in dict.fromkeys(1 if fx > 0 else -1 for _, fx in loads if fx):
        ratio, fx = worst([v for v in loads if v[1] * direction > 0], lambda v: abs(v[1]))
        result.append((direction, ratio, abs(fx)))
    return result


def carried_axials(inp: ShaftInput, res: ShaftResult, press_fits: tuple[PressFitResult, ...]) -> tuple[CarriedAxial, ...]:
    loads = element_axial_loads(inp, res)
    return tuple(CarriedAxial(p.element, force, ratio, direction) for p in press_fits
                 for direction, ratio, force in _by_direction(loads[p.spec.element_index]))


def axial_supports(inp: ShaftInput, res: ShaftResult, bearings: list[BearingResult],
                   keys: tuple[KeyResult | SplineResult, ...],
                   press_fits: tuple[PressFitResult, ...] = ()) -> tuple[AxialSupport, ...]:
    """Eksenel kuvvetin dayandığı yüzeyler; bütün yük durumlarında, her yön için en büyük kuvvet.
    keys: eksenel kuvvet taşımayan bağlantılar (feder, kamalı mil). Sıkı geçmeli elemanda kuvveti geçme taşıdığından
    yüzey aranmaz.

    Helis dişli kuvvetin yönündeki yüzünden dayanır. Sabit yatağın iç bileziğini mil, kuvvetin geldiği yandaki
    omuzla iter: ΣFx sağa ise bilezik sol yüzünden tutulur.
    """
    names = element_names(inp)
    hubs = {k.spec.element_index: k.spec.hub_width for k in keys}
    widths = {b.label: b.selected.width for b in bearings if b.selected is not None}
    pressed = {p.spec.element_index for p in press_fits}
    rows = [(name, genitive(name), element.x, loads, 1, hubs.get(i))
            for i, (name, element, loads) in enumerate(zip(names, inp.elements, element_axial_loads(inp, res)))
            if i not in pressed]
    rows.append((f"{inp.locating} yatağı", f"{inp.locating} yatağının", inp.locating_x,
                 [(case.ratio, -case.axial_reaction) for case in res.cases], -1, widths.get(inp.locating)))
    parts = (("A yatağı", inp.bearing_a_x), ("B yatağı", inp.bearing_b_x),
             *((name.lower(), e.x) for name, e in zip(names, inp.elements)))
    result = []
    for label, owner, x, loads, face, width in rows:
        for direction, ratio, force in _by_direction(loads):
            result.append(axial_support(inp.fatigue.steps, x, label, owner, force, ratio, direction,
                                        face * direction, width, parts))
    return tuple(result)


def seat_loads(inp: ShaftInput, res: ShaftResult, x: float, width: float) -> tuple[SeatLoad, ...]:
    """Göbeğin kenarlarında ve ortasında milin iç kuvvetleri: bütün yük durumları, ortada x⁻ ve x⁺."""
    places = ((LEFT_EDGE, x - width / 2), (MIDDLE, x), (RIGHT_EDGE, x + width / 2))
    return tuple(SeatLoad(place, at, case) for place, at in places
                 for _, cases in section_cases(inp, res, at) for case in cases)


def select_press_fits(inp: ShaftInput, res: ShaftResult) -> tuple[PressFitResult, ...]:
    names, stiff = element_names(inp), inp.stiffness
    shaft = ShaftMaterial(inp.yield_strength) if stiff is None else \
        ShaftMaterial(inp.yield_strength, stiff.e_modulus, stiff.density)
    result = []
    for spec in inp.press_fits:
        i = spec.element_index
        x = inp.elements[i].x
        result.append(select_press_fit(spec, x, res.torque, res.element_forces[i].axial, inp.fatigue.steps, shaft,
                                       inp.omega, seat_loads(inp, res, x, spec.hub_width), names[i]))
    return tuple(result)


def analyze_selection(inp: ShaftInput, res: ShaftResult, fres: FatigueResult) -> SelectionResult:
    fat = inp.fatigue
    if fat is None:
        raise ValueError("Rulman/feder seçimi için 'fatigue.steps' (kademeler) gerekli.")
    steps = fat.steps
    speed_rpm = inp.omega * 60.0 / (2.0 * math.pi)

    # Rulmanlar
    bearings: list[BearingResult] = []
    if inp.bearing_design is not None:
        bd = inp.bearing_design
        for label, x in (("A", inp.bearing_a_x), ("B", inp.bearing_b_x)):
            loads = bearing_loads(inp, res, label)
            # Sabit yatak hep bilyalıdır; makaralı rulman yalnız serbest yatakta kullanılır
            roller = bd.free_bearing == "roller" and label == inp.free_bearing
            bearings.append(select_bearing(label, x, loads[0].radial, steps, bd.roller_catalog if roller else bd.catalog,
                                           speed_rpm, bd.life_hours, loads))

    # Federler
    names = element_names(inp)
    keys = tuple(select_key(k, inp.elements[k.element_index].x, res.torque, steps, names[k.element_index])
                 for k in inp.keys)
    press_fits = select_press_fits(inp, res)
    splines = select_splines(inp)

    # Montaj: kamalı göbeğin deliği kamaların iç çapındadır, öbür parçalarınki kademe çapında. Kamalı göbek
    # aynı profille kamalı kademenin üstünden de geçer.
    mounting = []
    profiles = {s.element: s.profile for s in splines}
    for label, x in element_positions(inp):
        idx = seat_step_index(steps, x, label)
        own = profiles.get(label)
        bore = None if own is None else own.inner
        left, right = mounting_sides(steps, idx, bore, tuple(s.seat_index for s in splines if s.profile == own))
        mounting.append(MountResult(label, x, sorted_steps(steps)[idx].diameter, left, right, bore))

    # Çakışma: rulman genişlikleri ve göbek genişlikleri
    spans: list[AxialSpan] = []
    for b in bearings:
        if b.selected is not None:
            w = b.selected.width
            spans.append(AxialSpan(f"Yatak {b.label} rulmanı ({b.selected.name})", b.x - w / 2, b.x + w / 2))
    for k in keys:
        spans.append(AxialSpan(f"{k.element} göbeği", k.hub_start, k.hub_end))
    for c in (*press_fits, *splines):
        spans.append(AxialSpan(f"{c.element} göbeği", c.hub_start, c.hub_end))
    spans.sort(key=lambda s: s.start)
    collisions = tuple(find_collisions(spans))

    # Kapsam: bağlantıların yerleri kritik kesit listesinde olmalı; sıkı geçmede momenti ortadakinden büyük olan göbek
    # kenarı, kamalı milde dış çap değişmeden kamaların bittiği yer de. 2. aşamada uyarısı yazılan konum ikinci kez yazılmaz.
    coverage = list(fres.coverage_warnings)
    section_xs = [*(s.x for s in fat.sections), *fres.coverage_positions]
    for k in keys:
        if not any(abs(k.x - xs) <= GEOM_TOL for xs in section_xs):
            coverage.append(f"{k.spec.name} yeri (x = {mm(k.x)} mm) kritik kesitler listesinde yok.")
    for p in press_fits:
        wanted = [(p.x, f"{p.spec.name} yeri (x = {mm(p.x)} mm) kritik kesitler listesinde yok.")]
        wanted += [(edge.x, f"{p.spec.name}, {edge.place} (x = {mm(edge.x)} mm) kritik kesitler listesinde yok; eğilme "
                            "momenti orada göbeğin ortasındakinden büyük.") for edge in p.edges_above_middle]
        for x, text in wanted:
            if not any(abs(x - xs) <= GEOM_TOL for xs in section_xs):
                coverage.append(text)
                section_xs.append(x)
    wanted = [(s.x, f"{s.spec.name} yeri (x = {mm(s.x)} mm)") for s in splines] + \
             [(x, f"Kamaların bittiği yer (x = {mm(x)} mm)") for x in spline_ends(inp)]
    for x, text in wanted:
        if not any(abs(x - xs) <= GEOM_TOL for xs in section_xs):
            coverage.append(f"{text} kritik kesitler listesinde yok.")
            section_xs.append(x)

    statuses = [s.status for s in fres.sections] + [b.status for b in bearings] + \
               [c.status for c in (*keys, *press_fits, *splines)] + [m.status for m in mounting]
    failed = any(s == STATUS_FAIL for s in statuses) or bool(collisions)
    overall = STATUS_FAIL if failed else STATUS_OK
    if coverage:
        overall += MISSING_SUFFIX
    return SelectionResult(
        bearings=tuple(bearings),
        keys=keys,
        mounting=tuple(mounting),
        spans=tuple(spans),
        collisions=collisions,
        coverage_warnings=tuple(coverage),
        overall_status=overall,
        supports=axial_supports(inp, res, bearings, (*keys, *splines), press_fits),
        press_fits=press_fits,
        carried=carried_axials(inp, res, press_fits),
        splines=splines,
    )

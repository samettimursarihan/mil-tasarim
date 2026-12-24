"""3. aşama: rulman ve feder seçimi, montaj, çakışma ve omuz kontrolü, genel sonuç."""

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
from .fatigue import MISSING_SUFFIX, STATUS_FAIL, FatigueResult
from .keys import KeyResult, select_key
from .models import ShaftInput, ShaftResult

STATUS_OK = "UYGUN"


@dataclass(frozen=True)
class MountResult:
    label: str                   # 'Yatak A', 'Dişli', ...
    x: float
    seat_diameter: float
    from_left: bool
    from_right: bool

    @property
    def side(self) -> str | None:
        return side_text(self.from_left, self.from_right)

    @property
    def status(self) -> str:
        return STATUS_OK if self.side else STATUS_FAIL


@dataclass(frozen=True)
class SelectionResult:
    bearings: tuple[BearingResult, ...]
    keys: tuple[KeyResult, ...]
    mounting: tuple[MountResult, ...]
    spans: tuple[AxialSpan, ...]
    collisions: tuple[tuple[AxialSpan, AxialSpan], ...]
    coverage_warnings: tuple[str, ...]   # 2. aşama uyarıları + feder yerleri
    overall_status: str
    supports: tuple[AxialSupport, ...] = ()     # eksenel kuvvetin dayandığı yüzeyler; karara girmez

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

    def part_status(self, part: BearingResult | KeyResult) -> str:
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


def axial_supports(inp: ShaftInput, res: ShaftResult, bearings: list[BearingResult],
                   keys: tuple[KeyResult, ...]) -> tuple[AxialSupport, ...]:
    """Eksenel kuvvetin dayandığı yüzeyler; bütün yük durumlarında, her yön için en büyük kuvvet.

    Helis dişli kuvvetin yönündeki yüzünden dayanır. Sabit yatağın iç bileziğini mil, kuvvetin geldiği yandaki
    omuzla iter: ΣFx sağa ise bilezik sol yüzünden tutulur.
    """
    names = element_names(inp)
    hubs = {k.spec.element_index: k.spec.hub_width for k in keys}
    widths = {b.label: b.selected.width for b in bearings if b.selected is not None}
    gears: list[list[tuple[float, float]]] = [[], []]        # her elemanda (r, Fx)
    for case in res.cases:
        forces = iter(case.forces)                           # önce kaplin dışındaki elemanlar, sonra ek kuvvetler
        for i, element in enumerate(inp.elements):
            fx = next(forces).fx if element.kind != "coupling" else 0.0
            gears[i].append((case.ratio, fx))
    rows = [(name, genitive(name), element.x, loads, 1, hubs.get(i))
            for i, (name, element, loads) in enumerate(zip(names, inp.elements, gears))]
    rows.append((f"{inp.locating} yatağı", f"{inp.locating} yatağının", inp.locating_x,
                 [(case.ratio, -case.axial_reaction) for case in res.cases], -1, widths.get(inp.locating)))
    parts = (("A yatağı", inp.bearing_a_x), ("B yatağı", inp.bearing_b_x),
             *((name.lower(), e.x) for name, e in zip(names, inp.elements)))
    result = []
    for label, owner, x, loads, face, width in rows:
        for direction in dict.fromkeys(1 if fx > 0 else -1 for _, fx in loads if fx):
            ratio, fx = worst([v for v in loads if v[1] * direction > 0], lambda v: abs(v[1]))
            result.append(axial_support(inp.fatigue.steps, x, label, owner, abs(fx), ratio, direction,
                                        face * direction, width, parts))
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

    # Montaj
    mounting = []
    for label, x in element_positions(inp):
        idx = seat_step_index(steps, x, label)
        left, right = mounting_sides(steps, idx)
        mounting.append(MountResult(label, x, sorted_steps(steps)[idx].diameter, left, right))

    # Çakışma: rulman genişlikleri ve göbek genişlikleri
    spans: list[AxialSpan] = []
    for b in bearings:
        if b.selected is not None:
            w = b.selected.width
            spans.append(AxialSpan(f"Yatak {b.label} rulmanı ({b.selected.name})", b.x - w / 2, b.x + w / 2))
    for k in keys:
        spans.append(AxialSpan(f"{k.element} göbeği", k.hub_start, k.hub_end))
    spans.sort(key=lambda s: s.start)
    collisions = tuple(find_collisions(spans))

    # Kapsam: feder yerleri kritik kesit listesinde olmalı. 2. aşamada uyarısı yazılan konum ikinci kez yazılmaz.
    coverage = list(fres.coverage_warnings)
    section_xs = [*(s.x for s in fat.sections), *fres.coverage_positions]
    for k in keys:
        if not any(abs(k.x - xs) <= GEOM_TOL for xs in section_xs):
            coverage.append(f"{k.spec.name} yeri (x = {mm(k.x)} mm) kritik kesitler listesinde yok.")

    statuses = [s.status for s in fres.sections] + [b.status for b in bearings] + \
               [k.status for k in keys] + [m.status for m in mounting]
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
        supports=axial_supports(inp, res, bearings, keys),
    )

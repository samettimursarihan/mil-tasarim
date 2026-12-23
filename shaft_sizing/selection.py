"""3. aşama: rulman ve feder seçimi, montaj ve çakışma kontrolü, genel sonuç."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .assembly import (
    GEOM_TOL,
    AxialSpan,
    find_collisions,
    mm,
    mounting_sides,
    seat_step_index,
    side_text,
    sorted_steps,
)
from .bearings import BearingResult, select_bearing
from .fatigue import MISSING_SUFFIX, STATUS_FAIL, FatigueResult
from .keys import LOCATION_NAMES, KeyResult, select_key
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

    def mount_side(self, label: str) -> str | None:
        for m in self.mounting:
            if m.label == label:
                return m.side
        return None

    def part_status(self, part: BearingResult | KeyResult) -> str:
        """Parça listesindeki durum: elemanı monte edilemeyen parça da YETERSİZ sayılır."""
        label = f"Yatak {part.label}" if isinstance(part, BearingResult) else LOCATION_NAMES[part.spec.location]
        return part.status if self.mount_side(label) else STATUS_FAIL


def element_positions(inp: ShaftInput) -> list[tuple[str, float]]:
    return [
        ("Yatak A", inp.bearing_a_x),
        ("Dişli", inp.gear.x),
        ("Yatak B", inp.bearing_b_x),
        ("Kaplin", inp.coupling.x),
    ]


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
        for label, x, r in (("A", inp.bearing_a_x, res.reaction_a), ("B", inp.bearing_b_x, res.reaction_b)):
            force = r.resultant
            if force < 1e-9 * max(res.reaction_a.resultant, res.reaction_b.resultant, 1.0):
                force = 0.0
            bearings.append(select_bearing(label, x, force, steps, bd.catalog, speed_rpm, bd.life_hours))

    # Federler
    positions = {"gear": inp.gear.x, "coupling": inp.coupling.x}
    keys = tuple(select_key(k, positions[k.location], res.torque, steps) for k in inp.keys)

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
        spans.append(AxialSpan(f"{LOCATION_NAMES[k.spec.location]} göbeği", k.hub_start, k.hub_end))
    spans.sort(key=lambda s: s.start)
    collisions = tuple(find_collisions(spans))

    # Kapsam: feder yerleri kritik kesit listesinde olmalı
    coverage = list(fres.coverage_warnings)
    section_xs = [s.x for s in fat.sections]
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
    )

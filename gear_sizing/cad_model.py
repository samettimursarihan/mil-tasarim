"""Dişli çiftinin STEP modeli. cadquery yalnızca burada ve yalnızca gerektiğinde import edilir.

Ölçüler mm'dir. Pinyonun ekseni Z'de, merkezi orijindedir; çarkınki x = a'dadır. Dişliler kavrama konumunda, z = 0…b
arasındadır. Helis dişlide pinyonun yönü girdidendir (varsayılan sağ), çarkınki tersidir; iki dişli genişlik boyunca
kavramada kalır.
"""

from __future__ import annotations

import math
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from shaft_sizing.cad_model import CadError, import_cadquery
from shaft_sizing.report import fmt

from .body import keyway_size, net_area
from .models import GEAR_NAMES, GearPairInput, GearPairResult, Pair
from .profile import ToothProfile, gear_center, mesh_rotation, tooth_profile

CURVE_POINTS = 16                # spline'ın geçtiği nokta sayısı, eğri başına
VOLUME_TOL = 5e-4                # hacmin, profil alanından bulunana göre izin verilen sapması. Burulan yüzeyler CAD
                                 # çekirdeğinde yaklaşık kurulur; az dişli helis pinyonda sapma 1,9e-4'e çıkar
SHORT_ARC = 1e-4                 # [mm] bundan kısa baş ya da dip yayı çizilmez, komşu eğriler uç uca getirilir
ASSEMBLY_NAME, PART_NAMES = "disli_cifti", ("pinyon", "cark")
INTERFERENCE = "Girişim var; modelde dişler birbirinin içine girer."


@dataclass(frozen=True)
class GearModelResult:
    path: Path
    volumes: Pair                    # [mm³]
    masses: Pair                     # [kg]
    warnings: tuple[str, ...]


def _outline_wire(cq, profile: ToothProfile, teeth: int, rotation: float):
    """Dişlinin çevresi: her dişte dip yayı, dip eğrisi, evolvent, baş yayı, evolvent, dip eğrisi."""
    pitch = 2 * math.pi / teeth
    flank, fillet = profile.flank.copy(), profile.fillet.copy()
    if profile.tip_radius * 2 * flank[0, 1] < SHORT_ARC:
        flank[0, 1] = 0.0
    if profile.root_radius * (pitch - 2 * fillet[-1, 1]) < SHORT_ARC:
        fillet[-1, 1] = pitch / 2
    tip, root = flank[0, 1], fillet[-1, 1]           # baş yayının ve dip yayının başladığı ψ

    def vector(radius: float, angle: float):
        return cq.Vector(radius * math.cos(angle), radius * math.sin(angle), 0)

    def curve(points: np.ndarray, axis: float, side: int):
        return cq.Edge.makeSpline([vector(radius, axis + side * psi) for radius, psi in points])

    def arc(radius: float, start: float, end: float):
        return cq.Edge.makeThreePointArc(vector(radius, start), vector(radius, (start + end) / 2), vector(radius, end))

    edges = []
    for k in range(teeth):
        axis = rotation + k * pitch
        edges += [curve(fillet[::-1], axis, -1), curve(flank[::-1], axis, -1)]
        if tip:
            edges.append(arc(profile.tip_radius, axis - tip, axis + tip))
        edges += [curve(flank, axis, 1), curve(fillet, axis, 1)]
        if root < pitch / 2:
            edges.append(arc(profile.root_radius, axis + root, axis + pitch - root))
    return cq.Wire.assembleEdges(edges)


def helix_twist(inp: GearPairInput, r: GearPairResult, i: int) -> float:
    """Genişlik boyunca burulma [rad]; saat yönünün tersi artı: sağ helis artı, sol helis eksi. İki dişlininki terstir."""
    return (1 if (inp.pinion_hand == "right") == (i == 0) else -1) * r.width * math.tan(inp.helix_angle) / (r.d[i] / 2)


def build_gear(inp: GearPairInput, r: GearPairResult, i: int):
    """Dişliyi, merkezi orijinde ve kavrama konumundaki dönüşüyle tek katı olarak kurar (cadquery Solid)."""
    cq = import_cadquery()
    wire = _outline_wire(cq, tooth_profile(inp, r, i, CURVE_POINTS), inp.teeth[i], mesh_rotation(inp, i))
    origin, normal = cq.Vector(0, 0, 0), cq.Vector(0, 0, r.width)
    twist = math.degrees(helix_twist(inp, r, i))
    solid = (cq.Solid.extrudeLinearWithRotation(wire, [], origin, normal, twist) if twist
             else cq.Solid.extrudeLinear(wire, [], normal))
    if inp.bore[i]:                  # burma bittikten sonra kesilir ki delik gerçek silindir olsun
        gear = cq.Workplane(obj=solid)
        gear = gear.cut(cq.Workplane("XY").circle(inp.bore[i] / 2).extrude(r.width))
        if inp.keyway[i]:
            width, depth = keyway_size(inp.bore[i])
            top = inp.bore[i] / 2 + depth
            gear = gear.cut(cq.Workplane("XY").center(0, top / 2).rect(width, top).extrude(r.width))
        solids = gear.solids().vals()
    else:
        solids = solid.Solids()
    name = GEAR_NAMES[i]
    if len(solids) != 1 or not solids[0].isValid():
        raise CadError(f"CAD modeli tek ve geçerli bir katı değil ({name}, katı sayısı: {len(solids)}).")
    check_volume(name, solids[0].Volume(), net_area(r.area[i], inp.bore[i], inp.keyway[i]) * r.width)
    return solids[0]


def check_volume(name: str, volume: float, expected: float) -> None:
    if not abs(volume / expected - 1) <= VOLUME_TOL:
        raise CadError(f"CAD modelinin hacmi beklenenden farklı ({name}: {fmt(volume, 1)} mm³, beklenen {fmt(expected, 1)} "
                       "mm³).")


def step_problem(r: GearPairResult | None) -> str | None:
    """Modelin yapılamama nedeni; yapılabiliyorsa None."""
    if r is None:
        return "Serideki hiçbir modül yetmediği için STEP modeli üretilemez."
    for name, rim, corner in zip(GEAR_NAMES, r.rim, r.corner):
        if rim is None:
            continue
        reason = "(sR ≤ 0)" if rim <= 0 else "(yuvanın köşesinde)" if corner else ""
        if reason:
            return (f"STEP modeli üretilemez: {name} deliği ya da feder yuvası diş dibine ulaşıyor {reason}. Deliği "
                    "küçültün ya da modülü büyütün.")
    return None


def _check_buildable(inp: GearPairInput, r: GearPairResult | None) -> None:
    if (problem := step_problem(r)) is not None:
        raise CadError(problem)


def _export(assembly, path: Path) -> None:
    """STEP yazar. Türkçe karakterli yollardan etkilenmemek için geçici klasör üzerinden taşınır."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_file = Path(tmp) / "gears.step"
        assembly.export(str(tmp_file))
        if not tmp_file.is_file():
            raise CadError(f"STEP dosyası yazılamadı: {path}")
        shutil.copyfile(tmp_file, path)


def create_gear_step(inp: GearPairInput, r: GearPairResult | None, path: str | Path) -> GearModelResult:
    """İki dişliyi kavrama konumunda, adlı parçalar olarak tek STEP dosyasına yazar."""
    _check_buildable(inp, r)
    cq = import_cadquery()
    path = Path(path)
    volumes = []
    try:
        assembly = cq.Assembly(name=ASSEMBLY_NAME)
        for i, part in enumerate(PART_NAMES):
            solid = build_gear(inp, r, i)
            volumes.append(solid.Volume())
            assembly.add(solid, name=part, loc=cq.Location(cq.Vector(*gear_center(r, i), 0)))
        _export(assembly, path)
    except (CadError, OSError):
        raise
    except Exception as exc:         # OpenCASCADE hataları
        raise CadError(f"STEP modeli üretilemedi: CAD çekirdeği hata verdi ({type(exc).__name__}).") from exc
    masses = tuple(v * 1e-9 * m.density for v, m in zip(volumes, inp.materials))
    warnings = (INTERFERENCE,) if any(n.code.startswith("interference") for n in r.notices) else ()
    return GearModelResult(path, (volumes[0], volumes[1]), (masses[0], masses[1]), warnings)

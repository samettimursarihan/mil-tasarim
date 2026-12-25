"""Milin STEP modeli. cadquery yalnızca burada ve yalnızca gerektiğinde import edilir.

Girdiler SI (m), CAD modeli mm'dir. Mil ekseni X, feder yuvaları +Z tarafındadır; kamalı kademede bir kama +Z yönündedir.
"""

from __future__ import annotations

import math
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .assembly import GEOM_TOL, sorted_steps
from .models import CadInput, FilletInput, ShaftInput, ShaftStep
from .selection import SelectionResult
from .spline import SplineProfile, step_profiles


class CadError(ValueError):
    """CAD modeli üretilemedi (Türkçe mesaj)."""


@dataclass(frozen=True)
class Keyway:
    x: float          # merkez [m]
    width: float      # b [m]
    length: float     # toplam boy L [m]
    depth: float      # t1, mil yüzeyinin en üst noktasından [m]
    form: str         # 'A' yuvarlak uçlu | 'B' düz uçlu


@dataclass(frozen=True)
class ModelResult:
    path: Path
    volume: float     # [m³]
    mass: float       # [kg]
    density: float    # [kg/m³]
    warnings: tuple[str, ...]


def import_cadquery():
    try:
        import cadquery
    except ImportError as exc:
        raise CadError("STEP modeli için cadquery gerekli ama kurulu değil. Kurulum: "
                       "pip install -r requirements-cad.txt") from exc
    return cadquery


def _mm(value: float) -> float:
    return round(value * 1e3, 9)   # 0,015·1000 gibi çarpımların kayan nokta kalıntısını atar


def _spline_gaps(cq, step: ShaftStep, profile: SplineProfile, reach: float):
    """Kamalı kademede kama aralarının kapladığı hacim: çapı 2·reach olan silindirden iç daire ve kamalar çıkarılır.

    reach mildeki en büyük yarıçaptan büyüktür; oluklar kademenin içinde kalan omuz yuvarlatmasını da keser.
    """
    length = _mm(step.end) - _mm(step.start)
    plane = cq.Workplane("YZ", origin=(_mm(step.start), 0, 0))          # yerel x = Y, yerel y = Z
    gaps = plane.circle(reach).circle(_mm(profile.inner) / 2).extrude(length)
    tooth = plane.center(0, reach).rect(_mm(profile.width), 2 * reach).extrude(length)
    for i in range(profile.teeth):
        gaps = gaps.cut(tooth.rotate((0, 0, 0), (1, 0, 0), 360.0 * i / profile.teeth))
    return gaps


def build_shaft(steps: tuple[ShaftStep, ...], fillets: tuple[FilletInput, ...] = (), chamfer: float = 0.0,
                keyways: tuple[Keyway, ...] = (), splines: tuple[tuple[ShaftStep, SplineProfile], ...] = ()):
    """Mili tek katı olarak kurar (cadquery Workplane, mm). splines: kamalı kademeler ve profilleri."""
    cq = import_cadquery()
    ordered = sorted_steps(steps)
    c = _mm(chamfer)
    x0, x1 = _mm(ordered[0].start), _mm(ordered[-1].end)
    r0, r1 = _mm(ordered[0].diameter) / 2, _mm(ordered[-1].diameter) / 2

    # Yarım profil, X ekseni etrafında döndürülür
    wp = cq.Workplane("XY").moveTo(x0, 0)
    if c > 0:
        wp = wp.lineTo(x0, r0 - c).lineTo(x0 + c, r0)
    else:
        wp = wp.lineTo(x0, r0)
    s45 = math.sqrt(0.5)
    for a, b in zip(ordered, ordered[1:]):
        x, ra, rb = _mm(a.end), _mm(a.diameter) / 2, _mm(b.diameter) / 2
        if ra == rb:
            continue
        r = next((_mm(f.radius) for f in fillets if abs(f.x - a.end) <= GEOM_TOL), 0.0)
        if r == 0:
            wp = wp.lineTo(x, ra).lineTo(x, rb)
        elif ra < rb:      # omuz sağda: yuvarlatma merkezi (x − r, ra + r)
            wp = (wp.lineTo(x - r, ra)
                  .threePointArc((x - r + r * s45, ra + r - r * s45), (x, ra + r)).lineTo(x, rb))
        else:              # omuz solda: yuvarlatma merkezi (x + r, rb + r)
            wp = (wp.lineTo(x, ra).lineTo(x, rb + r)
                  .threePointArc((x + r - r * s45, rb + r - r * s45), (x + r, rb)))
    if c > 0:
        wp = wp.lineTo(x1 - c, r1).lineTo(x1, r1 - c)
    else:
        wp = wp.lineTo(x1, r1)
    shaft = wp.lineTo(x1, 0).close().revolve(360, (0, 0, 0), (1, 0, 0))

    for k in keyways:
        seat = next(s for s in ordered if s.start - GEOM_TOL <= k.x <= s.end + GEOM_TOL)
        radius = _mm(seat.diameter) / 2
        plane = cq.Workplane("XY", origin=(_mm(k.x), 0, radius - _mm(k.depth)))
        sketch = (plane.slot2D(_mm(k.length), _mm(k.width)) if k.form == "A"
                  else plane.rect(_mm(k.length), _mm(k.width)))
        shaft = shaft.cut(sketch.extrude(_mm(k.depth) + 1.0))
    reach = max(_mm(s.diameter) for s in ordered) / 2 + 1.0
    for step, profile in splines:
        shaft = shaft.cut(_spline_gaps(cq, step, profile, reach))

    solids = shaft.solids().vals()
    if len(solids) != 1 or not solids[0].isValid():
        raise CadError(f"CAD modeli tek ve geçerli bir katı değil (katı sayısı: {len(solids)}).")
    return cq.Workplane("XY").newObject([solids[0]])


def keyways_from_selection(sres: SelectionResult | None) -> tuple[tuple[Keyway, ...], tuple[str, ...]]:
    """Seçilen federlerden yuvalar; uygun boyu bulunamayan feder için uyarı."""
    keyways, warnings = [], []
    for k in (sres.keys if sres is not None else ()):
        if k.length is None:
            warnings.append(f"{k.spec.name}: uygun feder boyu bulunamadığı için STEP modelinde yuvası yok.")
        else:
            keyways.append(Keyway(k.x, k.size.b, k.length, k.size.t1, k.spec.form))
    return tuple(keyways), tuple(warnings)


def export_step(shape, path: Path) -> None:
    """STEP yazar. Türkçe karakterli yollardan etkilenmemek için geçici klasör üzerinden taşınır."""
    cq = import_cadquery()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_file = Path(tmp) / "shaft.step"
        cq.exporters.export(shape, str(tmp_file))
        if not tmp_file.is_file():
            raise CadError(f"STEP dosyası yazılamadı: {path}")
        shutil.copyfile(tmp_file, path)


def create_step_model(inp: ShaftInput, sres: SelectionResult | None, path: str | Path) -> ModelResult:
    if inp.fatigue is None:
        raise CadError("STEP modeli için 'fatigue.steps' (kademeler) gerekli. 'fatigue' bloğunu ekleyin.")
    cad = inp.cad or CadInput()
    keyways, warnings = keyways_from_selection(sres)
    splines = tuple((s, p) for s, p in step_profiles(inp) if p is not None)
    shape = build_shaft(inp.fatigue.steps, cad.fillets, cad.chamfer, keyways, splines)
    path = Path(path)
    export_step(shape, path)
    volume = shape.val().Volume() * 1e-9
    # 'cad' bloğu yoksa yoğunluk rijitlik hesabınınkidir
    density = inp.stiffness.density if inp.cad is None and inp.stiffness is not None else cad.density
    return ModelResult(path, volume, volume * density, density, warnings)

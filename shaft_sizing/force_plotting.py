"""Kuvvet şeması: elemanlara etkiyen kuvvetler, mile sol uçtan bakış (PNG)."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402

from .elements import angle_text, axial_text, element_names  # noqa: E402
from .models import ElementForces, ElementInput, PointForce, ShaftInput, ShaftResult  # noqa: E402
from .plotting import COLOR_RES, COLOR_Y, COLOR_Z, GRID, TEXT, TEXT_2  # noqa: E402
from .report import element_role, fmt, num  # noqa: E402

MM = 1e3
RADIUS = 1.0                 # bütün elemanlar aynı büyüklükte çizilir
LONGEST, MIN_ARROW = 1.25, 0.35      # en büyük kuvvetin ve okunabilir en kısa okun boyu
INTO, OUT_OF = "⊗", "⊙"      # sağa (bakandan uzağa), sola (bakana doğru)
HEIGHT, NOTE_HEIGHT = 6.3, 0.19      # [inç] şemanın yüksekliği ve alttaki bir not satırı
FREE_NOTES, MAX_NOTES = 3, 20        # yüksekliği artırmadan sığan ve en çok yazılan ek kuvvet


def _point(angle: float, radius: float) -> tuple[float, float]:
    """Yukarıdan başlayıp saat yönünde artan açının şekildeki (yatay, düşey) yeri."""
    return radius * math.sin(angle), radius * math.cos(angle)


def _label(ax, place: tuple[float, float], away: tuple[float, float], text: str) -> None:
    """Yazıyı place noktasının away yönündeki tarafına koyar."""
    ux, uy = away
    ax.annotate(text, place, xytext=(ux * 8, uy * 8), textcoords="offset points", fontsize=9.5, color=TEXT, zorder=7,
                ha="left" if ux > 0.35 else "right" if ux < -0.35 else "center",
                va="bottom" if uy > 0.35 else "top" if uy < -0.35 else "center",
                bbox={"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.75})


def _arrow(ax, start: tuple[float, float], direction: tuple[float, float], length: float,
           color: str) -> tuple[float, float]:
    """direction: (yatay, düşey) birim vektör. Okun ucunu döndürür."""
    end = (start[0] + direction[0] * length, start[1] + direction[1] * length)
    ax.annotate("", end, xytext=start, arrowprops={"arrowstyle": "-|>", "color": color, "lw": 2.4,
                                                   "mutation_scale": 18, "shrinkA": 0, "shrinkB": 0}, zorder=6)
    return end


def _rotation(ax, spin: int) -> None:
    """Milin dönüş yönü: mil çevresinde yay ok."""
    arc = np.array([_point(math.radians(a * spin), 0.3) for a in range(-140, 126, 5)])
    ax.plot(*arc.T, color=TEXT_2, lw=1.4, zorder=4)
    ax.annotate("", _point(math.radians(140 * spin), 0.3), xytext=tuple(arc[-2]),
                arrowprops={"arrowstyle": "-|>", "color": TEXT_2, "lw": 1.4, "mutation_scale": 13, "shrinkA": 0,
                            "shrinkB": 0}, zorder=4)


def _draw_gear(ax, e: ElementInput, mag: ElementForces, f: PointForce, spin: int, scale: float) -> None:
    contact = _point(e.mesh_angle, RADIUS)
    ax.plot(*contact, "o", ms=6, color=TEXT, zorder=8)
    # Ft, spin yönünde teğet; Fr merkeze doğru
    outward = _point(e.mesh_angle, 1.0)
    tangent = (spin * math.cos(e.mesh_angle), -spin * math.sin(e.mesh_angle))
    tip = _arrow(ax, contact, tangent, max(mag.tangential * scale, MIN_ARROW), COLOR_Y)
    _label(ax, tip, tangent, f"Ft = {fmt(mag.tangential, 0)} N")
    length = max(mag.radial * scale, MIN_ARROW)
    _arrow(ax, contact, (-outward[0], -outward[1]), length, COLOR_Z)
    middle = _point(e.mesh_angle, RADIUS - length / 2)      # yazı okun yanında, Ft'nin karşı tarafında
    _label(ax, middle, (-tangent[0], -tangent[1]), f"Fr = {fmt(mag.radial, 0)} N")
    if mag.axial:
        place = _point(e.mesh_angle, RADIUS + 0.2)
        ax.text(*place, INTO if f.fx > 0 else OUT_OF, ha="center", va="center", fontsize=19, color=COLOR_RES, zorder=7)
        sideways = abs(outward[1]) < 0.35       # kavrama yanda: yazı simgenin yanına, Ft'nin karşısına
        _label(ax, _point(e.mesh_angle, RADIUS + 0.3),
               (outward[0], -2.2 * tangent[1]) if sideways else outward,
               f"Fa = {fmt(mag.axial, 0)} N, {axial_text(f.fx)}")


def _draw_pulley(ax, e: ElementInput, f: PointForce, belt: float, scale: float) -> None:
    pull = _point(e.pull_angle, 1.0)
    across = (pull[1], -pull[0])
    for side in (-1, 1):             # kayış kolları
        start = np.array(across) * side * RADIUS
        ax.plot(*np.array([start, start + np.array(pull) * 1.7]).T, color=TEXT_2, lw=1.2, zorder=2)
    tip = _arrow(ax, (0.0, 0.0), pull, max(belt * scale, MIN_ARROW), COLOR_Y)
    _label(ax, tip, pull, f"F = {fmt(belt, 0)} N")


def build_force_figure(inp: ShaftInput, res: ShaftResult):
    """Her eleman için bir daire; kuvvetler tam tork içindir."""
    lines = min(len(inp.extra_loads), MAX_NOTES + 1)
    height = HEIGHT + NOTE_HEIGHT * max(lines - FREE_NOTES, 0)      # daireler küçülmesin
    fig, axes = plt.subplots(1, 2, figsize=(11, height))
    fig.subplots_adjust(left=0.02, right=0.98, top=1 - 0.16 * HEIGHT / height,
                        bottom=(0.07 * HEIGHT + NOTE_HEIGHT * lines) / height, wspace=0.05)
    sizes = [max(m.tangential, m.radial, m.belt) for m in res.element_forces]
    scale = LONGEST / max(*sizes, 1e-12)
    loads = iter(res.forces)
    for i, (ax, name, e, mag) in enumerate(zip(axes, element_names(inp), inp.elements, res.element_forces)):
        role = element_role(inp, i)
        ax.add_patch(Circle((0, 0), RADIUS, facecolor="#f2f2f2", edgecolor=TEXT_2, lw=1.4, zorder=1))
        ax.add_patch(Circle((0, 0), 0.16, facecolor="white", edgecolor=TEXT_2, lw=1.2, zorder=3))
        _rotation(ax, inp.rotation)
        size = ""
        if e.kind == "coupling":
            ax.text(0, -0.65, "yalnız tork iletir", ha="center", va="center", fontsize=9.5, color=TEXT_2, zorder=5)
        elif e.kind == "pulley":
            size = f", Ø{num(e.diameter * MM)} mm"
            f = next(loads)
            _draw_pulley(ax, e, f, mag.belt, scale)
        else:
            size = f", Ø{num(e.pitch_diameter * MM)} mm"
            spin = inp.rotation * (1 if i + 1 == inp.power_input else -1)
            _draw_gear(ax, e, mag, next(loads), spin, scale)
        ax.set_title(f"{name}{size}, x = {num(round(e.x * MM, 6))} mm\n{role}", fontsize=10.5, color=TEXT)
        ax.set_xlim(-2.85, 2.85)
        ax.set_ylim(-2.3, 2.3)
        ax.set_aspect("equal")
        for angle, reach, text in ((0, 2.05, "0° üst"), (90, 2.5, "90° sağ"), (180, 2.05, "180° alt"),
                                   (270, 2.5, "270° sol")):
            ax.plot(*np.array([_point(math.radians(angle), r) for r in (0, reach)]).T, color=GRID, lw=0.8, zorder=0)
            ax.text(*_point(math.radians(angle), reach + 0.13), text, ha="center", va="center", fontsize=8, color=TEXT_2,
                    rotation={90: -90, 270: 90}.get(angle, 0))
        ax.axis("off")
    turning = "saat yönünde" if inp.rotation == 1 else "saat yönünün tersine"
    fig.suptitle(f"Kuvvet şeması  ·  mile sol uçtan bakış, mil {turning} döner", color=TEXT, fontsize=12, x=0.01,
                 y=1 - 0.015 * HEIGHT / height, ha="left")
    notes = [f"{INTO} sağa (bakandan uzağa), {OUT_OF} sola (bakana doğru). Kuvvetler tam tork içindir."]
    extra = list(loads)
    for f in extra[:MAX_NOTES]:
        parts = []
        if f.fy or f.fz:
            parts.append(f"{fmt(math.hypot(f.fy, f.fz), 0)} N, {angle_text(f.fy, f.fz)}")
        if f.fx:
            parts.append(f"eksenel {fmt(abs(f.fx), 0)} N, {axial_text(f.fx)}")
        notes.append(f"Ek kuvvet, {f.label}: x = {num(round(f.x * MM, 6))} mm, {'; '.join(parts)}")
    if len(extra) > MAX_NOTES:
        notes.append(f"… ve {len(extra) - MAX_NOTES} ek kuvvet daha; hepsi raporun girdilerinde yazılıdır.")
    fig.supxlabel("\n".join(notes), fontsize=9, color=TEXT_2, y=0.012 * HEIGHT / height)
    return fig


def plot_forces(inp: ShaftInput, res: ShaftResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = build_force_figure(inp, res)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path

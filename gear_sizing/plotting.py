"""Dişli çiftinin çizimleri (PNG): çiftin enine kesiti, kavrama ayrıntısı, diş dibi kesiti. Noktalar profile.py'den."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Arc, Circle, Patch  # noqa: E402

from shaft_sizing.plotting import COLOR_RES, COLOR_Y, COLOR_Z, TEXT, TEXT_2  # noqa: E402
from shaft_sizing.report import fmt  # noqa: E402

from .formatting import plain  # noqa: E402
from .models import GEAR_NAMES, GearPairInput, GearPairResult  # noqa: E402
from .profile import (  # noqa: E402
    bore_outline,
    contact_points,
    contact_rotation,
    gear_center,
    gear_outline,
    root_section,
)

DPI = 150
EDGES, FACES = (COLOR_Y, COLOR_Z), ("#dce9fa", "#fde6da")        # pinyon, çark
NAMES = tuple(n.capitalize() for n in GEAR_NAMES)
PITCH_LINE, BASE_LINE = (0, (8, 2.5, 1.5, 2.5)), (0, (4, 3))      # yuvarlanma dairesi kesik noktalı, temel daire kesik
SIDE = 1.75                      # [inç] dişlilerin yanındaki yazıların genişliği
POINT_TEXTS = {
    "N1": "pinyonun temel dairesine teğet", "A": "kavramanın başı", "B": "tek çift kavramanın alt sınırı",
    "C": "yuvarlanma noktası", "D": "tek çift kavramanın üst sınırı", "E": "kavramanın sonu",
    "N2": "çarkın temel dairesine teğet"}


def _save(fig, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, facecolor="white")
    plt.close(fig)
    return path


def _bare(ax) -> None:
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)


def _title(fig, text: str) -> None:
    fig.text(0.012, 1 - 0.12 / fig.get_figheight(), text, color=TEXT, fontsize=12, ha="left", va="top")


def _deg(angle: float, digits: int = 3) -> str:
    return f"{fmt(math.degrees(angle), digits)}°"


def _dimension(ax, start: tuple[float, float], end: tuple[float, float]) -> None:
    ax.annotate("", end, xytext=start, arrowprops={"arrowstyle": "<|-|>", "color": TEXT, "lw": 1.0, "mutation_scale": 11,
                                                   "shrinkA": 0, "shrinkB": 0}, zorder=6)


# ------------------------------------------------------------------ dişli çifti

def _gear_text(inp: GearPairInput, r: GearPairResult, i: int) -> str:
    torque = (r.torque, r.torque_wheel)[i] / 1e3
    return "\n".join([f"z = {inp.teeth[i]}", f"x = {fmt(r.x[i], 4)}", f"da = {fmt(r.da[i], 3)} mm", f"dw = {fmt(r.dw[i], 3)} mm",
                      f"n = {fmt(r.speed_rpm[i], 1)} d/dk", f"T = {fmt(torque, 2)} N·m"])


def build_pair_figure(inp: GearPairInput, r: GearPairResult):
    """İki dişlinin bütün çevresi, kavrama konumunda ve ölçekli."""
    tips = [da / 2 for da in r.da]
    tallest = max(tips)
    pad = 0.02 * (tips[0] + r.center_distance + tips[1])
    left, right = -tips[0] - pad, r.center_distance + tips[1] + pad
    bottom, top = -1.2 * tallest, tallest + pad
    width = 11 - 2 * SIDE
    height = width * (top - bottom) / (right - left)
    fig = plt.figure(figsize=(11, height + 0.65))
    ax = fig.add_axes((SIDE / 11, 0.1 / (height + 0.65), width / 11, height / (height + 0.65)))
    _bare(ax)
    ax.set_xlim(left, right)
    ax.set_ylim(bottom, top)

    lines = 0.9 if max(inp.teeth) <= 150 else 0.5
    for i in (0, 1):
        ax.fill(*gear_outline(inp, r, i), facecolor=FACES[i], edgecolor=EDGES[i], lw=lines, zorder=2)
        if (hole := bore_outline(inp, r, i)) is not None:
            ax.fill(*hole, facecolor="white", edgecolor=EDGES[i], lw=0.9, zorder=3)
        center = gear_center(r, i)
        ax.add_patch(Circle(center, r.dw[i] / 2, fill=False, edgecolor=TEXT_2, lw=0.9, ls=PITCH_LINE, zorder=4))
        ax.plot(*center, "+", ms=11, mew=1.1, color=TEXT, zorder=5)
        ax.plot([center[0]] * 2, [0, -1.13 * tallest], color=TEXT_2, lw=0.6, zorder=4)        # ölçünün uzatma çizgisi
        place = {"x": 0.012, "ha": "left"} if i == 0 else {"x": 1 - (SIDE - 0.1) / 11, "ha": "left"}
        middle = (0.1 + height * (0 - bottom) / (top - bottom)) / (height + 0.65)
        fig.text(place["x"], middle + 0.62 / (height + 0.65), NAMES[i], ha=place["ha"], va="bottom", fontsize=11,
                 color=EDGES[i], fontweight="bold")
        fig.text(place["x"], middle + 0.57 / (height + 0.65), _gear_text(inp, r, i), ha=place["ha"], va="top", fontsize=9.5,
                 color=TEXT, linespacing=1.5)
    y = -1.1 * tallest
    _dimension(ax, (0, y), (r.center_distance, y))
    ax.annotate(f"a = {fmt(r.center_distance, 3)} mm", (r.center_distance / 2, y), xytext=(0, -4), textcoords="offset points",
                ha="center", va="top", fontsize=10, color=TEXT)
    helix = f", β = {plain(round(math.degrees(inp.helix_angle), 6))}°" if inp.helix_angle else ""
    _title(fig, f"Dişli çifti (enine kesit)  ·  mn = {plain(r.module)} mm, b = {plain(r.width)} mm{helix}  ·  "
                "kesik noktalı: yuvarlanma daireleri")
    return fig


# ------------------------------------------------------------------ kavrama ayrıntısı

def _spread(values: list[float], gap: float, low: float, high: float) -> list[float]:
    """Artan değerleri, aralarında en az gap kalacak ve [low, high] içinde duracak biçimde ayırır."""
    placed = []
    for value in values:
        placed.append(max(value, placed[-1] + gap if placed else low))
    limit = high
    for k in range(len(placed) - 1, -1, -1):
        placed[k] = min(placed[k], limit)
        limit = placed[k] - gap
    return placed


def build_mesh_figure(inp: GearPairInput, r: GearPairResult):
    """Temas yuvarlanma noktasındayken dişlerin yakından görünüşü ve kavrama doğrusu."""
    points = contact_points(r)
    cx, cy = points["C"]
    pitch = math.pi * r.transverse_module
    half = max(1.7 * pitch, 1.15 * max(abs(points[p][1]) for p in "AE"), 1.3 * r.tooth_height)
    size, title, legend = 6.6, 0.75, 0.62
    fig = plt.figure(figsize=(10.4, size + title + legend))
    total = size + title + legend
    ax = fig.add_axes((0.15 / 10.4, legend / total, size / 10.4, size / total))
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_color(TEXT_2)
        spine.set_linewidth(0.7)
    ax.set_xlim(cx - half, cx + half)
    ax.set_ylim(cy - half, cy + half)

    for i in (0, 1):
        ax.fill(*gear_outline(inp, r, i, contact_rotation(inp, r, i), points=60), facecolor=FACES[i], edgecolor=EDGES[i],
                lw=1.6, zorder=2, alpha=0.95)
        center = gear_center(r, i)
        ax.add_patch(Circle(center, r.dw[i] / 2, fill=False, edgecolor=TEXT_2, lw=1.0, ls=PITCH_LINE, zorder=4))
        ax.add_patch(Circle(center, r.db[i] / 2, fill=False, edgecolor=TEXT_2, lw=1.0, ls=BASE_LINE, zorder=4))

    ax.plot(*zip(points["N1"], points["N2"]), color=COLOR_RES, lw=1.2, zorder=5)
    ax.plot(*zip(points["A"], points["E"]), color=COLOR_RES, lw=3.6, solid_capstyle="butt", zorder=6)
    # αwt: kavrama doğrusunun, C'deki ortak teğetle (düşey) açısı; doğru N2'den ötede ince sürer
    slope = math.tan(r.alpha_wt)
    ax.plot([cx, cx], [cy, cy + half], color=TEXT, lw=0.8, zorder=5)
    ax.plot([cx, cx + half * slope], [cy, cy + half], color=TEXT, lw=0.6, zorder=4)
    radius = 0.93 * half
    ax.add_patch(Arc((cx, cy), 2 * radius, 2 * radius, theta1=90 - math.degrees(r.alpha_wt), theta2=90, color=TEXT, lw=1.0,
                     zorder=6))
    ax.annotate(f"αwt = {_deg(r.alpha_wt)}", (cx + half * slope / 2, cy + half), xytext=(0, 4), textcoords="offset points",
                ha="center", va="bottom", fontsize=10, color=TEXT, annotation_clip=False)

    shown = sorted((name for name, (x, y) in points.items() if abs(x - cx) < 0.98 * half and abs(y - cy) < 0.98 * half),
                   key=lambda name: points[name][1])
    heights = _spread([(points[n][1] - cy + half) / (2 * half) for n in shown], 0.065, 0.12, 0.95)
    for name, height in zip(shown, heights):
        x, y = points[name]
        ax.plot(x, y, "o", ms=6.5, color=COLOR_RES if name != "C" else TEXT, mec="white", mew=1.2, zorder=8)
        ax.annotate(name, (x, y), xytext=(1.05, height), textcoords="axes fraction", fontsize=11, fontweight="bold",
                    color=TEXT, va="center", ha="left", annotation_clip=False, zorder=7,
                    arrowprops={"arrowstyle": "-", "color": TEXT_2, "lw": 0.7, "shrinkA": 3, "shrinkB": 4})
        ax.text(1.105, height, POINT_TEXTS[name], transform=ax.transAxes, fontsize=9.5, color=TEXT, va="center", ha="left")
    ax.text(1.05, 0.03, f"εα = {fmt(r.eps_alpha, 3)}", transform=ax.transAxes, fontsize=10, color=TEXT, va="center", ha="left")

    handles = [*(Patch(facecolor=FACES[i], edgecolor=EDGES[i], label=NAMES[i]) for i in (0, 1)),
               plt.Line2D([], [], color=TEXT_2, lw=1.0, ls=PITCH_LINE, label="yuvarlanma daireleri"),
               plt.Line2D([], [], color=TEXT_2, lw=1.0, ls=BASE_LINE, label="temel daireler"),
               plt.Line2D([], [], color=COLOR_RES, lw=1.2, label="kavrama doğrusu N1N2"),
               plt.Line2D([], [], color=COLOR_RES, lw=3.6, label="kavrama bölgesi A–E")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.008, 0.012), ncols=6, frameon=False, fontsize=9,
               labelcolor=TEXT, columnspacing=1.6, handlelength=2.6)
    _title(fig, "Kavrama ayrıntısı (enine kesit)  ·  dişler yuvarlanma noktası C'de değiyor")
    return fig


# ------------------------------------------------------------------ diş dibi kesiti

def _draw_root(ax, inp: GearPairInput, r: GearPairResult, i: int, limits: tuple[float, float]) -> None:
    """limits: kritik kesitten ölçülen (alt, üst) çizim sınırı; iki dişte aynı ölçek."""
    s, low = root_section(inp, r, i), limits[0]
    x, y = s.x, s.y - s.section                      # kritik kesit y = 0'da
    corner, force = (s.corner[0], s.corner[1] - s.section), s.force - s.section
    tip = float(y.max())
    base = float(y.min()) - 0.35                     # gövdeden gösterilen parçanın altı
    ax.fill(np.concatenate([x, [x[-1], x[0]]]), np.concatenate([y, [base, base]]), facecolor=FACES[i], edgecolor="none",
            zorder=1)
    ax.plot(x, y, color=EDGES[i], lw=1.8, zorder=3)
    ax.plot([0, 0], [base, tip + 1.0], color=TEXT_2, lw=0.8, ls=PITCH_LINE, zorder=2)

    # 30° teğetler: kritik kesitin uçlarından geçer, diş ekseninde buluşur ve başın üstüne kadar uzatılır
    reach = tip + 0.9
    for side in (-1, 1):
        ax.plot([side * (s.half_width + 0.12 * math.tan(math.pi / 6)), side * (s.half_width - reach * math.tan(math.pi / 6))],
                [-0.12, reach], color=TEXT, lw=0.9, zorder=4)
        ax.plot(side * s.half_width, 0, "o", ms=5, color=TEXT, zorder=6)
    apex = s.half_width * math.sqrt(3)
    if reach - apex > 0.3:
        ax.add_patch(Arc((0, apex), *[2 * (reach - apex - 0.1)] * 2, theta1=90, theta2=120, color=TEXT, lw=0.9, zorder=4))
    end = s.half_width - reach * math.tan(math.pi / 6)           # sağdaki teğetin üst ucu (eksenin solunda)
    ax.annotate("30°", (min(end, 0), reach), xytext=(-3, 2), textcoords="offset points", ha="right", va="bottom", fontsize=9.5,
                color=TEXT)

    # Kritik kesit ve ölçüsü
    ax.plot([-s.half_width, s.half_width], [0, 0], color=COLOR_RES, lw=2.6, zorder=5)
    below = base - 0.32
    for side in (-1, 1):
        ax.plot([side * s.half_width] * 2, [0, below - 0.08], color=TEXT_2, lw=0.6, zorder=2)
    _dimension(ax, (-s.half_width, below), (s.half_width, below))
    ax.annotate(f"sFn = {fmt(2 * s.half_width, 3)}", (0, below), xytext=(0, -4), textcoords="offset points", ha="center",
                va="top", fontsize=9.5, color=TEXT)

    # Moment kolu, dişin solunda
    side = -max(1.75, s.half_width + 0.75)
    for height in (0, force):
        ax.plot([side - 0.08, 0], [height] * 2, color=TEXT_2, lw=0.6, zorder=2)
    _dimension(ax, (side, 0), (side, force))
    ax.annotate(f"hFa = {fmt(force, 3)}", (side, force / 2), xytext=(-5, 0), textcoords="offset points", ha="right",
                va="center", fontsize=9.5, color=TEXT)

    # Başın köşesine gelen kuvvet: doğrusu diş eksenini kuvvet yüksekliğinde keser, yatayla açısı αF
    cos, sin = math.cos(s.load_angle), math.sin(s.load_angle)
    length = 1.45
    tail = (corner[0] + length * cos, corner[1] + length * sin)
    ax.annotate("", corner, xytext=tail, arrowprops={"arrowstyle": "-|>", "color": COLOR_Z, "lw": 2.4, "mutation_scale": 17,
                                                     "shrinkA": 0, "shrinkB": 0}, zorder=7)
    ax.plot([corner[0], 0], [corner[1], force], color=COLOR_Z, lw=1.0, ls=BASE_LINE, zorder=6)
    ax.plot(0, force, "o", ms=4.5, color=COLOR_Z, zorder=7)
    ax.annotate("Fn", tail, xytext=(3, 3), textcoords="offset points", ha="left", va="bottom", fontsize=10, color=TEXT)
    ax.plot([corner[0], corner[0] + 1.25], [corner[1]] * 2, color=TEXT_2, lw=0.7, zorder=4)
    ax.add_patch(Arc(corner, 2, 2, theta1=0, theta2=math.degrees(s.load_angle), color=TEXT, lw=0.9, zorder=4))
    ax.annotate(f"αF = {_deg(s.load_angle, 2)}", (corner[0] + 0.62, corner[1]), xytext=(0, -5), textcoords="offset points",
                ha="left", va="top", fontsize=9.5, color=TEXT)

    ax.set_xlim(-3.15, 3.15)
    ax.set_ylim(low, limits[1])
    ax.text(0.5, 1.075, f"{NAMES[i]}  ·  zn = {fmt(r.virtual_teeth[i], 3)}, x = {fmt(r.x[i], 3)}", transform=ax.transAxes,
            ha="center", va="bottom", fontsize=11, color=EDGES[i], fontweight="bold")
    ax.text(0.5, 1.02, f"YFa = {fmt(r.y_fa[i], 3)}    YSa = {fmt(r.y_sa[i], 3)}    σF = {fmt(r.sigma_f[i], 1)} MPa    "
                       f"SF = {fmt(r.s_f[i], 3)}", transform=ax.transAxes, ha="center", va="bottom", fontsize=10, color=TEXT)


def build_root_figure(inp: GearPairInput, r: GearPairResult):
    """İki dişlinin dişi yan yana, normal kesitte."""
    sections = [root_section(inp, r, i) for i in (0, 1)]
    low = min(float(s.y.min()) - s.section for s in sections) - 1.05
    high = max(max(float(s.y.max()) - s.section + 1.25, s.corner[1] - s.section + 1.45 * math.sin(s.load_angle) + 0.35)
               for s in sections)
    width = 5.5
    height = width * (high - low) / 6.3
    total = height + 1.25
    fig = plt.figure(figsize=(2 * width, total))
    for i in (0, 1):
        ax = fig.add_axes((0.5 * i, 0.1 / total, 0.5, height / total))
        _bare(ax)
        _draw_root(ax, inp, r, i, (low, high))
    _title(fig, "Diş dibi kesiti (normal kesit, 30° teğet)  ·  uzunluklar mn'in katı, kuvvet diş başında")
    return fig


def plot_pair(inp: GearPairInput, r: GearPairResult, path: str | Path) -> Path:
    return _save(build_pair_figure(inp, r), path)


def plot_mesh(inp: GearPairInput, r: GearPairResult, path: str | Path) -> Path:
    return _save(build_mesh_figure(inp, r), path)


def plot_root(inp: GearPairInput, r: GearPairResult, path: str | Path) -> Path:
    return _save(build_root_figure(inp, r), path)

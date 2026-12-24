"""5. aşama çizimi: abartılı şekil değişimi, sehim ve eğim eğrileri (PNG)."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .models import ShaftInput  # noqa: E402
from .plotting import COLOR_Y, TEXT, TEXT_2, _style  # noqa: E402
from .report import fmt  # noqa: E402
from .stiffness import StiffnessResult, element_curves, evaluate, tr_int  # noqa: E402

MM, UM = 1e3, 1e6
FILL = "#cce3fd"


def exaggeration(y_max: float, d_max: float) -> int:
    """En büyük sehmi mil çapı mertebesinde gösteren 1, 2 ya da 5 × 10ⁿ oranı."""
    if y_max <= 0:
        return 1
    target = d_max / y_max
    if target <= 1:
        return 1
    base = 10 ** math.floor(math.log10(target))
    return int(max(k * base for k in (1, 2, 5) if k * base <= target))


def shape_curves(r: StiffnessResult, per_element: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Eleman içleri dahil x, y(x) ve θ(x) eğrileri."""
    xs, ys, ts = [r.beam.x[:1]], [r.y[:1]], [r.slope[:1]]
    u = np.arange(1, per_element + 1) / per_element
    for i, (a, b) in enumerate(zip(r.beam.x, r.beam.x[1:])):
        curve_y, curve_t = element_curves(r.beam, r.y, r.slope, i)
        xs.append(a + u * (b - a))
        ys.append(evaluate(curve_y, u))
        ts.append(evaluate(curve_t, u))
    return np.concatenate(xs), np.concatenate(ys), np.concatenate(ts)


def build_deflection_figure(inp: ShaftInput, r: StiffnessResult):
    steps = inp.fatigue.steps
    x, y, theta = shape_curves(r)
    d_max = max(s.diameter for s in steps)
    scale = exaggeration(abs(r.y_max.value), d_max)
    marks = [("Yatak A", inp.bearing_a_x), ("Dişli", inp.gear.x), ("Yatak B", inp.bearing_b_x),
             ("Kaplin", inp.coupling.x)]

    fig, (ax_s, ax_y, ax_t) = plt.subplots(3, 1, figsize=(10, 9.6), sharex=True, constrained_layout=True,
                                           height_ratios=[1.25, 1, 0.8])
    for ax in (ax_s, ax_y, ax_t):
        _style(ax)
        for _, xm in marks:
            ax.axvline(xm * MM, color=TEXT_2, lw=0.8, ls=":", zorder=0)

    # Şekil değişimi: mil kesitleri abartılmış sehim kadar kaydırılır
    for s in steps:
        ax_s.plot(np.array([s.start, s.end, s.end, s.start, s.start]) * MM,
                  np.array([-1, -1, 1, 1, -1]) * s.diameter * MM / 2, color=TEXT_2, lw=0.8, ls="--", zorder=2)
        inside = (x >= s.start - 1e-12) & (x <= s.end + 1e-12)
        xs, ys = x[inside] * MM, y[inside] * scale * MM
        half = s.diameter * MM / 2
        ax_s.fill_between(xs, ys - half, ys + half, color=FILL, zorder=1)
        ax_s.plot(np.r_[xs, xs[::-1], xs[0]], np.r_[ys - half, (ys + half)[::-1], ys[0] - half],
                  color=COLOR_Y, lw=1.4, zorder=3)
    for name in ("Yatak A", "Yatak B"):
        xb = dict(marks)[name]
        d = next(s.diameter for s in steps if s.start - 1e-9 <= xb <= s.end + 1e-9)
        ax_s.plot([xb * MM], [d * MM / 2 + 3], marker="^", ms=11, color=TEXT_2, zorder=4)
    gear_x, reach = inp.gear.x * MM, d_max * MM / 2
    ax_s.annotate("", (gear_x, -reach - 1), xytext=(gear_x, -reach - 17),
                  arrowprops={"arrowstyle": "-|>", "color": TEXT, "lw": 1.5}, zorder=5)
    ax_s.annotate(f"F = {fmt(r.load, 0)} N", (gear_x, -reach - 12), xytext=(8, 0), textcoords="offset points",
                  va="center", fontsize=9, color=TEXT)
    low, high = min((y * scale).min() * MM - reach - 4, -reach - 20), max((y * scale).max() * MM, 0) + reach + 8
    ax_s.set_ylim(high, low)         # artı (yük yönü) aşağı
    ax_s.set_ylabel("Yarıçap yönü [mm]")
    ax_s.set_title(f"Şekil değişimi: sehim {scale} kat abartılı (kesikli: yüksüz mil)", loc="left",
                   fontsize=11, pad=22)
    top = ax_s.secondary_xaxis("top")
    top.set_xticks([m[1] * MM for m in marks], [m[0] for m in marks])
    top.tick_params(colors=TEXT_2, labelsize=9, length=0)
    top.spines["top"].set_visible(False)

    ax_y.plot(x * MM, y * UM, color=COLOR_Y, lw=2)
    ax_y.set_ylabel("Sehim y [µm]")
    ax_y.set_title("Sehim eğrisi (artı: yük yönü, aşağı)", loc="left", fontsize=11)
    ax_y.margins(y=0.22)
    ax_y.invert_yaxis()
    shown = [r.y_span] + [p for p in (r.y_left, r.y_right) if abs(p.value) > 0.05 * abs(r.y_max.value)]
    middle = (x[0] + x[-1]) / 2
    for p in shown:
        ax_y.plot([p.x * MM], [p.value * UM], "o", ms=7, color=COLOR_Y, mec="white", mew=1.8, zorder=5)
        offset = (p.x - middle) / (x[-1] - x[0])        # kenardaki etiket içe doğru yazılır
        side = "right" if offset > 0.3 else "left" if offset < -0.3 else "center"
        ax_y.annotate(f"{fmt(p.value * UM)} µm, x = {fmt(p.x * MM, 1)} mm".replace("-", "−"), (p.x * MM, p.value * UM),
                      xytext=({"right": -10, "left": 4, "center": 0}[side],
                              0 if side == "right" else (-13 if p.value > 0 else 13)),
                      textcoords="offset points", ha=side, va="center", fontsize=9, color=TEXT)

    ax_t.plot(x * MM, theta * 1e3, color=COLOR_Y, lw=2)
    ax_t.set_ylabel("Eğim θ [10⁻³ rad]")
    ax_t.set_title("Eğim eğrisi", loc="left", fontsize=11)
    ax_t.set_xlabel("Mil ekseni x [mm]", color=TEXT)
    ax_t.margins(y=0.2)
    for ax in (ax_y, ax_t):
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:g}".replace(".", ",").replace("-", "−"))
    fig.suptitle(f"Rijitlik  ·  en büyük sehim {fmt(abs(r.y_max.value) * UM)} µm  ·  "
                 f"n_kr = {tr_int(r.critical[0].speed)} d/dk", color=TEXT, fontsize=12, x=0.01, ha="left")
    return fig, scale


def plot_deflection(inp: ShaftInput, r: StiffnessResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, _ = build_deflection_figure(inp, r)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path

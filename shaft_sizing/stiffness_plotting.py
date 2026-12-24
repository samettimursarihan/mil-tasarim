"""5. aşama çizimi: abartılı şekil değişimi, sehim ve eğim eğrileri (PNG)."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .elements import angle_text  # noqa: E402
from .models import ShaftInput, ShaftResult  # noqa: E402
from .plotting import COLOR_RES, COLOR_Y, COLOR_Z, TEXT, TEXT_2, _style, position_marks  # noqa: E402
from .report import case_note, fmt  # noqa: E402
from .stiffness import CaseBending, StiffnessResult, element_curves, evaluate, tr_int  # noqa: E402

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


def plane_curves(case: CaseBending, part: tuple[np.ndarray, np.ndarray],
                 per_element: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bir düzlemin, eleman içleri dahil, x, y(x) ve θ(x) eğrileri."""
    beam, (y, slope) = case.beam, part
    xs, ys, ts = [beam.x[:1]], [y[:1]], [slope[:1]]
    u = np.arange(1, per_element + 1) / per_element
    for i, (a, b) in enumerate(zip(beam.x, beam.x[1:])):
        curve_y, curve_t = element_curves(beam, y, slope, i)
        xs.append(a + u * (b - a))
        ys.append(evaluate(curve_y, u))
        ts.append(evaluate(curve_t, u))
    return np.concatenate(xs), np.concatenate(ys), np.concatenate(ts)


def shape_direction(r: StiffnessResult) -> tuple[float, float] | None:
    """Şekil değişimi panelinin yönü (y, z): iki düzlemde en büyük sehmin yönü, tek düzlemde artı yön."""
    case = r.case(r.y_max.ratio)
    if not r.two_planes:
        return case.direction
    dy, dz = case.deflection_at(r.y_max.x)
    size = math.hypot(dy, dz)
    return (dy / size, dz / size) if size else (1.0, 0.0)


def build_deflection_figure(inp: ShaftInput, r: StiffnessResult, res: ShaftResult | None = None):
    """res: temel düzen dışında kuvvet oklarını çizmek için 1. aşama sonucu."""
    steps = inp.fatigue.steps
    case = r.case(r.y_max.ratio)
    curves = [plane_curves(case, part) for part in case.parts]
    x, y, theta = curves[0]
    direction, two = shape_direction(r), r.two_planes
    if two:
        y = direction[0] * curves[0][1] + direction[1] * curves[1][1]
    d_max = max(s.diameter for s in steps)
    scale = exaggeration(abs(r.y_max.value), d_max)
    marks = position_marks(inp)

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
        ax_s.plot([xb * MM], [(-1 if two else 1) * (d * MM / 2 + 3)], marker="^", ms=11, color=TEXT_2, zorder=4)
    reach = d_max * MM / 2
    if inp.basic:
        arrows = [(inp.gear.x * MM, r.load)]
    else:                            # kuvvetlerin panel yönündeki bileşenleri
        forces = next((c.forces for c in res.cases if c.ratio == case.ratio), ()) if res is not None else ()
        at_x: dict[float, float] = {}
        for f in forces:             # aynı yerdeki kuvvetler toplanır
            at_x[f.x * MM] = at_x.get(f.x * MM, 0.0) + f.fy * direction[0] + f.fz * direction[1]
        largest = max(map(abs, at_x.values()), default=0.0)
        arrows = [(xf, v) for xf, v in at_x.items() if abs(v) > 1e-6 * largest]
    for xf, value in arrows:         # ok, etkidiği taraftan mile doğru
        side = -1 if value > 0 else 1
        ax_s.annotate("", (xf, side * (reach + 1)), xytext=(xf, side * (reach + 17)),
                      arrowprops={"arrowstyle": "-|>", "color": TEXT, "lw": 1.5}, zorder=5)
        ax_s.annotate(f"F = {fmt(abs(value), 0)} N", (xf, side * (reach + 12)), xytext=(8, 0),
                      textcoords="offset points", va="center", fontsize=9, color=TEXT)
    low, high = min((y * scale).min() * MM - reach - 4, -reach - 20), max((y * scale).max() * MM, 0) + reach + 8
    if any(value < 0 for _, value in arrows):
        high = max(high, reach + 20)
    if two:
        ax_s.set_ylim(low, high)
    else:
        ax_s.set_ylim(high, low)     # artı (yük yönü) aşağı
    ax_s.set_ylabel("Yarıçap yönü [mm]")
    view = "kesikli: yüksüz mil" if inp.basic else \
        f"{angle_text(*direction)} yönündeki izdüşüm{case_note(case.ratio)}; kesikli: yüksüz mil"
    ax_s.set_title(f"Şekil değişimi: sehim {scale} kat abartılı ({view})", loc="left",
                   fontsize=11, pad=22)
    top = ax_s.secondary_xaxis("top")
    top.set_xticks([m[1] * MM for m in marks], [m[0] for m in marks])
    top.tick_params(colors=TEXT_2, labelsize=9, length=0)
    top.spines["top"].set_visible(False)

    peak_color = COLOR_Y
    if two:
        peak_color = COLOR_RES
        for ax, k, factor in ((ax_y, 1, UM), (ax_t, 2, 1e3)):
            for curve, color, label in zip(curves, (COLOR_Y, COLOR_Z), ("düşey", "yatay")):
                ax.plot(x * MM, curve[k] * factor, color=color, lw=1.8, label=label)
            ax.plot(x * MM, np.hypot(curves[0][k], curves[1][k]) * factor, color=COLOR_RES, lw=2.4, label="bileşke")
            ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, loc="lower right", ncols=3, borderaxespad=0,
                      bbox_to_anchor=(1, 1.01))
        ax_y.set_ylabel("Sehim δ [µm]")
        ax_y.set_title(f"Sehim eğrileri (artı: yukarı ve sağa){case_note(case.ratio)}", loc="left", fontsize=11)
    else:
        ax_y.plot(x * MM, y * UM, color=COLOR_Y, lw=2)
        ax_y.set_ylabel("Sehim y [µm]")
        towards = "yük yönü, aşağı" if inp.basic else f"{angle_text(*direction)}{case_note(case.ratio)}"
        ax_y.set_title(f"Sehim eğrisi (artı: {towards})", loc="left", fontsize=11)
    ax_y.margins(y=0.22)
    if not two:
        ax_y.invert_yaxis()
    shown = [case.y_span] + [p for p in (case.y_left, case.y_right) if abs(p.value) > 0.05 * abs(r.y_max.value)]
    middle = (x[0] + x[-1]) / 2
    for p in shown:
        ax_y.plot([p.x * MM], [p.value * UM], "o", ms=7, color=peak_color, mec="white", mew=1.8, zorder=5)
        offset = (p.x - middle) / (x[-1] - x[0])        # kenardaki etiket içe doğru yazılır
        side = "right" if offset > 0.3 else "left" if offset < -0.3 else "center"
        ax_y.annotate(f"{fmt(p.value * UM)} µm, x = {fmt(p.x * MM, 1)} mm".replace("-", "−"), (p.x * MM, p.value * UM),
                      xytext=({"right": -10, "left": 4, "center": 0}[side],
                              0 if side == "right" and not two else (-13 if (p.value > 0) != two else 13)),
                      textcoords="offset points", ha=side, va="center", fontsize=9, color=TEXT,
                      bbox={"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.75} if two else None)

    if not two:
        ax_t.plot(x * MM, theta * 1e3, color=COLOR_Y, lw=2)
    ax_t.set_ylabel("Eğim θ [10⁻³ rad]")
    ax_t.set_title(f"Eğim eğrileri{case_note(case.ratio)}" if two else "Eğim eğrisi", loc="left", fontsize=11)
    ax_t.set_xlabel("Mil ekseni x [mm]", color=TEXT)
    ax_t.margins(y=0.2)
    fig.suptitle(f"Rijitlik  ·  en büyük sehim {fmt(abs(r.y_max.value) * UM)} µm  ·  "
                 f"n_kr = {tr_int(r.critical[0].speed)} d/dk", color=TEXT, fontsize=12, x=0.01, ha="left")
    return fig, scale


def plot_deflection(inp: ShaftInput, r: StiffnessResult, path: str | Path, res: ShaftResult | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, _ = build_deflection_figure(inp, r, res)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path

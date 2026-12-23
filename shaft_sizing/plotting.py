"""Kesme, moment ve tork diyagramlarını PNG olarak çizer."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .models import ShaftInput, ShaftResult  # noqa: E402

MM = 1e3

# Doğrulanmış kategorik palet (açık zemin), sabit sıra.
COLOR_Y = "#257de0"      # düşey düzlem
COLOR_Z = "#f47230"      # yatay düzlem
COLOR_RES = "#00b894"    # bileşke
COLOR_T = "#257de0"      # tork (tek seri)
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"


def _style(ax) -> None:
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.axhline(0, color=TEXT_2, linewidth=0.8)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(TEXT_2)
    ax.tick_params(colors=TEXT_2, labelsize=9)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)


def plot_diagrams(inp: ShaftInput, res: ShaftResult, path: str | Path) -> Path:
    """Diyagramları tek PNG dosyasına kaydeder ve dosya yolunu döndürür."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    d = res.distributions
    x = d.x * MM

    fig, axes = plt.subplots(3, 1, figsize=(10, 10), sharex=True, constrained_layout=True)
    ax_v, ax_m, ax_t = axes

    lw = 1.8
    ax_v.plot(x, d.shear_y, color=COLOR_Y, lw=lw, label="V_y (düşey düzlem)")
    ax_v.plot(x, d.shear_z, color=COLOR_Z, lw=lw, label="V_z (yatay düzlem)")
    ax_v.set_ylabel("Kesme kuvveti [N]")
    ax_v.set_title("Kesme kuvveti diyagramı", loc="left", fontsize=11)

    ax_m.plot(x, d.moment_y, color=COLOR_Y, lw=lw, label="M_y (düşey düzlem)")
    ax_m.plot(x, d.moment_z, color=COLOR_Z, lw=lw, label="M_z (yatay düzlem)")
    ax_m.plot(x, d.moment_resultant, color=COLOR_RES, lw=lw + 0.6, label="M bileşke")
    ax_m.set_ylabel("Eğilme momenti [N·m]")
    ax_m.set_title("Eğilme momenti diyagramı", loc="left", fontsize=11)
    xm = res.max_moment_x * MM
    ax_m.plot([xm], [res.max_moment], "o", ms=7, color=COLOR_RES, mec="white", mew=2, zorder=5)
    ax_m.annotate(f"M_max = {res.max_moment:.2f} N·m".replace(".", ","), (xm, res.max_moment),
                  xytext=(8, 6), textcoords="offset points", fontsize=9, color=TEXT)

    ax_t.plot(x, d.torque, color=COLOR_T, lw=lw)
    ax_t.set_ylabel("İç tork [N·m]")
    ax_t.set_title("Tork diyagramı", loc="left", fontsize=11)
    ax_t.set_xlabel("Mil ekseni x [mm]", color=TEXT)

    # Eleman konumları
    marks = [
        (inp.bearing_a_x * MM, "Yatak A"),
        (inp.bearing_b_x * MM, "Yatak B"),
        (inp.gear.x * MM, "Dişli"),
        (inp.coupling.x * MM, "Kaplin"),
    ]
    c = res.critical
    for ax in axes:
        _style(ax)
        for xm_, _ in marks:
            ax.axvline(xm_, color=TEXT_2, lw=0.8, ls=":", zorder=0)
        ax.axvline(c.x * MM, color=TEXT, lw=1.0, ls="--", zorder=1)
    top = ax_v.secondary_xaxis("top")
    top.set_xticks([m[0] for m in marks], [m[1] for m in marks])
    top.tick_params(colors=TEXT_2, labelsize=9, length=0)
    top.spines["top"].set_visible(False)
    ax_v.set_title("Kesme kuvveti diyagramı", loc="left", fontsize=11, pad=22)
    side = {-1: "⁻", 1: "⁺"}.get(c.side, "")
    ax_t.annotate(f"Kritik kesit x = {c.x * MM:.1f}{side} mm".replace(".", ","),
                  (c.x * MM, 0.5), xycoords=("data", "axes fraction"),
                  xytext=(6, 0), textcoords="offset points", va="top", fontsize=9, color=TEXT)

    for ax in (ax_v, ax_m):
        ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, loc="best")

    fig.suptitle(f"Mil diyagramları  ·  d_min = {res.min_diameter * MM:.2f} mm".replace(".", ","),
                 color=TEXT, fontsize=12, x=0.01, ha="left")
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path

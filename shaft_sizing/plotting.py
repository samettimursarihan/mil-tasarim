"""Kesme, moment ve tork diyagramlarını PNG olarak çizer."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.transforms import ScaledTranslation  # noqa: E402

from .elements import element_names  # noqa: E402
from .models import ShaftInput, ShaftResult  # noqa: E402

MM = 1e3
plt.rcParams["text.parse_math"] = False      # adlardaki $ işareti formül başlangıcı sayılmasın

# Doğrulanmış kategorik palet (açık zemin), sabit sıra.
COLOR_Y = "#257de0"      # düşey düzlem
COLOR_Z = "#f47230"      # yatay düzlem
COLOR_RES = "#00b894"    # bileşke
COLOR_T = "#257de0"      # tork (tek seri)
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"


def tick_text(value: float, _pos=None) -> str:
    """Eksen sayısı: ondalık virgül, gerçek eksi işareti."""
    return f"{value:.10g}".replace(".", ",").replace("-", "−")


def _style(ax) -> None:
    ax.xaxis.set_major_formatter(tick_text)
    ax.yaxis.set_major_formatter(tick_text)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.axhline(0, color=TEXT_2, linewidth=0.8)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(TEXT_2)
    ax.tick_params(colors=TEXT_2, labelsize=9)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)


def position_marks(inp: ShaftInput) -> list[tuple[str, float]]:
    """Grafiklerin üstüne yazılan (ad, x) konumları. Elemanla aynı yerdeki ek kuvvetin adı ayrıca yazılmaz."""
    marks = [("Yatak A", inp.bearing_a_x), ("Yatak B", inp.bearing_b_x),
             *((name, e.x) for name, e in zip(element_names(inp), inp.elements))]
    for load in inp.extra_loads:
        if all(abs(load.x - x) > 1e-9 for _, x in marks):
            marks.append((load.name if len(load.name) <= 16 else load.name[:15] + "…", load.x))
    return marks


def label_rows(boxes: list, gap: float = 3.0) -> list[int]:
    """Yazıların satırları (0: eksene en yakın): verilen sırayla, öncekilerle yatayda kesişmeyen ilk satır."""
    rows, taken = [], []
    for box in boxes:
        row = next((r for r, others in enumerate(taken)
                    if all(box.x0 >= o.x1 + gap or box.x1 <= o.x0 - gap for o in others)), len(taken))
        if row == len(taken):
            taken.append([])
        taken[row].append(box)
        rows.append(row)
    return rows


def write_marks(ax, marks: list[tuple[str, float]]):
    """Konum adlarını eksenin üstüne yazar; marks: (ad, x [mm])."""
    top = ax.secondary_xaxis("top")
    top.set_xticks([x for _, x in marks], [name for name, _ in marks])
    top.tick_params(colors=TEXT_2, labelsize=9, length=0)
    top.spines["top"].set_visible(False)
    return top


def separate_marks(fig, top) -> float:
    """Üst üste binen konum adlarını üst satırlara alır; adların kapladığı fazladan yüksekliği [punto] döndürür."""
    fig.canvas.draw()                # yerler ancak çizimden sonra bellidir
    ticks = top.xaxis.get_major_ticks()
    boxes = [tick.label2.get_window_extent() for tick in ticks]
    rows = label_rows(boxes)
    if not any(rows):
        return 0.0
    line = max(b.height for b in boxes) * 72 / fig.dpi + 1.5
    for tick, row in zip(ticks, rows):
        tick.set_pad(tick.get_pad() + row * line)
    return max(rows) * line


def ratio_label(ratio: float) -> str:
    return f"r = {ratio:g}".replace(".", ",").replace("-", "−")


def plot_diagrams(inp: ShaftInput, res: ShaftResult, path: str | Path) -> Path:
    """Diyagramları tek PNG dosyasına kaydeder ve dosya yolunu döndürür."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = build_diagram_figure(inp, res)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path


def build_diagram_figure(inp: ShaftInput, res: ShaftResult):
    """V, M ve T (varsa N) diyagramları tam tork için; öbür yük durumlarının bileşke momenti kesikli."""
    d = res.distributions
    x = d.x * MM

    rows = 4 if res.has_axial else 3
    fig, axes = plt.subplots(rows, 1, figsize=(10, 10 if rows == 3 else 12.5), sharex=True, constrained_layout=True)
    ax_v, ax_m, ax_t = axes[:3]

    lw = 1.8
    vertical, horizontal = ("(düşey düzlem)", "(yatay düzlem)") if inp.basic else ("(düşey)", "(yatay)")
    ax_v.plot(x, d.shear_y, color=COLOR_Y, lw=lw, label=f"V_y {vertical}")
    ax_v.plot(x, d.shear_z, color=COLOR_Z, lw=lw, label=f"V_z {horizontal}")
    ax_v.set_ylabel("Kesme kuvveti [N]")
    ax_v.set_title("Kesme kuvveti diyagramı", loc="left", fontsize=11)

    ax_m.plot(x, d.moment_y, color=COLOR_Y, lw=lw, label=f"M_y {vertical}")
    ax_m.plot(x, d.moment_z, color=COLOR_Z, lw=lw, label=f"M_z {horizontal}")
    ax_m.plot(x, d.moment_resultant, color=COLOR_RES, lw=lw + 0.6, label="M bileşke")
    if not inp.basic:
        for case, style in zip(res.cases[1:], ("--", ":")):
            ax_m.plot(x, case.distributions.moment_resultant, color=COLOR_RES, lw=lw, ls=style,
                      label=f"M bileşke, {ratio_label(case.ratio)}")
    if not inp.basic or inp.splines:
        ax_m.margins(y=0.13)         # M_max yazısı eksenin içinde kalsın, açıklama satırına değmesin
    ax_m.set_ylabel("Eğilme momenti [N·m]")
    ax_m.set_title("Eğilme momenti diyagramı", loc="left", fontsize=11)
    xm = res.max_moment_x * MM
    ax_m.plot([xm], [res.max_moment], "o", ms=7, color=COLOR_RES, mec="white", mew=2, zorder=5)
    ax_m.annotate(f"M_max = {res.max_moment:.2f} N·m".replace(".", ","), (xm, res.max_moment),
                  xytext=(8, 6), textcoords="offset points", fontsize=9, color=TEXT)

    ax_t.plot(x, d.torque, color=COLOR_T, lw=lw)
    ax_t.set_ylabel("İç tork [N·m]")
    ax_t.set_title("Tork diyagramı", loc="left", fontsize=11)
    if res.has_axial:
        axes[3].plot(x, d.axial, color=COLOR_T, lw=lw)
        axes[3].set_ylabel("Eksenel kuvvet [N]")
        axes[3].set_title("Eksenel kuvvet diyagramı (çekme artı)", loc="left", fontsize=11)
    axes[-1].set_xlabel("Mil ekseni x [mm]", color=TEXT)

    # Eleman konumları
    marks = [(x * MM, name) for name, x in position_marks(inp)]
    c = res.critical
    for ax in axes:
        _style(ax)
        for xm_, _ in marks:
            ax.axvline(xm_, color=TEXT_2, lw=0.8, ls=":", zorder=0)
        ax.axvline(c.x * MM, color=TEXT, lw=1.0, ls="--", zorder=1)
    top = write_marks(ax_v, [(name, x) for x, name in marks])
    ax_v.set_title("Kesme kuvveti diyagramı", loc="left", fontsize=11, pad=22)
    side = {-1: "⁻", 1: "⁺"}.get(c.side, "")
    ax_t.annotate(f"Kritik kesit x = {c.x * MM:.1f}{side} mm".replace(".", ","),
                  (c.x * MM, 0.5), xycoords=("data", "axes fraction"),
                  xytext=(6, 0), textcoords="offset points", va="top", fontsize=9, color=TEXT)

    for ax in (ax_v, ax_m):
        if inp.basic:
            ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, loc="best")
        else:                        # başlıkla aynı satırda, eğrilerin dışında
            ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, loc="lower right", ncols=5, borderaxespad=0,
                      bbox_to_anchor=(1, 1.07 if ax is ax_v else 1.01), columnspacing=1.2, handlelength=1.8)

    full = "" if inp.basic or len(res.cases) == 1 else "  ·  düz çizgiler tam tork (r = 1)"
    fig.suptitle(f"Mil diyagramları  ·  d_min = {res.min_diameter * MM:.2f} mm{full}".replace(".", ","),
                 color=TEXT, fontsize=12, x=0.01, ha="left")
    if raised := separate_marks(fig, top):       # başlık ve açıklama, adların üstünde kalır
        ax_v.set_title("Kesme kuvveti diyagramı", loc="left", fontsize=11, pad=22 + raised)
        if not inp.basic:
            shift = ScaledTranslation(0, raised / 72, fig.dpi_scale_trans)
            ax_v.get_legend().set_bbox_to_anchor((1, 1.07), transform=ax_v.transAxes + shift)
    return fig

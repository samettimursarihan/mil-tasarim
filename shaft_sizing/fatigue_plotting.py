"""2. aşama çizimleri: kademeli mil profili ve Smith diyagramı (PNG)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from .elements import element_names  # noqa: E402
from .fatigue import STATUS_FAIL, FatigueResult, diameter_at, smith_limit  # noqa: E402
from .models import ShaftInput  # noqa: E402
from .plotting import tick_text  # noqa: E402
from .spline import step_profiles  # noqa: E402

MM = 1e3
MPA = 1e-6

BLUE = "#257de0"
BLUE_LIGHT = "#cce3fd"
CRITICAL = "#dc3c3d"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"


def _style(ax) -> None:
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(TEXT_2)
    ax.tick_params(colors=TEXT_2, labelsize=9)
    ax.xaxis.set_major_formatter(tick_text)
    ax.yaxis.set_major_formatter(tick_text)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)


def _tr(text: str) -> str:
    """Ondalık noktayı virgüle çevirir."""
    return text.replace(".", ",")


def _status_color(status: str) -> str:
    return CRITICAL if status.startswith(STATUS_FAIL) else TEXT


def _fit_labels_vertically(fig, ax, pad: float = 3.0) -> None:
    """Düşey eksen sınırlarını, çizilmiş metin yükseklikleri sığacak şekilde büyütür.

    Eksen ölçeği eşit olduğundan sınır büyüdükçe metin de veri biriminde büyür; bu yüzden
    yinelenir. Yakınsamıyorsa şekil yükseltilir.
    """
    for i in range(40):
        fig.canvas.draw()
        inv = ax.transData.inverted()
        boxes = [t.get_window_extent().transformed(inv) for t in ax.texts]
        lo, hi = ax.get_ylim()
        need_lo = min([lo] + [b.y0 - pad for b in boxes if b.y0 < lo])
        need_hi = max([hi] + [b.y1 + pad for b in boxes if b.y1 > hi])
        if need_lo == lo and need_hi == hi:
            return
        ax.set_ylim(need_lo, need_hi)
        if i % 5 == 4:
            w, h = fig.get_size_inches()
            fig.set_size_inches(w, h * 1.2)


def _separate_labels(fig, ax, gap: float = 2.0) -> None:
    """Üst üste binen etiketleri alttan başlayarak yukarı kaydırır.

    En üstteki etiket eksene sığmazsa önce y ekseni biraz büyütülür; yetmezse çubuklar
    okunmaz hâle gelmesin diye şekil yükseltilir.
    """
    base = {t: t.xyann for t in ax.texts}
    for i in range(40):
        for t in ax.texts:
            t.xyann = base[t]
        fig.canvas.draw()
        placed: list = []
        for t in sorted(ax.texts, key=lambda t: t.get_window_extent().y0):
            box = t.get_window_extent()
            shift = 0.0
            for other in placed:            # alttan üste sıralı
                if box.x0 < other.x1 and box.x1 > other.x0 and box.y0 + shift < other.y1 + gap:
                    shift = max(shift, other.y1 + gap - box.y0)
            if shift:
                t.xyann = (base[t][0], base[t][1] + shift * 72 / fig.dpi)
                box = t.get_window_extent()
            placed.append(box)
        if not placed or max(b.y1 for b in placed) <= ax.get_window_extent().y1:
            return
        if i < 3:
            lo, hi = ax.get_ylim()
            ax.set_ylim(1.1 * lo, 1.1 * hi)
        else:
            w, h = fig.get_size_inches()
            fig.set_size_inches(w, h * 1.1)


def _separate_downwards(fig, ax, labels: list, gap: float = 2.0) -> None:
    """Üst üste binen alt etiketleri, üstteki yerinde kalacak şekilde aşağı kaydırır (konumlar veri biriminde)."""
    fig.canvas.draw()
    scale = ax.transData.inverted().transform([(0, 0), (0, 1)])
    unit = scale[1][1] - scale[0][1]            # 1 pikselin veri karşılığı
    placed: list = []
    for t in sorted(labels, key=lambda t: -t.get_window_extent().y1):
        box, shift = t.get_window_extent(), 0.0
        for other in placed:
            if box.x0 < other.x1 and box.x1 > other.x0 and box.y1 - shift > other.y0 - gap:
                shift = box.y1 - other.y0 + gap
        if shift:
            x, y = t.get_position()
            t.set_position((x, y - shift * unit))
            box = t.get_window_extent()
        placed.append(box)


def _separate_sideways(ax, marks: list, gap: float = 3.0) -> None:
    """Üst üste binen dikey kesit etiketlerini yana açar; kayan etiketin çizgisi üst ucunda ona doğru kırılır.

    marks: (çizgi, etiket). Etiketler yerlerinden olabildiğince az kayar, eksenin dışına çıkmaz.
    """
    marks = sorted(marks, key=lambda m: m[1].get_position()[0])
    pixel = 1 / (ax.transData.transform((1, 0))[0] - ax.transData.transform((0, 0))[0])     # 1 pikselin veri karşılığı
    step = (max(t.get_window_extent().width for _, t in marks) + gap) * pixel
    groups: list = []       # yan yana dizilen etiketler: (ilkinin yeri, sayısı)
    for _, text in marks:
        first, count = text.get_position()[0], 1
        while groups and groups[-1][0] + groups[-1][1] * step > first:
            before, n = groups.pop()
            first, count = (n * before + count * (first - n * step)) / (n + count), n + count
        groups.append((first, count))
    places = [first + i * step for first, count in groups for i in range(count)]
    lo, hi = ax.get_xlim()
    places = [max(p, lo + (i + 0.5) * step) for i, p in enumerate(places)]
    places = [min(p, hi - (len(places) - i - 0.5) * step) for i, p in enumerate(places)]
    for (line, text), place in zip(marks, places):
        x, y = text.get_position()
        if abs(place - x) > 1e-6:
            bottom, top = line.get_ydata()
            line.set_data([x, x, place], [bottom, top - 5, top])
            text.set_position((place, y))


def plot_profile(inp: ShaftInput, fres: FatigueResult, path: str | Path, selection=None,
                 overall: str | None = None) -> Path:
    """Kademeli mil profilini PNG olarak kaydeder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, _ = build_profile_figure(inp, fres, selection, overall)
    fig.savefig(path, dpi=150, facecolor="white", bbox_inches="tight", pad_inches=0.1)
    plt.close(fig)
    return path


def build_profile_figure(inp: ShaftInput, fres: FatigueResult, selection=None, overall: str | None = None):
    """Kademeli mil profili; elemanlar ve kritik kesitler işaretli.

    selection (3. aşama sonucu) verilirse rulmanlar gerçek D×B, federler gerçek L×h, göbekler gerçek
    genişlikleriyle çizilir. Kamalı kademe dış çapla çizilir, iç çapı ince çizgidir. overall: başlıktaki genel sonuç; verilmezse
    selection ya da fres sonucu yazılır.
    """
    fat = inp.fatigue
    assert fat is not None

    d_max = max(s.diameter for s in fat.steps) * MM
    x0, x1 = fat.steps[0].start * MM, fat.steps[-1].end * MM
    tall = 5.6
    if not inp.basic:       # iki büyük eleman sığsın diye şekil, çizimin oranına göre yükseltilir
        largest = max([d_max] + [(e.pitch_diameter if e.kind == "gear" else e.diameter) * MM
                                 for e in inp.elements if e.kind != "coupling"])
        tall = min(max(12 * (largest + 90) / (x1 - x0 + 30), tall), 11.0)
    fig, ax = plt.subplots(figsize=(12, tall), constrained_layout=True)
    below = []              # milin altındaki etiketler
    keys = {k.spec.element_index: k for k in selection.keys} if selection is not None else {}
    pressed = {p.spec.element_index: p for p in selection.press_fits} if selection is not None else {}
    splined = {s.spec.element_index: s for s in selection.splines} if selection is not None else {}
    hubs = {i: c.spec.hub_width * MM for i, c in (*keys.items(), *pressed.items(), *splined.items())}

    def hub_text(index: int) -> str:
        if (p := pressed.get(index)) is not None:
            return f"\ngöbek {_tr(f'{hubs[index]:g}')}{f', {p.fit}' if p.fit is not None else ''}"
        if (s := splined.get(index)) is not None:
            return f"\ngöbek {_tr(f'{hubs[index]:g}')}, {s.profile.name}"
        k = keys.get(index)
        if k is None or k.length is None:
            return ""
        return (f"\ngöbek {_tr(f'{k.spec.hub_width * MM:g}')}, feder "
                f"{k.size.b * MM:g}×{k.size.h * MM:g}×{k.length * MM:g}")

    # Dişli (taksimat çapı) ve kasnak ölçekli, kaplin simgesel; milin arkasında. Göbek genişliği biliniyorsa gerçek
    gd = 0.0
    for i, (name, e) in enumerate(zip(element_names(inp), inp.elements)):
        ex = e.x * MM
        if e.kind == "coupling":
            height, text = d_max * 1.6, name
        else:
            height = (e.pitch_diameter if e.kind == "gear" else e.diameter) * MM
            gd, text = max(gd, height), f"{name} Ø{_tr(f'{height:g}')}"
        width = hubs.get(i, 24.0 if e.kind == "coupling" else 20.0)
        ax.add_patch(Rectangle((ex - width / 2, -height / 2), width, height, facecolor="#f2f2f2", edgecolor=TEXT_2,
                               lw=1, zorder=1))
        below.append(ax.text(ex, -height / 2 - 3, text + hub_text(i), ha="center", va="top", fontsize=8.5,
                             color=TEXT_2))

    # Kademeler
    for s in fat.steps:
        d = s.diameter * MM
        ax.add_patch(Rectangle((s.start * MM, -d / 2), (s.end - s.start) * MM, d,
                               facecolor=BLUE_LIGHT, edgecolor=BLUE, lw=1.5, zorder=2))
        ax.text((s.start + s.end) / 2 * MM, 0, f"Ø{d:g}", ha="center", va="center", fontsize=9, color=TEXT, zorder=4)
    for s, profile in step_profiles(inp):          # kamaların dibi: iç çapta ince çizgi
        if profile is not None:
            for sign in (-1, 1):
                ax.plot([s.start * MM, s.end * MM], [sign * profile.inner * MM / 2] * 2, color=BLUE, lw=0.7, zorder=3)
    ax.plot([x0 - 5, x1 + 5], [0, 0], color=TEXT_2, lw=0.8, ls=(0, (8, 3, 2, 3)), zorder=3)

    # Federler: milin üst yüzeyine t1 kadar gömülü, gerçek L×h
    for k in keys.values():
        if k.length is None:
            continue
        y0 = k.diameter * MM / 2 - k.size.t1 * MM
        ax.add_patch(Rectangle((k.x * MM - k.length * MM / 2, y0), k.length * MM, k.size.h * MM,
                               facecolor=TEXT_2, edgecolor=TEXT, lw=0.8, zorder=3.5))

    # Yataklar: seçilen rulman gerçek D×B (iki halka), yoksa sembol
    bearings = {b.label: b for b in selection.bearings} if selection is not None else {}
    for name, xb in (("A", inp.bearing_a_x * MM), ("B", inp.bearing_b_x * MM)):
        b = bearings.get(name)
        if b is not None and b.selected is not None:
            s = b.selected
            w, ri, ro = s.width * MM, s.bore * MM / 2, s.outer * MM / 2
            for sign in (1, -1):
                y = ri if sign > 0 else -ro
                ax.add_patch(Rectangle((xb - w / 2, y), w, ro - ri, facecolor="#e6e6e6",
                                       edgecolor=TEXT, lw=1, zorder=3))
                middle = sign * (ri + ro) / 2
                if b.kind == "roller":        # makara: kesiti dikdörtgen
                    rw, rh = 0.55 * w, 0.45 * (ro - ri)
                    ax.add_patch(Rectangle((xb - rw / 2, middle - rh / 2), rw, rh, facecolor="white", edgecolor=TEXT,
                                           lw=1, zorder=3.6))
                else:
                    ax.plot([xb], [middle], marker="o", ms=5, mfc="white", mec=TEXT, zorder=3.6)
            below.append(ax.text(xb, -ro - 3, f"Yatak {name}\n{s.name}", ha="center", va="top", fontsize=8.5,
                                 color=TEXT_2))
        else:
            ax.plot([xb], [-d_max / 2 - 5], marker="^", ms=12, color=TEXT_2, zorder=3)
            below.append(ax.text(xb, -d_max / 2 - 12, f"Yatak {name}", ha="center", va="top", fontsize=9,
                                 color=TEXT_2))

    # Kritik kesitler: dikey etiket, çizgi etiketin altında biter
    top = max(gd / 2, d_max / 2) + 6
    marks = []              # (kesit çizgisi, etiketi)
    for sec in fres.sections:
        x = sec.section.x * MM
        color = _status_color(sec.status)
        surface = diameter_at(fat.steps, sec.section.x)[0] * MM / 2      # kamalı kademede dış yüzey
        line, = ax.plot([x, x], [-surface - 2, top], color=color, lw=1, ls="--", zorder=5)
        ax.plot([x], [sec.diameter * MM / 2], marker="o", ms=7, color=color, mec="white", mew=1.5, zorder=6)
        marks.append((line, ax.text(x, top + 2, f"{sec.section.name} · {sec.status}",
                                    rotation=90, ha="center", va="bottom", fontsize=8.5, color=color)))

    ax.set_xlim(x0 - 15, x1 + 15)
    ax.set_ylim(-max(gd / 2, d_max / 2) - 30, top + 40)
    ax.set_aspect("equal")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.grid(True, color=GRID, lw=0.6, zorder=0)
    _style(ax)
    if overall is None:
        overall = selection.overall_status if selection is not None else fres.overall_status
    title = "Kademeli mil profili ve kritik kesitler" if selection is None else \
        f"Kademeli mil profili, rulmanlar ve {'mil-göbek bağlantıları' if pressed or splined else 'federler'}"
    ax.set_title(f"{title}  ·  genel sonuç: {overall}", loc="left", fontsize=11, color=TEXT)
    if not inp.basic:
        _separate_downwards(fig, ax, below)
    _fit_labels_vertically(fig, ax)
    _separate_sideways(ax, marks)
    return fig, ax


def plot_smith(inp: ShaftInput, fres: FatigueResult, path: str | Path) -> Path:
    """Eğilme Smith diyagramını PNG olarak kaydeder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, _ = build_smith_figure(inp, fres)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)
    return path


def build_smith_figure(inp: ShaftInput, fres: FatigueResult):
    """Eğilme Smith diyagramı; kesitler σ_m ± σ_vg,k/(b0·b1) çubukları olarak (elle girilen βk'de σ_vg,k = βk·σ_vg)."""
    fat = inp.fatigue
    assert fat is not None
    s_ed = fat.material.fatigue_strength * MPA
    s_eak = fat.material.bending_yield * MPA
    b1 = fres.b1.value

    sm = np.linspace(0, s_eak, 400)
    sa = np.maximum([smith_limit(v, s_ed, s_eak) for v in sm], 0.0)
    upper, lower = sm + sa, sm - sa

    bars = []
    for i, sec in enumerate(fres.sections, start=1):
        st = sec.governing.stress
        if st is None:
            continue
        amp = st.notch_amplitude * MPA / (st.b0.value * b1)
        bars.append((i, sec, st.sigma_mean * MPA, amp))
    # Aynı σ_m'deki çubukları okunabilirlik için hafifçe yana kaydır (yalnız çizimde). Uzun çubuk
    # solda durur; sağ üste yazılan etiketler böylece çubukların üstüne binmez.
    bars.sort(key=lambda b: -b[3])
    m_span = max([m for _, _, m, _ in bars] + [20.0])
    dodge = 0.012 * m_span * 1.6
    shown = []
    for i, sec, m, amp in bars:
        same = [s for s in shown if abs(s[2] - m) < 0.5 * dodge]
        shown.append((i, sec, m, amp, m + len(same) * dodge))
    bars_draw = [(i, sec, xm, amp, m) for i, sec, m, amp, xm in shown]

    fig, (ax_full, ax_zoom) = plt.subplots(1, 2, figsize=(13, 6.2), constrained_layout=True,
                                           gridspec_kw={"width_ratios": [1, 1.15]})
    for ax in (ax_full, ax_zoom):
        ax.fill_between(sm, lower, upper, color=BLUE_LIGHT, lw=0, zorder=1)
        ax.plot(sm, upper, color=BLUE, lw=1.8, zorder=2)
        ax.plot(sm, lower, color=BLUE, lw=1.8, zorder=2)
        ax.plot(sm, sm, color=TEXT_2, lw=0.8, ls="--", zorder=2)
        ax.axhline(0, color=TEXT_2, lw=0.8)
        ax.grid(True, color=GRID, lw=0.6, zorder=0)
        ax.set_xlabel("Ortalama gerilme σ_m [MPa]")
        _style(ax)
        for i, sec, xm, amp, m in bars_draw:
            color = _status_color(sec.status)
            if amp > 0:
                ax.plot([xm, xm], [m - amp, m + amp], color=color, lw=2.2, solid_capstyle="round", zorder=4)
                ax.plot([xm, xm], [m - amp, m + amp], "_", ms=9, mew=2, color=color, zorder=4)
            else:
                ax.plot([xm], [m], "o", ms=7, color=color, mec="white", mew=1.5, zorder=5)
    ax_full.set_ylabel("Gerilme σ [MPa]")
    ax_full.set_title("Eğilme Smith diyagramı", loc="left", fontsize=11, color=TEXT)
    ax_full.annotate("σ_eD + σ_m·tan36°", (s_eak * 0.35, s_ed + s_eak * 0.35 * np.tan(np.radians(36))),
                     xytext=(-10, 8), textcoords="offset points", fontsize=9, color=TEXT, ha="right")
    ax_full.annotate("σ_eAk", (s_eak, s_eak), xytext=(-6, 6), textcoords="offset points",
                     fontsize=9, color=TEXT, ha="right")

    # Yakınlaştırma
    if bars:
        m_max = max(m for _, _, m, _ in bars)
        a_max = max(m + amp for _, _, m, amp in bars)
        xlim = max(m_max * 1.8, 20.0)
        ylim = max(a_max * 1.3, 20.0)
        ax_zoom.set_xlim(-xlim * 0.08, xlim)
        ax_zoom.set_ylim(-ylim, ylim)
        frame = ax_full.add_patch(Rectangle((-xlim * 0.08, -ylim), xlim * 1.08, 2 * ylim,
                                            fill=False, ec=TEXT, lw=0.8, ls=":", zorder=6))
        # Aynı noktaya düşen kesitler tek etikette toplanır
        groups: list[list] = []
        for bar in bars_draw:
            _, _, _, amp, m = bar
            same = next((g for g in groups if abs(g[0][4] - m) < 0.02 * xlim
                         and abs(g[0][4] + g[0][3] - m - amp) < 0.05 * ylim), None)
            if same is None:
                groups.append([bar])
            else:
                same.append(bar)
        for group in groups:
            xm, amp, m = group[-1][2], group[-1][3], group[-1][4]
            failed = [b[1].status for b in group if b[1].status.startswith(STATUS_FAIL)]
            color = _status_color(failed[0] if failed else group[0][1].status)
            label = "\n".join(f"{b[1].section.name}\nx = {_tr(f'{b[1].section.x * MM:g}')} mm" for b in group)
            ax_zoom.annotate(label, (xm, m + amp),
                             xytext=(6, 4), textcoords="offset points", fontsize=8.5, color=color,
                             ha="left", va="bottom",
                             bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.85})
    amplitude = "σ_vg,k" if any(s.factors is not None for s in fres.sections) else "βk·σ_vg"
    ax_zoom.set_title(f"Kesitler (yakınlaştırılmış)  ·  çubuk: σ_m ± {amplitude}/(b0·b1)\n"
                      "mavi alan: sürekli mukavemet bölgesi; çubuk içinde kalmalı",
                      loc="left", fontsize=10, color=TEXT)
    if any(xm != m for _, _, xm, _, m in bars_draw):
        fig.supxlabel("Üst üste binen çubuklar yana kaydırılmıştır.", fontsize=9, color=TEXT_2)
    if bars:
        _separate_labels(fig, ax_zoom)
        lo, hi = ax_zoom.get_ylim()
        frame.set(y=lo, height=hi - lo)
    return fig, ax_zoom

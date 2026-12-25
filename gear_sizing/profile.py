"""Enine kesitte dişin profili, dişlinin çevresi ve kavrama konumu.

Dişin sağ yarısı R (yarıçap) ve ψ (diş ekseninden açı) ile verilir: baş yayı, evolvent, takım ucunun açtığı dip eğrisi,
dip yayı. Pinyonun merkezi (0; 0), çarkınki (a; 0) noktasındadır; çift boşluksuzdur, dişlerin iki yanı da değer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .body import keyway_size
from .geometry import FilletCurve, fillet_start, involute, tool_tip_half_width
from .models import GearPairInput, GearPairResult, Geometry

POINTS = 40                  # eğri başına nokta (çizim)
ARC_POINTS = 6               # baş ve dip yaylarında
QUADRATURE = np.polynomial.legendre.leggauss(80)


@dataclass(frozen=True)
class ToothProfile:
    """Dişin sağ yarısı; flank ve fillet satırları (R [mm], ψ [rad]), baştan dibe doğru."""
    flank: np.ndarray                # evolvent: R = da/2 … R0
    fillet: np.ndarray               # takım ucunun açtığı eğri: R = R0 … df/2
    tip_radius: float                # da/2
    root_radius: float               # df/2
    area: float                      # dişlinin deliksiz enine kesit alanı [mm²]


@dataclass(frozen=True)
class _Tooth:
    """Bir dişlinin profilini belirleyen büyüklükler; uzunluklar mm."""
    teeth: float                     # eşdeğer düz dişte tam sayı değil
    module: float
    half_width: float                # (π/2 + 2x·tanαn)/z + inv αt: evolventin temel dairedeki yarım açısı
    tip_radius: float
    root_radius: float
    base_radius: float
    start: float                     # mn·L0
    curve: FilletCurve
    t0: float                        # dip eğrisi parametresinin başladığı değer
    root_half_angle: float           # dip yayının yarısı 2E/z

    def flank_angle(self, radius):
        """Evolventin verilen yarıçaptaki ψ açısı."""
        roll = np.sqrt(np.maximum((np.asarray(radius) / self.base_radius) ** 2 - 1, 0.0))      # tan(acos(rb/R))
        return self.half_width - (roll - np.arctan(roll))


def _tooth(inp: GearPairInput, r: Geometry, i: int) -> _Tooth:
    z, x, tool = inp.teeth[i], r.x[i], inp.tool
    shape = (z, x, inp.helix_angle, inp.pressure_angle, tool.dedendum, tool.tip_radius)
    start, _, t0 = fillet_start(*shape)
    e = tool_tip_half_width(inp.pressure_angle, tool.dedendum, tool.tip_radius)
    return _Tooth(
        teeth=z, module=r.module, half_width=(math.pi / 2 + 2 * x * math.tan(inp.pressure_angle)) / z + involute(r.alpha_t),
        tip_radius=r.da[i] / 2, root_radius=r.df[i] / 2, base_radius=r.db[i] / 2, start=r.module * start,
        curve=FilletCurve(*shape), t0=t0, root_half_angle=2 * e / z)


def _virtual_tooth(inp: GearPairInput, r: GearPairResult, i: int) -> _Tooth:
    """Normal kesitteki eşdeğer düz diş: z yerine zn, β = 0, baş çapı dan; uzunluklar mn'in katı."""
    zn, x, tool, alpha = r.virtual_teeth[i], r.x[i], inp.tool, inp.pressure_angle
    shape = (zn, x, 0.0, alpha, tool.dedendum, tool.tip_radius)
    start, _, t0 = fillet_start(*shape)
    e = tool_tip_half_width(alpha, tool.dedendum, tool.tip_radius)
    return _Tooth(
        teeth=zn, module=1.0, half_width=(math.pi / 2 + 2 * x * math.tan(alpha)) / zn + involute(alpha),
        tip_radius=r.tooth[i].tip_diameter / 2, root_radius=zn / 2 - tool.dedendum + x, base_radius=zn / 2 * math.cos(alpha),
        start=start, curve=FilletCurve(*shape), t0=t0, root_half_angle=2 * e / zn)


def _area(tooth: _Tooth) -> float:
    """A = 2z·½∮R²dψ: baş yayı, evolvent, dip eğrisi (sayısal) ve dip yayı."""
    rb = tooth.base_radius
    s1, s0 = math.sqrt((tooth.tip_radius / rb) ** 2 - 1), tooth.start / rb
    tip = tooth.tip_radius ** 2 * float(tooth.flank_angle(tooth.tip_radius)) / 2
    flank = rb ** 2 * (s1 ** 3 - s0 ** 3) / 6
    half = (math.pi / 2 - tooth.t0) / 2
    fillet = half * tooth.module ** 2 * sum(w * tooth.curve.sector_rate(tooth.t0 + half * (node + 1))
                                            for node, w in zip(*QUADRATURE))
    root = tooth.root_radius ** 2 * tooth.root_half_angle / 2
    return float(2 * tooth.teeth * (tip + flank + fillet + root))


def gear_area(inp: GearPairInput, r: Geometry, i: int) -> float:
    """Deliksiz dişlinin enine kesit alanı [mm²]."""
    return _area(_tooth(inp, r, i))


def tooth_profile(inp: GearPairInput, r: Geometry, i: int, points: int = POINTS) -> ToothProfile:
    """i: 0 pinyon, 1 çark; points: evolventteki ve dip eğrisindeki nokta sayısı."""
    return _sample(_tooth(inp, r, i), points)


def _sample(tooth: _Tooth, points: int) -> ToothProfile:
    rolls = np.linspace(math.sqrt(tooth.tip_radius ** 2 - tooth.base_radius ** 2), tooth.start, points)
    radii = np.hypot(tooth.base_radius, rolls)
    fillet = np.array([tooth.curve.point(t) for t in np.linspace(tooth.t0, math.pi / 2, points)])
    fillet[:, 0] *= tooth.module
    return ToothProfile(flank=np.column_stack([radii, tooth.flank_angle(radii)]), fillet=fillet,
                        tip_radius=tooth.tip_radius, root_radius=tooth.root_radius, area=_area(tooth))


def gear_center(r: Geometry, i: int) -> tuple[float, float]:
    return (0.0, 0.0) if i == 0 else (r.center_distance, 0.0)


def mesh_rotation(inp: GearPairInput, i: int, pinion_turn: float = 0.0) -> float:
    """Dişlinin bir dişinin +x'ten açısı. Pinyonun dişi çarka, çarkın bir diş boşluğu pinyona bakar; pinyon
    pinion_turn kadar dönünce çark ters yönde z1/z2 oranında döner."""
    z1, z2 = inp.teeth
    return pinion_turn if i == 0 else math.pi - math.pi / z2 - pinion_turn * z1 / z2


def tooth_outline(profile: ToothProfile, teeth: float) -> tuple[np.ndarray, np.ndarray]:
    """Bir dişin (R, ψ) çevresi, ψ = −π/z … π/z; komşu dişinkiyle uç uca eklenir."""
    tip = np.linspace(0, profile.flank[0, 1], ARC_POINTS)[1:-1]
    root = np.linspace(profile.fillet[-1, 1], math.pi / teeth, ARC_POINTS)[1:]
    radii = np.concatenate([np.full(len(tip) + 1, profile.tip_radius), profile.flank[:, 0], profile.fillet[1:, 0],
                            np.full(len(root), profile.root_radius)])
    angles = np.concatenate([[0.0], tip, profile.flank[:, 1], profile.fillet[1:, 1], root])
    return np.concatenate([radii[:0:-1], radii]), np.concatenate([-angles[:0:-1], angles])


def gear_outline(inp: GearPairInput, r: Geometry, i: int, rotation: float = 0.0,
                 points: int = POINTS) -> tuple[np.ndarray, np.ndarray]:
    """Dişlinin kapalı çevresi (x, y) [mm], kavrama konumunda ve yerinde (çark a'da).

    rotation: dişlinin kendi merkezi çevresinde, kavrama konumundan başlayarak dönmesi (saat yönünün tersi artı).
    """
    z = inp.teeth[i]
    radii, angles = tooth_outline(tooth_profile(inp, r, i, points), z)
    axes = mesh_rotation(inp, i) + rotation + 2 * math.pi * np.arange(z) / z
    full = (axes[:, None] + angles[None, :-1]).ravel()       # son nokta, sonraki dişin ilk noktasıdır
    radius = np.tile(radii[:-1], z)
    (cx, cy) = gear_center(r, i)
    x, y = cx + radius * np.cos(full), cy + radius * np.sin(full)
    return np.append(x, x[0]), np.append(y, y[0])


def bore_outline(inp: GearPairInput, r: Geometry, i: int, points: int = 180) -> tuple[np.ndarray, np.ndarray] | None:
    """Göbek deliğinin (varsa +y'deki feder yuvasıyla) kapalı çevresi [mm]; deliksiz dişlide None."""
    if not inp.bore[i]:
        return None
    radius, (cx, cy) = inp.bore[i] / 2, gear_center(r, i)
    if not inp.keyway[i]:
        angles = np.linspace(0, 2 * math.pi, points)
        return cx + radius * np.cos(angles), cy + radius * np.sin(angles)
    width, depth = keyway_size(inp.bore[i])
    half = math.asin(width / 2 / radius)
    angles = np.linspace(math.pi / 2 + half, 5 * math.pi / 2 - half, points)
    x = np.concatenate([radius * np.cos(angles), [width / 2, -width / 2]])
    y = np.concatenate([radius * np.sin(angles), [radius + depth] * 2])
    return cx + np.append(x, x[0]), cy + np.append(y, y[0])


# ------------------------------------------------------------------ çizimlerin noktaları

def contact_points(r: GearPairResult) -> dict[str, tuple[float, float]]:
    """Kavrama doğrusunun üstündeki noktalar [mm]: N1, N2 (temel dairelere teğet), A ve E (kavramanın başı ve sonu),
    C (yuvarlanma noktası), εα < 2 iken B ve D (tek çift kavramanın sınırları)."""
    rw1, sin, cos = r.dw[0] / 2, math.sin(r.alpha_wt), math.cos(r.alpha_wt)
    places = {"N1": 0.0, "A": r.contact_start, "B": r.contact_end - r.base_pitch, "C": rw1 * sin,
              "D": r.contact_start + r.base_pitch, "E": r.contact_end, "N2": r.line_length}
    if r.eps_alpha >= 2:
        del places["B"], places["D"]
    return {name: (rw1 + (s - rw1 * sin) * sin, (s - rw1 * sin) * cos) for name, s in places.items()}


def contact_rotation(inp: GearPairInput, r: GearPairResult, i: int) -> float:
    """Dişler C'de değerken dişlinin kavrama konumundan dönmesi: pinyonun diş ekseni −ψw1, çarkınki π − ψw2 açısında."""
    half = float(_tooth(inp, r, i).flank_angle(r.dw[i] / 2))
    return -half if i == 0 else math.pi / inp.teeth[1] - half


@dataclass(frozen=True)
class RootSection:
    """Normal kesitte diş dibi; merkez (0; 0), diş ekseni +y, uzunluklar mn'in katı."""
    x: np.ndarray                    # dişin çevresi, bir adım boyunca
    y: np.ndarray
    half_width: float                # sFn/2
    section: float                   # kritik kesitin yüksekliği
    force: float                     # kuvvet doğrusunun diş eksenini kestiği yükseklik
    corner: tuple[float, float]      # başın köşesi
    load_angle: float                # αF, kuvvet doğrusunun yatayla açısı


def root_section(inp: GearPairInput, r: GearPairResult, i: int, points: int = 200) -> RootSection:
    t, zn = r.tooth[i], r.virtual_teeth[i]
    profile = _sample(_virtual_tooth(inp, r, i), points)
    radii, angles = tooth_outline(profile, zn)
    section = 0.5 * (zn * math.cos(math.pi / 3 - t.theta) + t.g / math.cos(t.theta) - inp.tool.tip_radius)
    radius, psi = profile.flank[0]
    return RootSection(x=radii * np.sin(angles), y=radii * np.cos(angles), half_width=t.s_fn / 2, section=section,
                       force=section + t.h_fa, corner=(float(radius * math.sin(psi)), float(radius * math.cos(psi))),
                       load_angle=t.load_angle)

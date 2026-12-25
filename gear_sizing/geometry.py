"""Evolvent dişli çiftinin geometrisi (DIN 3960). Uzunluklar mm, açılar rad; 'mn'in katı' denenler birimsiz."""

from __future__ import annotations

import math
from collections.abc import Callable

from shaft_sizing.input_loader import DesignError
from shaft_sizing.report import fmt

from .formatting import plain
from .models import GEAR_NAMES, GearPairInput, Geometry, Pair

SHIFT_LIMITS = (-1.0, 1.5)
SHIFT_TOL = 1e-9
ROUND_TOL = 1e-9          # genişlik yuvarlanırken tam sayıya bu kadar yakın değer büyütülmez


def involute(angle: float) -> float:
    """inv a = tan a − a"""
    return math.tan(angle) - angle


def inverse_involute(value: float) -> float:
    """inv a = value denkleminin çözümü (value > 0).

    inv dışbükey ve artandır; kökün sağından başlayan Newton yinelemesi köke tek yönden yaklaşır.
    """
    angle = min((3 * value) ** (1 / 3), math.atan(value + math.pi / 2))
    for _ in range(100):
        step = (involute(angle) - value) / math.tan(angle) ** 2
        angle -= step
        if abs(step) <= 1e-15 * angle:
            break
    return angle


def bisect(function: Callable[[float], float], low: float, high: float) -> float:
    """function(low) > 0 ≥ function(high) iken kök."""
    while True:
        middle = (low + high) / 2
        if middle in (low, high):
            return middle
        if function(middle) > 0:
            low = middle
        else:
            high = middle


def tool_tip_half_width(alpha_n: float, dedendum: float, tip_radius: float) -> float:
    """E: takım ucundaki yuvarlatma merkezinin takım dişi eksenine uzaklığı [mn'in katı]."""
    return (math.pi / 4 - dedendum * math.tan(alpha_n)
            - (1 - math.sin(alpha_n)) * tip_radius / math.cos(alpha_n))


class FilletCurve:
    """Takım ucunun dişte açtığı eğri; t = αn … π/2, uzunluklar mn'in katı. t = π/2 diş dibi dairesindedir."""

    def __init__(self, z: int, x: float, beta: float, alpha_n: float, dedendum: float, tip_radius: float):
        self.z, self.x, self.tip_radius = z, x, tip_radius
        self.cos_b = math.cos(beta)
        self.r = z / (2 * self.cos_b)
        self.depth = dedendum - tip_radius - x           # takım ucundaki yuvarlatma merkezinin taksimat dairesinden derinliği
        self.e = tool_tip_half_width(alpha_n, dedendum, tip_radius)

    def _contact(self, t: float) -> tuple[float, float, float]:
        """(X, r − y, φ): noktanın yuvarlanma noktasından yatay, merkezden düşey uzaklığı ve dişlinin dönmesi."""
        y = self.depth + self.tip_radius * math.sin(t)
        along = y * self.cos_b / math.tan(t)
        return along, self.r - y, ((self.e + self.tip_radius * math.cos(t)) / self.cos_b - along) / self.r

    def point(self, t: float) -> tuple[float, float]:
        """(R, ψ): yarıçap ve diş ekseninden açı."""
        along, height, phi = self._contact(t)
        return math.hypot(along, height), math.pi / self.z - math.atan2(along, height) - phi

    def sector_rate(self, t: float) -> float:
        """½R²·dψ/dt: eğrinin merkezle taradığı alanın türevi."""
        along, height, _ = self._contact(t)
        dy = self.tip_radius * math.cos(t)
        d_along = self.cos_b * (dy / math.tan(t) - (self.depth + self.tip_radius * math.sin(t)) / math.sin(t) ** 2)
        d_phi = (-self.tip_radius * math.sin(t) / self.cos_b - d_along) / self.r
        return -0.5 * (d_along * height + along * dy + (along ** 2 + height ** 2) * d_phi)


def fillet_start(z: int, x: float, beta: float, alpha_n: float, dedendum: float,
                 tip_radius: float) -> tuple[float, float, float]:
    """(L0, LF, t0): evolventin başladığı yer (bkz. involute_start) ve dip eğrisinin orada aldığı t."""
    cos_b, tan_n = math.cos(beta), math.tan(alpha_n)
    alpha_t = math.atan(tan_n / cos_b)
    r = z / (2 * cos_b)
    limit = r * math.sin(alpha_t) - (dedendum - x - tip_radius * (1 - math.sin(alpha_n))) / math.sin(alpha_t)
    if limit >= 0:
        return limit, limit, alpha_n

    rb = r * math.cos(alpha_t)
    curve = FilletCurve(z, x, beta, alpha_n, dedendum, tip_radius)

    def gap(t: float) -> float:
        """Eğrinin, aynı yarıçaptaki evolventten diş ekseninin dışına doğru uzaklığı (açı)."""
        radius, psi = curve.point(t)
        flank = (math.pi / 2 + 2 * x * tan_n) / z + involute(alpha_t) - involute(math.acos(min(1.0, rb / radius)))
        return psi - flank

    at_base = bisect(lambda t: curve.point(t)[0] - rb, alpha_n, math.pi / 2)
    if gap(at_base) > 0:
        return 0.0, limit, at_base
    t0 = bisect(gap, alpha_n, at_base)
    return math.sqrt(max(curve.point(t0)[0] ** 2 - rb ** 2, 0.0)), limit, t0


def involute_start(z: int, x: float, beta: float, alpha_n: float, dedendum: float,
                   tip_radius: float) -> tuple[float, float]:
    """(L0, LF): evolventin başladığı yerin temel daireye teğet noktasından uzaklığı [mn'in katı].

    LF takımın düz kenarının ulaştığı yerdir; eksi çıkarsa diş alttan kesilmiştir ve evolvent, takım ucunun
    açtığı eğriyle kesiştiği yerde (L0) başlar.
    """
    return fillet_start(z, x, beta, alpha_n, dedendum, tip_radius)[:2]


def face_width(inp: GearPairInput, module: float) -> float:
    """b; genişlik oranı verildiyse ψ·π·mn, tam mm'ye yukarı yuvarlanır."""
    if inp.width_ratio is None:
        return inp.width
    return float(math.ceil(inp.width_ratio * math.pi * module - ROUND_TOL))


def _shifts_for_distance(inp: GearPairInput, alpha_t: float, alpha_wt: float, virtual: Pair,
                         reference: float) -> tuple[Pair, float | None]:
    """Verilen eksen aralığını tutturan (x1, x2) ve q."""
    z1, z2 = inp.teeth
    total = (involute(alpha_wt) - involute(alpha_t)) * (z1 + z2) / (2 * math.tan(inp.pressure_angle))
    q = None
    if inp.pinion_shift is not None:
        x1 = inp.pinion_shift
    else:
        p = math.log10(virtual[0] * virtual[1] / 100)
        q = min(1.0, math.log10(z2 / z1) / p) if p > 0 else 0.0
        x1 = total / 2 + (0.5 - total / 2) * q
    shifts = (x1, total - x1)
    for name, x in zip(("x1", "x2"), shifts):
        if not SHIFT_LIMITS[0] - SHIFT_TOL <= x <= SHIFT_LIMITS[1] + SHIFT_TOL:
            raise DesignError(
                f"Eksen aralığı a = {plain(inp.center_distance)} mm bu dişlerle olmaz: gereken profil kaydırma "
                f"{name} = {fmt(x, 3)}, −1…1,5 dışında. Kaydırmasız eksen aralığı a_d = {fmt(reference, 3)} mm; a'yı buna "
                "yaklaştırın ya da modülü, diş sayılarını veya helis açısını değiştirin.")
    return shifts, q


def pair_geometry(inp: GearPairInput, module: float) -> Geometry:
    """Çiftin verilen modüldeki bütün ölçüleri. Böyle bir çift yapılamıyorsa DesignError."""
    mn, alpha_n, beta, tool = module, inp.pressure_angle, inp.helix_angle, inp.tool
    z = inp.teeth
    tan_n, cos_b = math.tan(alpha_n), math.cos(beta)
    u = z[1] / z[0]
    mt = mn / cos_b
    alpha_t = math.atan(tan_n / cos_b)
    beta_b = math.asin(math.sin(beta) * math.cos(alpha_n))
    d = tuple(zi * mt for zi in z)
    db = tuple(di * math.cos(alpha_t) for di in d)
    a_d = (d[0] + d[1]) / 2
    virtual = tuple(zi / (math.cos(beta_b) ** 2 * cos_b) for zi in z)
    b = face_width(inp, mn)

    q = None
    if inp.center_distance is None:
        x = inp.profile_shift
        inv_wt = involute(alpha_t) + 2 * (x[0] + x[1]) * tan_n / (z[0] + z[1])
        if inv_wt <= 0:
            raise DesignError(f"Profil kaydırma toplamı x1 + x2 = {fmt(x[0] + x[1], 3)} bu diş sayılarıyla çok küçük: "
                              f"inv αwt = {fmt(inv_wt, 5)} ≤ 0. x1 + x2'yi büyütün.")
        alpha_wt = inverse_involute(inv_wt)
        a = a_d * math.cos(alpha_t) / math.cos(alpha_wt)
    else:
        a = inp.center_distance
        cos_wt = a_d * math.cos(alpha_t) / a
        if cos_wt >= 1:
            raise DesignError(f"Eksen aralığı a = {plain(a)} mm bu dişler için çok küçük: temel dairelerin yarıçapları "
                              f"toplamı {fmt(a_d * math.cos(alpha_t), 3)} mm'yi aşmalı. Kaydırmasız eksen aralığı a_d = "
                              f"{fmt(a_d, 3)} mm; a'yı büyütün ya da modülü veya diş sayılarını küçültün.")
        alpha_wt = math.acos(cos_wt)
        x, q = _shifts_for_distance(inp, alpha_t, alpha_wt, virtual, a_d)

    k = x[0] + x[1] - (a - a_d) / mn
    da = tuple(di + 2 * mn * (1 + xi - k) for di, xi in zip(d, x))
    df = tuple(di - 2 * mn * (tool.dedendum - xi) for di, xi in zip(d, x))
    dw1 = 2 * a / (u + 1)
    for name, tip, base in zip(GEAR_NAMES, da, db):
        if tip <= base:
            raise DesignError(f"{name.capitalize()}: diş başı dairesi (da = {fmt(tip, 3)} mm) temel dairenin (db = "
                              f"{fmt(base, 3)} mm) dışına çıkmıyor; dişte evolvent kalmıyor. Bu dişlinin profil "
                              "kaydırmasını ya da diş sayısını büyütün.")

    tip_angle = tuple(math.acos(bi / ai) for bi, ai in zip(db, da))
    tip_helix = tuple(math.atan(math.tan(beta) * ai / di) for ai, di in zip(da, d))
    thickness = tuple(
        ai * ((math.pi / 2 + 2 * xi * tan_n) / zi + involute(alpha_t) - involute(at)) * math.cos(ba)
        for ai, xi, zi, at, ba in zip(da, x, z, tip_angle, tip_helix))
    for name, sa, xi in zip(GEAR_NAMES, thickness, x):
        if sa <= 0:
            raise DesignError(f"{name.capitalize()}: diş başı sivri, diş başı kalınlığı sa = {fmt(sa, 3)} mm ≤ 0 "
                              f"(x = {fmt(xi, 3)}). Bu dişlinin profil kaydırmasını küçültün ya da diş sayısını büyütün.")

    starts = [involute_start(zi, xi, beta, alpha_n, tool.dedendum, tool.tip_radius) for zi, xi in zip(z, x)]
    l0, lf = tuple(s[0] for s in starts), tuple(s[1] for s in starts)
    pet = math.pi * mt * math.cos(alpha_t)
    reach = tuple(math.sqrt((ai / 2) ** 2 - (bi / 2) ** 2) for ai, bi in zip(da, db))
    line = a * math.sin(alpha_wt)
    start = max(line - reach[1], mn * l0[0])
    end = min(reach[0], line - mn * l0[1])
    eps_alpha = (end - start) / pet
    eps_beta = b * math.sin(beta) / (math.pi * mn)
    if eps_alpha < 1:
        advice = "Diş sayılarını büyütün; x1 + x2'yi, alttan kesme varsa o dişlinin kaydırmasını gözden geçirin."
        if eps_alpha + eps_beta >= 1:        # helis dişlide genişlik kavramayı sürdürür, ama formüller εα ≥ 1 ister
            raise DesignError(f"Profil kavrama oranı εα = {fmt(eps_alpha, 3)} < 1. Helis dişlide εβ = {fmt(eps_beta, 3)} "
                              f"kavramayı sürdürse de bu hesap yöntemi εα ≥ 1 ister. {advice}")
        raise DesignError(f"Dişler kesintisiz kavramıyor: profil kavrama oranı εα = {fmt(eps_alpha, 3)} < 1. {advice}")
    return Geometry(
        module=mn, width=b, ratio=u, transverse_module=mt, alpha_t=alpha_t, base_helix=beta_b, reference_distance=a_d,
        center_distance=a, alpha_wt=alpha_wt, virtual_teeth=virtual, x=x, shift_balance=q, tip_shortening=k, d=d, db=db,
        dw=(dw1, u * dw1), da=da, df=df, tooth_height=(da[0] - df[0]) / 2, base_pitch=pet, involute_start=l0,
        tool_limit=lf, line_length=line, tip_reach=reach, contact_start=start, contact_end=end, eps_alpha=eps_alpha,
        eps_beta=eps_beta, eps_alpha_n=eps_alpha / math.cos(beta_b) ** 2,
        tip_pressure_angle=tip_angle, tip_helix=tip_helix, tip_thickness=thickness,
        x_min=tuple(tool.dedendum - tool.tip_radius * (1 - math.sin(alpha_n))
                    - zi * math.sin(alpha_t) ** 2 / (2 * cos_b) for zi in z))

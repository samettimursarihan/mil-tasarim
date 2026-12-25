"""Dişli hesabının veri modelleri. Birimler: mm, N, N·mm, MPa, m/s, kg; açılar rad.

Adı 'pair' olan ikililer hep (pinyon, çark) sırasındadır.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Pair = tuple[float, float]           # (pinyon, çark)
OptionalPair = tuple[float | None, float | None]

GEAR_NAMES = ("pinyon", "çark")
STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"
WARNING = "UYARI"
NOTE = "NOT"


@dataclass(frozen=True)
class GearMaterial:
    name: str
    root_strength: float             # σFM, diş dibi mukavemeti [MPa]
    contact_strength: float          # pHlim, yüzey basıncı mukavemeti [MPa]
    e_modulus: float = 206e3         # E [MPa]
    poisson: float = 0.3
    hardened: bool = False           # yüzeyi sertleştirilmiş
    size_class: str = "normal"       # YX'in grubu: normal | hard | cast
    group: str = ""                  # tablodaki grup; elle girilen malzemede boş
    root_range: Pair | None = None       # tablodaki aralık (alt, üst); hesapta alt sınır kullanılır
    contact_range: Pair | None = None
    density: float = 7850.0          # ρ [kg/m³]


@dataclass(frozen=True)
class Tool:
    """Dişi açan takım; uzunluklar modülün katı."""
    dedendum: float = 1.25           # hf, takımın baş yüksekliği
    tip_radius: float = 0.375        # ρf, takımın uç yarıçapı


@dataclass(frozen=True)
class Lubrication:
    viscosity_40: float | None = None    # ν40 [mm²/s]
    roughness: Pair | None = None        # Rz [µm]


@dataclass(frozen=True)
class GearFactors:
    """Elle verilen faktörler; None olanı program hesaplar."""
    kv: float | None = None
    kh_beta: float | None = None
    kf_beta: float | None = None
    kh_alpha: float | None = None
    kf_alpha: float | None = None
    z_l: float | None = None
    z_v: float | None = None
    z_r: float | None = None
    y_nt: Pair | None = None
    y_delta_rel: Pair | None = None
    y_r_rel: Pair | None = None
    y_x: Pair | None = None
    z_nt: Pair | None = None
    z_w: Pair | None = None
    z_x: Pair | None = None
    z_bd: Pair | None = None


@dataclass(frozen=True)
class GearPairInput:
    speed_rpm: float                     # pinyonun devri [d/dk]
    teeth: tuple[int, int]
    quality: int                         # DIN 3961 kalitesi
    materials: tuple[GearMaterial, GearMaterial]
    application_factor: float            # KA
    power_kw: float | None = None        # güç ya da pinyondaki tork, biri dolu
    torque: float | None = None          # [N·mm]
    module: float | None = None          # mn [mm]; None: program seçer
    width: float | None = None           # b [mm]; genişlik ya da genişlik oranı, biri dolu
    width_ratio: float | None = None     # ψ = b/(π·mn)
    application: tuple[str, str] | None = None   # KA tablodan alındıysa (tahrik, iş makinesi)
    helix_angle: float = 0.0             # β
    pinion_hand: str = "right"           # pinyonun helis yönü, right | left; çarkınki tersidir (β = 0 iken etkisiz)
    pressure_angle: float = math.radians(20)     # αn
    profile_shift: Pair = (0.0, 0.0)     # x1, x2; eksen aralığı verildiyse kullanılmaz
    center_distance: float | None = None     # a [mm]
    pinion_shift: float | None = None    # eksen aralığıyla birlikte verilen x1
    tool: Tool = Tool()
    reversing: bool = False              # dişler iki yönde de zorlanıyor
    root_safety: float = 1.4             # SFmin
    flank_safety: float = 1.2            # SHmin
    lubrication: Lubrication = Lubrication()
    factors: GearFactors = GearFactors()
    bore: Pair = (0.0, 0.0)              # göbek deliğinin çapı; 0: deliksiz
    keyway: tuple[bool, bool] = (False, False)   # delikte feder yuvası (DIN 6885)
    project: str = ""                    # yalnız PDF raporunda
    author: str = ""


@dataclass(frozen=True)
class Notice:
    kind: str                            # UYARI | NOT
    code: str                            # dişliye özel olanlarda sonda _1 (pinyon) ya da _2 (çark)
    text: str


@dataclass(frozen=True)
class Geometry:
    module: float                        # mn
    width: float                         # b
    ratio: float                         # u = z2/z1
    transverse_module: float             # mt
    alpha_t: float
    base_helix: float                    # βb
    reference_distance: float            # a_d, kaydırmasız eksen aralığı
    center_distance: float               # a
    alpha_wt: float
    virtual_teeth: Pair                  # zn
    x: Pair
    shift_balance: float | None          # q; yalnız x1'i program böldüyse
    tip_shortening: float                # k [mn'in katı]
    d: Pair
    db: Pair
    dw: Pair
    da: Pair
    df: Pair
    tooth_height: float                  # h
    base_pitch: float                    # pet
    involute_start: Pair                 # L0 [mn'in katı]
    tool_limit: Pair                     # LF [mn'in katı]
    line_length: float                   # Y = N1N2
    tip_reach: Pair                      # L, diş başının kavrama doğrusundaki yeri; kendi teğet noktasından
    contact_start: float                 # sA, N1'den
    contact_end: float                   # sE, N1'den
    eps_alpha: float
    eps_beta: float
    eps_alpha_n: float
    tip_pressure_angle: Pair             # αat
    tip_helix: Pair                      # βa
    tip_thickness: Pair                  # sa
    x_min: Pair


@dataclass(frozen=True)
class Forces:
    torque: float                        # T1
    torque_wheel: float                  # T2
    speed_rpm: Pair                      # n
    speed: float                         # v, taksimat dairesinde çevre hızı [m/s]
    ft: float                            # taksimat dairesinde (mukavemet hesabı)
    ft_w: float                          # yuvarlanma dairesinde (mile etkiyen)
    fr: float
    fa: float
    fn: float
    beta_w: float                        # mil hesabına girilecek helis ve kavrama açısı
    alpha_wn: float


@dataclass(frozen=True)
class LoadFactors:
    k_a: float
    line_load: float                     # w = KA·Ft/b [N/mm]
    xv: float
    k3: float
    k_v_spur: float                      # KV_düz
    k_v_helical: float                   # KV_helis
    k_v: float
    k_h_beta: float
    face_ratio: float                    # g
    face_exponent: float                 # N
    k_f_beta: float
    y_eps: float
    z_eps: float
    k_h_alpha: float
    k_f_alpha: float


@dataclass(frozen=True)
class ToothSection:
    """Diş dibindeki kritik kesit; uzunluklar modülün katı."""
    g: float                             # G
    h: float                             # H
    theta: float
    s_fn: float
    rho_f: float
    tip_diameter: float                  # dan
    tip_angle: float                     # αan
    gamma: float                         # γa
    load_angle: float                    # αF
    h_fa: float
    y_fa: float
    q_s: float
    y_sa: float


@dataclass(frozen=True)
class RootStress:
    tooth: tuple[ToothSection, ToothSection]
    y_fa: Pair
    y_sa: Pair
    y_beta: float
    y_x: Pair
    y_nt: Pair
    y_delta_rel: Pair
    y_r_rel: Pair
    rim: OptionalPair                    # sR, delik (yuva) ile diş dibi arası; deliksiz dişlide None
    corner: tuple[bool, bool]            # feder yuvasının köşesi diş dibine ulaşıyor
    rim_state: tuple[str, str]           # gövdenin durumu: uygun | ince | yetersiz
    y_b: Pair                            # YB
    sigma_f0: Pair
    sigma_f: Pair
    sigma_f_allow: Pair                  # σF_em
    s_f: Pair


@dataclass(frozen=True)
class FlankStress:
    z_h: float
    z_e: float
    z_beta: float
    curvature: Pair                      # ρC, yuvarlanma noktasında
    curvature_b: Pair                    # ρB
    curvature_d: Pair                    # ρD
    m_bd: Pair                           # M1, M2
    z_bd: Pair                           # ZB, ZD
    sigma_star: float                    # σ*, pHlim'in küçüğü
    sigma_clipped: float                 # s
    c_l: float | None                    # viskozite verilmediyse None
    c_v: float | None
    z_l: float
    z_v: float
    reduced_radius: float                # ρred
    rz10: float | None                   # pürüzlülük verilmediyse None
    z_r: float
    z_nt: Pair
    z_w: Pair
    z_x: Pair
    p_h0: float
    p_h: Pair
    p_h_allow: Pair                      # pH_em
    s_h: Pair


@dataclass(frozen=True)
class GearPairResult(Geometry, Forces, LoadFactors, RootStress, FlankStress):
    """Bir modülle yapılan bütün hesabın sonucu."""
    width_ratio: float                   # ψ; girildiyse girilen, yoksa b/(π·mn)
    required_module: Pair                # (dibe göre, yüzeye göre)
    area: Pair                           # deliksiz enine kesit alanı [mm²]
    mass: OptionalPair                   # [kg]; delik ya da yuva diş dibine ulaşıyorsa None
    failures: tuple[str, ...]            # sağlanmayan koşullar, sayılarla
    notices: tuple[Notice, ...]
    status: str                          # UYGUN | YETERSİZ


@dataclass(frozen=True)
class GearDesign:
    inp: GearPairInput
    candidates: tuple[GearPairResult, ...]   # denenen modüller, sırayla
    result: GearPairResult | None            # seçilen; hiçbir modül yetmediyse None
    status: str

"""Kayış-kasnak hesabının veri modelleri. Birimler: mm, N, N·mm, MPa, m/s, kW; açılar rad.

Adı 'pair' olan ikililer hep (küçük kasnak, büyük kasnak) sırasındadır.
"""

from __future__ import annotations

from dataclasses import dataclass

Pair = tuple[float, float]           # (küçük kasnak, büyük kasnak)

FLAT, V, TIMING = "flat", "v", "timing"
TYPE_NAMES = {FLAT: "düz kayış", V: "dar V kayışı", TIMING: "dişli kayış"}
STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"
WARNING = "UYARI"
NOTE = "NOT"


# ------------------------------------------------------------------ girdiler

@dataclass(frozen=True)
class FlatMaterial:
    name: str
    allowable_stress: float              # σem [MPa]
    bending_modulus: float               # Eb [MPa]
    density: float                       # ρ [kg/m³]
    modulus: float | None = None         # E, çekmede [MPa]; yoksa elastik kayma hesaplanmaz
    max_speed: float | None = None       # [m/s]; yoksa denetlenmez
    max_frequency: float | None = None   # eğilme frekansı [1/s]; yoksa denetlenmez
    friction: float | None = None        # μ; elle girilen malzemede yok
    given: bool = False                  # değerleri elle girildi


@dataclass(frozen=True)
class BeltInput:
    """Üç kayış türünün ortak girdileri."""
    speed_rpm: float                     # küçük kasnağın devri [d/dk]
    service_factor: float                # C
    power_kw: float | None = None        # güç ya da küçük kasnaktaki tork, biri dolu
    torque: float | None = None          # [N·mm]
    service: tuple[str, str, float] | None = None    # C tablodan alındıysa (tahrik, iş makinesi, günde saat)
    center_distance: float | None = None     # None: program seçer
    ratio: float | None = None           # istenen büyük / küçük oranı; büyük çap ya da diş sayıları verildiyse None
    given: frozenset[str] = frozenset()  # tasarım dosyasında yazılı alanlar; ötekiler varsayılan
    project: str = ""                    # yalnız PDF raporunda
    author: str = ""


@dataclass(frozen=True, kw_only=True)
class FlatInput(BeltInput):
    material: FlatMaterial
    friction: float                      # μ
    thickness: float                     # s
    small_diameter: float
    large_diameter: float | None = None
    width: float | None = None           # b; None: program seçer
    crossed: bool = False
    type: str = FLAT


@dataclass(frozen=True, kw_only=True)
class VInput(BeltInput):
    profile: str | None = None           # None: program seçer (çapta ve kayış sayısında da)
    small_diameter: float | None = None
    large_diameter: float | None = None
    belts: int | None = None
    max_belts: int = 5
    belt_length: float | None = None     # eldeki kayışın etken boyu
    type: str = V


@dataclass(frozen=True, kw_only=True)
class TimingInput(BeltInput):
    pitch: str | None = None             # None: program seçer (diş sayılarında ve genişlikte de)
    teeth: tuple[int, int] | None = None
    width: float | None = None
    belt_teeth: int | None = None        # eldeki kayışın diş sayısı
    type: str = TIMING


# ------------------------------------------------------------------ sonuçlar

@dataclass(frozen=True)
class Notice:
    kind: str                            # UYARI | NOT
    code: str
    text: str


@dataclass(frozen=True)
class Drive:
    """Kuvvetlerden önce bilinenler: geometri ve hız."""
    diameter: Pair
    center_distance: float               # a
    wrap: Pair                           # β1, β2
    length: float                        # L
    speed: float                         # V
    start_distance: float                # standart boy aranırken başlanan a0; boy serbestse a
    min_distance: float                  # a bundan büyük olmalı


@dataclass(frozen=True)
class BeltResult(Drive):
    """Bir denemenin bütün hesabı; kuvvetler hesap gücüyledir, V kayışında bütün kayışların toplamıdır."""
    size: str                            # kesit ya da hatve; düz kayışta malzeme adı
    ratio: float                         # n1/n2
    rpm: Pair
    torque: Pair                         # T1, T2
    service_factor: float                # C
    power: float                         # P [kW]
    design_power: float                  # Ph = C·P [kW]
    ft: float                            # çevre kuvveti
    tight: float                         # F1, gergin kol (santrifüj payı düşülmüş)
    slack: float                         # F2, gevşek kol
    belt_mass: float                     # qt [kg/m]
    centrifugal: float                   # Fs
    pretension: float                    # F0, dururken bir koldaki çekme
    shaft_force: float                   # Fr, çalışırken mile gelen
    shaft_force_static: float            # Fr0, dururken
    shaft_angle: float                   # δ, Fr'nin merkez doğrusundan sapması
    force_factor: Pair                   # mil programındaki k
    span: float                          # Lt, serbest kol boyu
    span_frequency: float                # fkol [Hz]
    bend_frequency: float                # fb [1/s]
    capacity: float                      # [kW]
    failures: tuple[str, ...]            # sağlanmayan koşullar, sayılarıyla
    notices: tuple[Notice, ...]
    status: str


@dataclass(frozen=True)
class FlatResult(BeltResult):
    width: float                         # b
    required_width: float | None         # None: bu çapta ve hızda hiçbir genişlik yetmez
    sigma_bend: float                    # σe
    sigma_centrifugal: float             # σs
    sigma_tight: float                   # σ1
    sigma_total: float                   # σtop
    sigma_allow: float                   # σem
    sigma_available: float               # σ_pay = σem − σe − σs
    tension_ratio: float                 # m = e^(μ·β1)
    friction: float
    creep: float | None                  # ψ
    speed_limit: float                   # Vlim: santrifüj yüzünden güç iletilemeyen hız
    speed_optimum: float                 # Vopt: gücün en büyük olduğu hız


@dataclass(frozen=True)
class VResult(BeltResult):
    belts: int                           # z
    belts_required: float
    belt_power: float                    # P1 [kW]
    wrap_factor: float                   # C1
    length_factor: float                 # C3
    tension_ratio: float                 # m = 5^(β1/180°)
    face_width: float                    # B, kasnak genişliği


@dataclass(frozen=True)
class TimingResult(BeltResult):
    teeth: tuple[int, int]
    belt_teeth: int                      # zb
    teeth_in_mesh: int                   # ze
    mesh_factor: float                   # kz
    width_factor: float                  # kw
    width: float                         # b
    min_teeth: int | None                # tablodaki zmin; None: bu hatve ve devir için yok


@dataclass(frozen=True)
class Candidate:
    """Bir deneme; hesaplanamadıysa result None, problem nedenin kodudur."""
    size: str
    small: float                         # çap; dişli kayışta diş sayısı
    large: float | None                  # büyük kasnak seçilemediyse None
    result: BeltResult | None = None
    problem: str | None = None
    ok: bool = False                     # seçilebilir
    reason: str = ""                     # seçilemiyorsa kısaca nedeni


@dataclass(frozen=True)
class BeltDesign:
    inp: BeltInput
    candidates: tuple[Candidate, ...]
    result: BeltResult | None            # seçim yoksa None
    status: str

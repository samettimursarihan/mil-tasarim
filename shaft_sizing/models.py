"""Veri modelleri. Tüm büyüklükler SI birimlerindedir (m, N, N·m, Pa, rad, rad/s, W)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

# Eksenler: x mil boyunca sağa, y yukarı, z mile sol uçtan bakınca sağa. Açılar sol uçtan bakınca
# yukarıdan başlar ve saat yönünde artar: 0 üst, 90° sağ, 180° alt, 270° sol.


@dataclass(frozen=True)
class GearInput:
    x: float                 # konum [m]
    pitch_diameter: float    # taksimat çapı [m]
    pressure_angle: float    # kavrama açısı [rad]; helis dişlide normal kesitteki açı α_n
    helix_angle: float = 0.0     # β [rad]; 0: düz dişli
    hand: str = "right"          # helis yönü: 'right' | 'left'
    mesh_angle: float = 0.0      # karşı dişlinin dokunduğu yer θ [rad]

    kind: ClassVar[str] = "gear"


@dataclass(frozen=True)
class PulleyInput:
    x: float                 # konum [m]
    diameter: float          # [m]
    force_factor: float      # k = (S1 + S2)/(S1 − S2)
    pull_angle: float = 0.0  # kayışın mili çektiği yön ψ [rad]

    kind: ClassVar[str] = "pulley"


@dataclass(frozen=True)
class CouplingInput:
    x: float                 # konum [m]

    kind: ClassVar[str] = "coupling"


ElementInput = GearInput | PulleyInput | CouplingInput


@dataclass(frozen=True)
class ExtraLoadInput:
    """Mil ekseninde etkiyen ek kuvvet [N]: fy yukarı, fz sağa (sol uçtan bakınca), fa mil boyunca sağa artı."""
    name: str
    x: float                 # [m]
    fy: float = 0.0
    fz: float = 0.0
    fa: float = 0.0


@dataclass(frozen=True)
class FatigueMaterial:
    fatigue_strength: float      # σ_eD, eğilme tam değişken sürekli mukavemet [Pa]
    bending_yield: float         # σ_eAk, eğilme akma sınırı [Pa]
    tensile_strength: float      # Rm [Pa]
    shear_allowable: float       # τ_em, ön çap için emniyetli kayma gerilmesi [Pa]


@dataclass(frozen=True)
class ShaftStep:
    start: float                 # [m]
    end: float                   # [m]
    diameter: float              # [m]


@dataclass(frozen=True)
class NotchSection:
    name: str
    x: float                     # [m]
    notch: str                   # çentik türü (serbest metin; βk otomatikse notch.NOTCH_KINDS'ten biri)
    beta_k: float | None         # çentik etki faktörü; None: program hesaplar (otomatik)
    alpha_k: float | None = None # βk αk/ηk'den hesaplandıysa
    eta_k: float | None = None
    radius: float | None = None  # otomatik βk'li kademede yuvarlatma yarıçapı, cad.fillets'ten [m]

    @property
    def auto(self) -> bool:
        return self.beta_k is None


@dataclass(frozen=True)
class FatigueInput:
    material: FatigueMaterial
    surface: str                 # b1 tablosu anahtarı (ör. 'ince_talas')
    steps: tuple[ShaftStep, ...]
    sections: tuple[NotchSection, ...]
    torque_ratio: float = 1.0    # R = Tmin/Tmax; 1: sabit, 0: dur-kalk, −1: ters dönen burulma


@dataclass(frozen=True)
class BearingSpec:
    """Katalogdaki rulman."""
    name: str
    bore: float                  # d [m]
    outer: float                 # D [m]
    width: float                 # B [m]
    dynamic_load: float          # C [N]
    static_load: float           # C0 [N]
    f0: float | None = None      # bileşik yük katsayısı; yalnız eksenel yük varsa gerekir
    kind: str = "ball"           # 'ball' sabit bilyalı | 'roller' silindirik makaralı (NU)


@dataclass(frozen=True)
class BearingDesignInput:
    life_hours: float            # hedef ömür Lh [saat]
    catalog: tuple[BearingSpec, ...]                # bilyalı rulmanlar
    catalog_path: str
    free_bearing: str = "ball"                      # serbest yatağın rulman türü: 'ball' | 'roller'
    roller_catalog: tuple[BearingSpec, ...] = ()    # silindirik makaralı rulmanlar


_ELEMENT_INDEX = {"gear": 0, "coupling": 1, 1: 0, 2: 1}     # bağlantının yeri → elemanın indeksi


@dataclass(frozen=True)
class KeyInput:
    name: str
    location: str | int          # elemanın sırası 1 | 2; eski biçimde 'gear' (1) | 'coupling' (2)
    hub_width: float             # göbek genişliği [m]
    form: str                    # 'A' | 'B'
    p_shaft_allow: float         # [Pa]
    p_hub_allow: float           # [Pa]
    tau_allow: float             # [Pa]

    @property
    def element_index(self) -> int:
        return _ELEMENT_INDEX[self.location]


@dataclass(frozen=True)
class PressFitInput:
    name: str
    location: str | int          # KeyInput'taki gibi
    hub_width: float             # b [m]
    hub_outer: float             # göbeğin dış çapı D_G [m]
    friction: float              # μ
    slip_safety: float           # kaymaya karşı istenen emniyet k
    hub_yield: float             # göbeğin akma sınırı [Pa]
    fit: str | None = None       # 'H7/r6' … 'H7/z6'; None: program seçer
    yield_safety: float = 1.2    # göbekte ve milde istenen akma emniyeti
    rz_shaft: float = 6.3e-6     # yüzey pürüzlülükleri Rz [m]
    rz_hub: float = 10e-6
    hub_e: float = 210e9         # E_G [Pa]
    hub_poisson: float = 0.3     # ν_G
    hub_density: float = 7850.0  # ρ_G [kg/m³]
    hub_expansion: float = 12e-6 # ısıl genleşme α_G [1/K]

    @property
    def element_index(self) -> int:
        return _ELEMENT_INDEX[self.location]


@dataclass(frozen=True)
class SplineInput:
    """Kamalı mil. Elemanın oturduğu kademenin çapı kamaların dış çapıdır; kamalar kademe boyunca açılır."""
    name: str
    location: str | int          # eski biçimde 'gear' | 'coupling', yeni biçimde elemanın sırası 1 | 2
    hub_width: float             # göbek genişliği b [m]
    p_allow: float               # yan yüzeyde izin verilen basınç p_em [Pa]
    centering: str = "inner"     # 'inner' içten | 'side' yandan

    @property
    def element_index(self) -> int:
        return _ELEMENT_INDEX[self.location]


@dataclass(frozen=True)
class FilletInput:
    x: float                     # kademe geçişinin konumu [m]
    radius: float                # r [m]


@dataclass(frozen=True)
class CadInput:
    fillets: tuple[FilletInput, ...] = ()
    chamfer: float = 0.0         # mil uçlarındaki 45° pah [m]
    density: float = 7850.0      # [kg/m³]
    project: str = ""            # PDF kapağı
    author: str = ""
    sources: tuple[str, ...] = ()       # PDF: kaynaklar
    assumptions: tuple[str, ...] = ()   # PDF: kullanıcı kabulleri


@dataclass(frozen=True)
class StiffnessInput:
    masses: tuple[float, float]      # elemanların kütleleri [kg]
    e_modulus: float = 210e9         # [Pa]
    g_modulus: float = 81e9          # [Pa]
    density: float = 7850.0          # [kg/m³]
    density_source: str = "varsayılan"   # raporda yazılır
    deflection_ratio: float = 0.0005 # sehim sınırı / yataklar arası uzaklık
    slope_limit: float = 0.001       # [rad]
    twist_limit: float = 0.005       # [rad/m], yalnız uyarı
    critical_low: float = 0.85       # yasak n/n_kr bölgesi
    critical_high: float = 1.25
    shear_deformation: bool = True   # False: basit kiriş teorisi


@dataclass(frozen=True)
class ShaftInput:
    power: float             # [W]
    omega: float             # açısal hız [rad/s]
    bearing_a_x: float       # [m]
    bearing_b_x: float       # [m]
    elements: tuple[ElementInput, ElementInput]
    yield_strength: float    # Re [Pa]
    safety_factor: float     # S [-]
    fatigue: FatigueInput | None = None   # 2. aşama (isteğe bağlı)
    bearing_design: BearingDesignInput | None = None   # 3. aşama (isteğe bağlı)
    keys: tuple[KeyInput, ...] = ()                    # 3. aşama (isteğe bağlı)
    press_fits: tuple[PressFitInput, ...] = ()         # 3. aşama (isteğe bağlı)
    splines: tuple[SplineInput, ...] = ()              # 3. aşama (isteğe bağlı); bir elemanda tek bağlantı olur
    cad: CadInput | None = None                        # 4. aşama (isteğe bağlı)
    stiffness: StiffnessInput | None = None            # 5. aşama (isteğe bağlı)
    bearings_swapped: bool = False                     # girdide A yatağı B'nin sağındaydı
    rotation: int = 1        # sol uçtan bakınca dönüş: +1 saat yönü, −1 tersi
    power_input: int = 2     # gücü mile veren eleman: 1 | 2
    locating: str = "A"      # eksenel kuvveti alan sabit yatak (yataklar sıralandıktan sonraki adı)
    extra_loads: tuple[ExtraLoadInput, ...] = ()

    def _first(self, kind: str) -> ElementInput | None:
        return next((e for e in self.elements if e.kind == kind), None)

    @property
    def gear(self) -> GearInput | None:
        """İlk dişli; dişli yoksa None."""
        return self._first("gear")

    @property
    def coupling(self) -> CouplingInput | None:
        """İlk kaplin; kaplin yoksa None."""
        return self._first("coupling")

    @property
    def torque_ratio(self) -> float:
        return self.fatigue.torque_ratio if self.fatigue is not None else 1.0

    @property
    def locating_x(self) -> float:
        return self.bearing_a_x if self.locating == "A" else self.bearing_b_x

    @property
    def free_bearing(self) -> str:
        """Eksenel yönde serbest yatağın adı."""
        return "B" if self.locating == "A" else "A"

    @property
    def basic(self) -> bool:
        """Temel düzen: 1. eleman düz dişli (kavrama yeri 0), 2. eleman kaplin, saat yönü, gücü 2. eleman verir,
        sabit yatak seçilmemiş, ek kuvvet yok. Bu düzende rapor ve grafikler sade kalır."""
        first, second = self.elements
        return (first.kind == "gear" and second.kind == "coupling" and first.helix_angle == 0
                and first.mesh_angle == 0 and self.rotation == 1 and self.power_input == 2
                and self.locating == ("B" if self.bearings_swapped else "A") and not self.extra_loads)


@dataclass(frozen=True)
class PointForce:
    """Tekil kuvvet [N]. fy: düşey düzlem, fz: yatay düzlem, fx: eksenel (sağa artı).

    my, mz: eksenel kuvvetin eksenden kaçık etkimesinden, düşey ve yatay düzlemdeki eğilme momentinde
    x noktasında oluşan sıçrama ΔM [N·m]: M(x⁺) = M(x⁻) + ΔM.
    """
    x: float
    fy: float
    fz: float
    label: str
    fx: float = 0.0
    my: float = 0.0
    mz: float = 0.0


@dataclass(frozen=True)
class PointTorque:
    """Mile etkiyen dış tork [N·m] (eksen etrafında, işaretli)."""
    x: float
    torque: float
    label: str


@dataclass(frozen=True)
class Reactions:
    """Bir yatağın tepkileri [N]."""
    ry: float   # düşey düzlem
    rz: float   # yatay düzlem

    @property
    def resultant(self) -> float:
        return float(np.hypot(self.ry, self.rz))


@dataclass(frozen=True)
class Distributions:
    """Mil boyunca dağılımlar.

    Süreksizlik noktaları dizide iki kez bulunur: önce sol limit (x⁻), sonra sağ
    limit (x⁺). `side` dizisi her örnek için -1 (sol), +1 (sağ) veya 0 (sürekli
    nokta) değerini taşır.
    """
    x: np.ndarray
    side: np.ndarray
    shear_y: np.ndarray
    shear_z: np.ndarray
    moment_y: np.ndarray     # düşey düzlemdeki kuvvetlerin oluşturduğu moment
    moment_z: np.ndarray     # yatay düzlemdeki kuvvetlerin oluşturduğu moment
    torque: np.ndarray
    axial: np.ndarray        # iç eksenel kuvvet N, çekme artı

    @property
    def moment_resultant(self) -> np.ndarray:
        return np.hypot(self.moment_y, self.moment_z)


@dataclass(frozen=True)
class CriticalSection:
    x: float
    side: int                # -1: x⁻, +1: x⁺, 0: sürekli nokta
    moment: float            # bileşke eğilme momenti [N·m]
    torque: float            # iç tork [N·m]
    equivalent: float        # sqrt(4M² + 3T²) [N·m]; N ≠ 0 ise M yerine M + |N|·d/8
    axial: float = 0.0       # N [N]
    ratio: float = 1.0       # hangi yük durumu


@dataclass(frozen=True)
class LoadCase:
    """r = T/T_max oranındaki yük durumu; bütün kuvvetler, tepkiler ve dağılımlar."""
    ratio: float
    forces: list[PointForce]
    torques: list[PointTorque]
    reaction_a: Reactions
    reaction_b: Reactions
    locating_x: float        # eksenel kuvveti alan yatağın konumu [m]
    axial_reaction: float    # o yatağın eksenel tepkisi −ΣFx [N]
    distributions: Distributions
    max_moment: float
    max_moment_x: float
    max_moment_side: int


@dataclass(frozen=True)
class ElementForces:
    """Bir elemanın iletilen en büyük torktaki kuvvetleri [N]; kaplinde hepsi 0."""
    tangential: float = 0.0  # Ft
    radial: float = 0.0      # Fr
    axial: float = 0.0       # Fa (büyüklük)
    belt: float = 0.0        # kasnakta kayış ya da zincirin mil kuvveti


@dataclass(frozen=True)
class ShaftResult:
    """forces, torques, tepkiler ve dağılımlar tam torktaki (r = 1) durumundur; max_moment, critical ve
    min_diameter bütün yük durumlarının en elverişsizidir."""
    torque: float
    element_forces: tuple[ElementForces, ElementForces]
    cases: tuple[LoadCase, ...]      # ilk durum r = 1
    max_moment: float
    max_moment_x: float
    max_moment_ratio: float
    critical: CriticalSection
    min_diameter: float

    @property
    def tangential_force(self) -> float:
        """İlk dişlinin Ft'si; dişli yoksa 0."""
        return next((f.tangential for f in self.element_forces if f.tangential), 0.0)

    @property
    def radial_force(self) -> float:
        return next((f.radial for f in self.element_forces if f.radial), 0.0)

    @property
    def forces(self) -> list[PointForce]:
        return self.cases[0].forces

    @property
    def torques(self) -> list[PointTorque]:
        return self.cases[0].torques

    @property
    def reaction_a(self) -> Reactions:
        return self.cases[0].reaction_a

    @property
    def reaction_b(self) -> Reactions:
        return self.cases[0].reaction_b

    @property
    def distributions(self) -> Distributions:
        return self.cases[0].distributions

    @property
    def has_axial(self) -> bool:
        """Herhangi bir durumda milde eksenel kuvvet var mı?"""
        return any(np.any(c.distributions.axial != 0) for c in self.cases)

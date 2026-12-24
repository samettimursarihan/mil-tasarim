"""Veri modelleri. Tüm büyüklükler SI birimlerindedir (m, N, N·m, Pa, rad, rad/s, W)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class GearInput:
    x: float                 # konum [m]
    pitch_diameter: float    # taksimat çapı [m]
    pressure_angle: float    # kavrama açısı [rad]


@dataclass(frozen=True)
class CouplingInput:
    x: float                 # konum [m]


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
    notch: str                   # çentik türü (serbest metin)
    beta_k: float                # çentik etki faktörü
    alpha_k: float | None = None # βk αk/ηk'den hesaplandıysa
    eta_k: float | None = None


@dataclass(frozen=True)
class FatigueInput:
    material: FatigueMaterial
    surface: str                 # b1 tablosu anahtarı (ör. 'ince_talas')
    steps: tuple[ShaftStep, ...]
    sections: tuple[NotchSection, ...]
    torque_ratio: float = 1.0    # R = Tmin/Tmax; 1: sabit, 0: dur-kalk, −1: ters dönen burulma


@dataclass(frozen=True)
class BearingSpec:
    """Katalogdaki sabit bilyalı rulman."""
    name: str
    bore: float                  # d [m]
    outer: float                 # D [m]
    width: float                 # B [m]
    dynamic_load: float          # C [N]
    static_load: float           # C0 [N]


@dataclass(frozen=True)
class BearingDesignInput:
    life_hours: float            # hedef ömür Lh [saat]
    catalog: tuple[BearingSpec, ...]
    catalog_path: str


@dataclass(frozen=True)
class KeyInput:
    name: str
    location: str                # 'gear' | 'coupling'
    hub_width: float             # göbek genişliği [m]
    form: str                    # 'A' | 'B'
    p_shaft_allow: float         # [Pa]
    p_hub_allow: float           # [Pa]
    tau_allow: float             # [Pa]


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
    gear_mass: float                 # dişli kütlesi [kg]
    coupling_mass: float             # kaplin kütlesi [kg]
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
    gear: GearInput
    coupling: CouplingInput
    yield_strength: float    # Re [Pa]
    safety_factor: float     # S [-]
    fatigue: FatigueInput | None = None   # 2. aşama (isteğe bağlı)
    bearing_design: BearingDesignInput | None = None   # 3. aşama (isteğe bağlı)
    keys: tuple[KeyInput, ...] = ()                    # 3. aşama (isteğe bağlı)
    cad: CadInput | None = None                        # 4. aşama (isteğe bağlı)
    stiffness: StiffnessInput | None = None            # 5. aşama (isteğe bağlı)
    bearings_swapped: bool = False                     # girdide A yatağı B'nin sağındaydı


@dataclass(frozen=True)
class PointForce:
    """Mile dik tekil kuvvet. fy: düşey düzlem, fz: yatay düzlem [N]."""
    x: float
    fy: float
    fz: float
    label: str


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

    @property
    def moment_resultant(self) -> np.ndarray:
        return np.hypot(self.moment_y, self.moment_z)


@dataclass(frozen=True)
class CriticalSection:
    x: float
    side: int                # -1: x⁻, +1: x⁺, 0: sürekli nokta
    moment: float            # bileşke eğilme momenti [N·m]
    torque: float            # iç tork [N·m]
    equivalent: float        # sqrt(4M² + 3T²) [N·m]


@dataclass(frozen=True)
class ShaftResult:
    torque: float
    tangential_force: float
    radial_force: float
    forces: list[PointForce]
    torques: list[PointTorque]
    reaction_a: Reactions
    reaction_b: Reactions
    distributions: Distributions
    max_moment: float
    max_moment_x: float
    critical: CriticalSection
    min_diameter: float

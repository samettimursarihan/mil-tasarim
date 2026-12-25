"""Çentik etki faktörü βk'nin DIN 743-2'ye göre hesabı. Ekrana yazmaz.

Ölçüler SI birimindedir (m, Pa). DIN formülleri mm ve MPa ile yazıldığından çevirme burada yapılır.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .fatigue_tables import ascii_key

KIND_STEP, KIND_KEYWAY, KIND_PRESS, KIND_SPLINE = "kademe", "feder yuvası", "sıkı geçme", "kamalı mil"
NOTCH_KINDS = (KIND_STEP, KIND_KEYWAY, KIND_PRESS, KIND_SPLINE)

PHI_LIMIT = 0.67             # d/D bundan büyükse φ hesaba girer
MIN_R_T, MAX_D_RATIO = 0.03, 0.98     # αk formüllerinin geçerlilik sınırları: r/t, d/D
RATIO_TOL = 1e-9

# βk = katsayı·(Rm/1000)^üs (eğilme ve çekme); βk_b = çarpan·βk_e + ek (burulma)
KEYWAY_COEFFICIENTS = (3.0, 0.38, 0.56, 0.1)
PRESS_COEFFICIENTS = (2.7, 0.43, 0.65, 0.0)
# Kamalı mil, gerilme iç çapla: βk_b = exp(katsayı·Rm²), βk_e = 1 + pay·(βk_b − 1); Rm [MPa]
SPLINE_COEFFICIENTS = (4.2e-7, 0.45)


def normalize_notch(name: str) -> str | None:
    """Çentik adını NOTCH_KINDS'teki yazılışına çevirir ('FEDER YUVASI', 'siki gecme' → ...). Bilinmiyorsa None."""
    return next((kind for kind in NOTCH_KINDS if ascii_key(kind) == ascii_key(name)), None)


@dataclass(frozen=True)
class StepNotch:
    """Yuvarlatılmış kademe geçişinin ara değerleri. G' [1/mm]."""
    d: float                 # küçük çap [m]
    big: float               # büyük çap D [m]
    r: float                 # yuvarlatma yarıçapı [m]
    alpha_bending: float     # αk_e
    alpha_axial: float       # αk_ç
    alpha_torsion: float     # αk_b
    phi: float
    gradient: float          # G'_e, eğilme ve çekme
    gradient_torsion: float  # G'_b
    support: float           # n_e, eğilme ve çekme
    support_torsion: float   # n_b

    @property
    def t(self) -> float:
        return (self.big - self.d) / 2.0

    @property
    def r_t_low(self) -> bool:
        return self.r / self.t < MIN_R_T - RATIO_TOL

    @property
    def d_ratio_high(self) -> bool:
        return self.d / self.big > MAX_D_RATIO + RATIO_TOL


@dataclass(frozen=True)
class NotchFactors:
    """βk'nin eğilme, çekme ve burulma değerleri."""
    bending: float
    axial: float
    torsion: float
    kind: str = ""
    step: StepNotch | None = None       # yalnız kademede

    def amplitude(self, sigma_bending: float, sigma_axial: float, sigma_torsion: float) -> float:
        """σ_vg,k = √((βk_e·σ_eg + βk_ç·σ_çg)² + 3·(βk_b·τ_bg)²); sigma_torsion = √3·τ_bg."""
        return math.hypot(self.bending * sigma_bending + self.axial * sigma_axial, self.torsion * sigma_torsion)


def support_factor(gradient: float, yield_strength: float) -> float:
    """n = 1 + √G'·10^−(0,33 + Re/712); G' [1/mm], Re [Pa]."""
    return 1.0 + math.sqrt(gradient) * 10.0 ** -(0.33 + yield_strength / 1e6 / 712.0)


def step_factors(d1: float, d2: float, radius: float, yield_strength: float) -> NotchFactors:
    """Çapları d1 ve d2 olan kademe geçişi: βk = αk/n."""
    d, big, r = min(d1, d2) * 1e3, max(d1, d2) * 1e3, radius * 1e3      # [mm]
    t = (big - d) / 2.0
    r_t, r_d = r / t, r / d
    curve = r_d * (1.0 + 2.0 * r_d) ** 2
    alpha_e = 1.0 + 1.0 / math.sqrt(0.62 * r_t + 11.6 * curve + 0.2 * r_t**3 * d / big)
    alpha_c = 1.0 + 1.0 / math.sqrt(0.62 * r_t + 7.0 * curve)
    alpha_b = 1.0 + 1.0 / math.sqrt(3.4 * r_t + 38.0 * curve + r_t**2 * d / big)
    phi = 1.0 / (4.0 * math.sqrt(t / r) + 2.0) if d / big > PHI_LIMIT + RATIO_TOL else 0.0
    gradient, gradient_b = 2.3 * (1.0 + phi) / r, 1.15 / r
    n, n_b = support_factor(gradient, yield_strength), support_factor(gradient_b, yield_strength)
    return NotchFactors(
        bending=max(1.0, alpha_e / n),
        axial=max(1.0, alpha_c / n),
        torsion=max(1.0, alpha_b / n_b),
        kind=KIND_STEP,
        step=StepNotch(d * 1e-3, big * 1e-3, radius, alpha_e, alpha_c, alpha_b, phi, gradient, gradient_b, n, n_b))


def strength_factors(kind: str, tensile_strength: float) -> NotchFactors:
    """Feder yuvası, sıkı geçme ve kamalı mil: βk yalnız çekme dayanımına bağlıdır."""
    if kind == KIND_SPLINE:
        power, share = SPLINE_COEFFICIENTS
        torsion = math.exp(power * (tensile_strength / 1e6) ** 2)
        bending = 1.0 + share * (torsion - 1.0)
        return NotchFactors(bending, bending, torsion, kind)
    factor, exponent, share, extra = KEYWAY_COEFFICIENTS if kind == KIND_KEYWAY else PRESS_COEFFICIENTS
    bending = factor * (tensile_strength / 1e9) ** exponent
    torsion = share * bending + extra
    return NotchFactors(max(1.0, bending), max(1.0, bending), max(1.0, torsion), kind)

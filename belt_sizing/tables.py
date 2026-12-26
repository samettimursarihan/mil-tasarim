"""Kayış-kasnak hesabının tabloları: işletme faktörü, standart ölçüler, dar V ve dişli kayış değerleri, seçim diyagramları."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .models import FlatMaterial

MATERIALS_PATH = Path(__file__).resolve().parent / "data" / "flat_belts.yaml"

# ------------------------------------------------------------------ işletme faktörü C

HOUR_LIMITS = (10, 16)                   # günde saat: ≤ 10, ≤ 16, > 16
SERVICE_FACTORS: dict[str, dict[str, tuple[float, float, float]]] = {      # tahrik → iş makinesi → saat grubu
    "normal kalkış": {"hafif": (1.1, 1.1, 1.2), "normal": (1.1, 1.2, 1.3), "ağır": (1.2, 1.3, 1.4),
                      "çok ağır": (1.3, 1.4, 1.5)},
    "ağır kalkış": {"hafif": (1.1, 1.2, 1.3), "normal": (1.2, 1.3, 1.4), "ağır": (1.4, 1.5, 1.6),
                    "çok ağır": (1.5, 1.6, 1.8)},
}
DRIVERS = tuple(SERVICE_FACTORS)
MACHINES = tuple(SERVICE_FACTORS["normal kalkış"])
TIMING_SERVICE = 1.4                     # dişli kayışta tablo değeri bununla çarpılır


def service_factor(driver: str, machine: str, hours: float) -> float:
    return SERVICE_FACTORS[driver][machine][sum(hours > limit for limit in HOUR_LIMITS)]


# ------------------------------------------------------------------ standart ölçüler [mm]

DIAMETERS = (63, 71, 80, 90, 100, 112, 125, 140, 160, 180, 200, 224, 250, 280, 315, 355, 400, 450, 500, 560, 630, 710,
             800, 900, 1000, 1120, 1250, 1400, 1600, 1800, 2000)          # R20
FLAT_DIAMETERS = (40, 50, *DIAMETERS)
FLAT_WIDTHS = (16, 20, 25, 32, 40, 50, 63, 71, 80, 90, 100, 112, 125, 140, 160, 180, 200, 224, 250, 280, 315, 355, 400,
               450, 500)


@lru_cache(maxsize=1)
def flat_materials() -> dict[str, FlatMaterial]:
    """Düz kayış malzemeleri: ad → malzeme (dosyadaki sırayla)."""
    with MATERIALS_PATH.open(encoding="utf-8") as fh:
        rows = yaml.safe_load(fh)["materials"]
    return {r["name"]: FlatMaterial(r["name"], r["stress"], r["eb"], r["rho"], r.get("e"), r["v_max"], r["f_max"], r["mu"])
            for r in rows}


# ------------------------------------------------------------------ dar V kayışı

@dataclass(frozen=True)
class VProfile:
    name: str
    k: tuple[float, float, float, float]     # güç bağıntısının k1…k4'ü
    diameters: tuple[float, float]           # kasnak çapının sınırları
    mass: float                              # q [kg/m], bir kayış
    spacing: float                           # e, yivlerin aralığı
    edge: float                              # f, son yivden kenara
    groove: float                            # c, etken çaptan dış çapa
    lengths: dict[int, float]                # etken boy → C3

    @property
    def pulleys(self) -> tuple[int, ...]:
        """Kesitin standart kasnak çapları."""
        return tuple(d for d in DIAMETERS if self.diameters[0] <= d <= self.diameters[1])


V_MAX_SPEED = 42.0                       # [m/s]
V_MAX_FREQUENCY = 100.0                  # [1/s]
V_LENGTHS = (630, 710, 800, 900, 1000, 1120, 1250, 1400, 1600, 1800, 2000, 2240, 2500, 2800, 3150, 3550, 4000, 4500, 5000,
             5600, 6300, 7100, 8000, 9000, 10000, 11200, 12500)
# φ, güç bağıntısının oran çarpanı: (d2/d1 bundan küçükse, φ)
RATIO_FACTORS = ((1.01, 0.0), (1.06, 0.0095), (1.27, 0.0614), (1.58, 0.0872), (math.inf, 0.1071))


def _lengths(first: int, *factors: float) -> dict[int, float]:
    start = V_LENGTHS.index(first)
    return dict(zip(V_LENGTHS[start:start + len(factors)], factors, strict=True))


PROFILES = {p.name: p for p in (
    VProfile("SPZ", (0.70991, 28.773, 6.8435e-5, 0.10281), (63, 630), 0.074, 12, 8, 2,
             _lengths(630, 0.82, 0.84, 0.86, 0.88, 0.90, 0.93, 0.94, 0.96, 1, 1.01, 1.02, 1.05, 1.07, 1.09, 1.11, 1.13)),
    VProfile("SPA", (1.1869, 66.858, 1.1578e-4, 0.16815), (90, 800), 0.123, 15, 10, 2.8,
             _lengths(800, 0.81, 0.83, 0.85, 0.87, 0.89, 0.91, 0.93, 0.95, 0.96, 0.98, 1, 1.02, 1.04, 1.06, 1.08, 1.09)),
    VProfile("SPB", (1.9181, 147.15, 1.8936e-4, 0.26536), (140, 1120), 0.195, 19, 12.5, 3.5,
             _lengths(1250, 0.82, 0.84, 0.86, 0.88, 0.90, 0.92, 0.94, 0.96, 0.98, 1, 1.02, 1.04, 1.06, 1.08, 1.10, 1.12,
                      1.14)),
    VProfile("SPC", (3.5153, 399.64, 3.502e-4, 0.4743), (224, 2000), 0.377, 25.5, 17, 4.8,
             _lengths(2240, 0.83, 0.86, 0.88, 0.90, 0.92, 0.94, 0.96, 0.98, 1, 1.02, 1.04, 1.06, 1.08, 1.10, 1.12, 1.14)),
)}


def ratio_factor(ratio: float) -> float:
    """φ"""
    return next(value for limit, value in RATIO_FACTORS if ratio < limit)


# ------------------------------------------------------------------ dişli kayış

SPEED_LIMITS = (900, 1200, 1800, 3600, 4800)         # zmin sütunları: n1 bundan küçükken


@dataclass(frozen=True)
class TimingPitch:
    name: str
    pitch: float                             # p
    base_width: float                        # b0
    tension: float                           # Ta [N]
    mass: float                              # mb [kg/m], b0 genişliğinde
    max_speed: float                         # Vmax [m/s]
    widths: tuple[float, ...]
    min_teeth: tuple[int | None, ...]        # SPEED_LIMITS sırasıyla
    belts: tuple[int, ...]                   # standart kayışların diş sayıları


PITCHES = {p.name: p for p in (
    TimingPitch("XL", 5.08, 9.5, 50.17, 0.022, 50, (6.4, 7.9, 9.5), (10, 10, 12, 12, 15), tuple(range(30, 131, 5))),
    TimingPitch("L", 9.525, 25.4, 244.46, 0.095, 40, (12.7, 19.1, 25.4), (12, 12, 14, 16, 18),
                (33, 40, 50, 56, 60, 64, 68, 72, 76, 80, 86, 92, 98, 104, 112, 120, 128, 136, 144, 160)),
    TimingPitch("H", 12.7, 76.2, 2100.85, 0.448, 40, (19.1, 25.4, 38.1, 50.8, 76.2), (14, 16, 18, 20, 22),
                (48, 54, 60, 66, 72, 78, 84, 90, 96, 102, 108, 114, 120, 126, 132, 140, 150, 160, 170, 180, 200, 220, 250,
                 280, 340)),
    TimingPitch("XH", 22.225, 101.6, 4048.9, 1.484, 30, (50.8, 76.2, 101.6), (22, 24, 26, 30, None),
                (58, 64, 72, 80, 88, 96, 112, 128, 144, 160, 176, 200)),
    TimingPitch("XXH", 31.75, 127, 6398.03, 2.473, 30, (50.8, 76.2, 101.6, 127), (22, 24, 26, None, None),
                (56, 64, 72, 80, 96, 112, 128, 144)),
)}
PULLEY_TEETH = (10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 25, 28, 32, 36, 40, 48, 60)      # program seçerken denenen z1


def min_teeth(pitch: str, speed_rpm: float) -> int | None:
    """zmin; bu hatve ve devir için tabloda yoksa None."""
    column = sum(speed_rpm >= limit for limit in SPEED_LIMITS)
    return PITCHES[pitch].min_teeth[column] if column < len(SPEED_LIMITS) else None


# ------------------------------------------------------------------ seçim diyagramları

# Komşu kesitler (hatveler) arasındaki sınır, (n1 [d/dk], Ph [kW]) noktaları; lg n1 – lg Ph düzleminde aralar doğru
Boundary = tuple[tuple[float, float], ...]
V_BOUNDARIES: tuple[Boundary, ...] = (
    ((200, 4), (2000, 25), (4500, 35.5)), ((200, 11.3), (2000, 69), (2850, 79)), ((200, 44.6), (1700, 258)))
TIMING_BOUNDARIES: tuple[Boundary, ...] = (
    ((511, 0.1), (10000, 1.1)), ((100, 0.171), (6000, 4.73)), ((100, 2.2), (5000, 50)), ((100, 5.35), (2700, 80)))


def boundary_segment(points: Boundary, speed_rpm: float) -> Boundary:
    """Devrin düştüğü parçanın iki ucu; dışarıda en yakın parça."""
    i = next((i for i in range(1, len(points) - 1) if speed_rpm <= points[i][0]), len(points) - 1)
    return points[i - 1], points[i]


def boundary_power(points: Boundary, speed_rpm: float) -> float:
    """Sınırın bu devirdeki gücü [kW]"""
    (n_a, p_a), (n_b, p_b) = boundary_segment(points, speed_rpm)
    return p_a * (speed_rpm / n_a) ** (math.log10(p_b / p_a) / math.log10(n_b / n_a))


def start_index(boundaries: tuple[Boundary, ...], speed_rpm: float, power: float) -> int:
    """Diyagramdaki bölgenin sırası; sınırın üstündeki güç sonraki bölgededir."""
    return next((i for i, points in enumerate(boundaries) if power <= boundary_power(points, speed_rpm)), len(boundaries))

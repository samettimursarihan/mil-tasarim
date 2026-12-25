"""Dişli hesabının tabloları: malzemeler, uygulama faktörü, modül serisi, hız faktörü katsayıları."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from shaft_sizing.fatigue_tables import ascii_key

from .models import GearMaterial

MATERIALS_PATH = Path(__file__).resolve().parent / "data" / "gear_materials.yaml"

# KA: iş makinesi → tahrik (DRIVERS sırasıyla)
DRIVERS = ("elektrik motoru", "türbin", "çok silindirli motor", "tek silindirli motor")
APPLICATION_FACTORS: dict[str, tuple[float, ...]] = {
    "düzgün": (1.0, 1.1, 1.25, 1.5),
    "hafif darbeli": (1.25, 1.35, 1.5, 1.75),
    "orta darbeli": (1.5, 1.6, 1.75, 2.0),
    "kuvvetli darbeli": (1.75, 1.85, 2.0, 2.25),
}
MACHINES = tuple(APPLICATION_FACTORS)

# Standart modüller, DIN 780, 1. seri [mm]
MODULE_SERIES = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 25.0, 32.0, 40.0, 50.0)

# KV'nin kaliteye bağlı katsayısı: kalite → (Kd düz, Kh helis)
QUALITY_FACTORS: dict[int, tuple[float, float]] = {
    4: (2.1, 1.9), 5: (3.9, 3.5), 6: (7.5, 6.7), 7: (14.9, 13.3), 8: (26.8, 23.9), 9: (39.1, 34.8), 10: (52.8, 47.0),
    11: (76.6, 68.2), 12: (102.6, 91.4),
}
KV_CONSTANTS = (0.0193, 0.0087)          # KV formülünün sabiti: (düz, helis)

# KHα = KFα, w ≥ 100 N/mm: kalite → (düz, helis)
TRANSVERSE_FACTORS: dict[int, tuple[float, float]] = {
    4: (1.0, 1.0), 5: (1.0, 1.0), 6: (1.0, 1.0), 7: (1.0, 1.1), 8: (1.1, 1.2), 9: (1.2, 1.4),
}

# Genişlik oranı ψ = b/(π·mn) için üst sınır: (en büyük kalite numarası, sınır)
WIDTH_RATIO_LIMITS = ((6, 19.0), (7, 11.0), (9, 8.0), (12, 4.5))

# YX: grup → (alt sınır, sabit, eğim); YX = max(alt sınır, sabit − eğim·mn), mn ≤ 5 ise 1
SIZE_FACTORS: dict[str, tuple[float, float, float]] = {
    "normal": (0.85, 1.03, 0.006),
    "hard": (0.80, 1.05, 0.010),
    "cast": (0.70, 1.075, 0.015),
}


def width_ratio_limit(quality: int) -> float:
    return next(limit for top, limit in WIDTH_RATIO_LIMITS if quality <= top)


def application_factor(driver: str, machine: str) -> float:
    return APPLICATION_FACTORS[machine][DRIVERS.index(driver)]


def find_name(name: Any, names: tuple[str, ...]) -> str | None:
    """Listedeki yazılışı; büyük/küçük harf ve Türkçe harfsiz yazım fark etmez. Yoksa None."""
    if not isinstance(name, str):
        return None
    return {ascii_key(n): n for n in names}.get(ascii_key(name))


def _range(value: float | list[float]) -> tuple[float, float]:
    low, high = value if isinstance(value, list) else (value, value)
    return float(low), float(high)


@lru_cache(maxsize=1)
def materials() -> dict[str, GearMaterial]:
    """Malzeme tablosu: ad → malzeme (dosyadaki sırayla)."""
    with MATERIALS_PATH.open(encoding="utf-8") as fh:
        groups = yaml.safe_load(fh)["groups"]
    table = {}
    for group in groups:
        for item in group["materials"]:
            data = {"hardened": False, "size_class": "normal"} | group | item
            root, contact = _range(data["root"]), _range(data["contact"])
            table[data["name"]] = GearMaterial(
                name=data["name"], root_strength=root[0], contact_strength=contact[0], e_modulus=data["e_gpa"] * 1e3,
                hardened=data["hardened"], size_class=data["size_class"], group=group["name"],
                root_range=root, contact_range=contact, density=float(data["density"]))
    return table

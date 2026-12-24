"""Mile takılan elemanların Türkçe adları ve yönlerin sözle yazılışı."""

from __future__ import annotations

import math

from .models import ShaftInput

KIND_NAMES = {"gear": "Dişli", "pulley": "Kasnak", "coupling": "Kaplin"}
_LOCATIVE = {"gear": "de", "pulley": "ta", "coupling": "de"}
_GENITIVE = {"dişli": "dişlinin", "kasnak": "kasnağın", "kaplin": "kaplinin"}
_COMPASS = {0: "yukarı", 90: "sağa", 180: "aşağı", 270: "sola"}


def names_for_kinds(kinds: tuple[str, str]) -> tuple[str, str]:
    """Elemanın adı türünden gelir; aynı türden iki tane varsa başına sırası yazılır."""
    names = tuple(KIND_NAMES[k] for k in kinds)
    if names[0] != names[1]:
        return names
    return tuple(f"{i}. {n.lower()}" for i, n in enumerate(names, start=1))


def element_names(inp: ShaftInput) -> tuple[str, str]:
    return names_for_kinds(tuple(e.kind for e in inp.elements))


def locative(name: str, kind: str) -> str:
    """'Dişli' → 'Dişlide', '1. kasnak' → '1. kasnakta'."""
    return name + _LOCATIVE[kind]


def genitive(name: str) -> str:
    """'dişli' → 'dişlinin', '2. kasnak' → '2. kasnağın' (küçük harfle)."""
    head, _, kind = name.lower().rpartition(" ")
    return f"{head} {_GENITIVE[kind]}".strip()


def angle_text(fy: float, fz: float) -> str:
    """Kuvvetin sol uçtan bakınca yönü: '90° (sağa)', '200,0°'."""
    degrees = math.degrees(math.atan2(fz, fy)) % 360
    nearest = round(degrees / 90) * 90 % 360
    if abs((degrees - nearest + 180) % 360 - 180) < 0.05:
        return f"{nearest}° ({_COMPASS[nearest]})"
    return f"{degrees:.1f}°".replace(".", ",")


def axial_text(fx: float) -> str:
    """Eksenel kuvvetin mil boyunca yönü."""
    return "sağa" if fx > 0 else "sola"

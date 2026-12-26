"""Kayışın geometrisi: sarılma açıları, boy, eksen aralığı ve standart ölçü seçimi. Uzunluklar mm, açılar rad."""

from __future__ import annotations

import math
from collections.abc import Iterable

TOL = 1e-9                               # karşılaştırmalarda bağıl pay


def belt_geometry(d1: float, d2: float, a: float, crossed: bool = False) -> tuple[float, float, float]:
    """(β1, β2, L); d1 küçük, d2 büyük kasnak."""
    if crossed:
        wrap1 = wrap2 = 2 * math.pi - 2 * math.acos((d1 + d2) / (2 * a))
    else:
        wrap1 = 2 * math.acos((d2 - d1) / (2 * a))
        wrap2 = 2 * math.pi - wrap1
    return wrap1, wrap2, 2 * a * math.sin(wrap1 / 2) + (d1 * wrap1 + d2 * wrap2) / 2


def center_distance(length: float, d1: float, d2: float) -> float:
    """Düz sarılışta L(a) = length denkleminin çözümü; L, a ile sürekli artar."""
    if length <= math.pi * d2:
        raise ValueError(f"Bu boy büyük kasnağı saramıyor: L = {length:g} mm ≤ π·d2.")
    low, high = (d2 - d1) / 2, length / 2        # kayış iki ekseni dolaştığı için L ≥ 2a
    while True:
        middle = (low + high) / 2
        if not low < middle < high:              # iki komşu kayan noktalı sayı
            return middle
        if belt_geometry(d1, d2, middle)[2] < length:
            low = middle
        else:
            high = middle


def minimum_distance(d1: float, d2: float, groove: float = 0.0) -> float:
    """a_min: bundan yakın kasnaklar birbirine değer. groove: V kayışında etken çaptan dış çapa (c)."""
    return (d1 + d2) / 2 + 2 * groove


def nearest(values: Iterable[float], target: float) -> float:
    """En yakın değer; eşit uzaklıkta büyüğü."""
    values = sorted(values)
    distance = min(abs(v - target) for v in values)
    return max(v for v in values if abs(v - target) <= distance + TOL * abs(target))


def round_up(value: float) -> int:
    """Yukarı yuvarlanmış tam sayı; 1e-9 pay."""
    return math.ceil(value - TOL * max(1.0, abs(value)))


def round_down(value: float) -> int:
    """Aşağı yuvarlanmış tam sayı; 1e-9 pay."""
    return math.floor(value + TOL * max(1.0, abs(value)))

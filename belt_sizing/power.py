"""Güç bağıntıları, gerilmeler ve kuvvetler. Birimler: mm, N, MPa, m/s, kW; açılar rad."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .models import Drive, Pair
from .tables import PITCHES, PROFILES, ratio_factor

V_TENSION_BASE = 5.0                     # dar V kayışında F1/F2 = 5^(β1/180°)
FULL_MESH = 6                            # bundan çok diş kavrarsa kayışın bütün gücü kullanılır
MIN_MESH = 3
WIDTH_EXPONENT = 1.14


def belt_speed(d1: float, speed_rpm: float) -> float:
    """V [m/s]"""
    return math.pi * d1 * speed_rpm / 60000


def torque(power_kw: float, speed_rpm: float) -> float:
    """T [N·mm]"""
    return 60e6 * power_kw / (2 * math.pi * speed_rpm)


def power_from_torque(torque_nmm: float, speed_rpm: float) -> float:
    """P [kW]"""
    return 2 * math.pi * speed_rpm * torque_nmm / 60e6


# ------------------------------------------------------------------ dar V kayışı

def v_belt_power(profile: str, d1: float, speed_rpm: float, ratio: float) -> float:
    """P1 [kW]: bir kayışın, β1 = 180° ve C3 = 1 iken gücü; ratio = d2/d1 (ISO 5292 biçiminde bağıntı)."""
    k1, k2, k3, k4 = PROFILES[profile].k
    v = belt_speed(d1, speed_rpm)
    return v * (k1 - k2 * (1 - ratio_factor(ratio)) / d1 - k3 * v * v - k4 * math.log10(v))


def wrap_factor(wrap: float) -> float:
    """C1, sarılma açısı faktörü (ISO 5292)"""
    return 1.25 * (1 - V_TENSION_BASE ** (-wrap / math.pi))


def length_factor(profile: str, length: float) -> float:
    """C3, boy faktörü; tablodaki boyların arasında doğrusal."""
    table = PROFILES[profile].lengths
    if length in table:
        return table[length]
    lengths = tuple(table)
    if not lengths[0] < length < lengths[-1]:
        raise ValueError(f"{profile} kayışının boyu {lengths[0]}…{lengths[-1]} mm arasında olmalı (verilen: {length:g}).")
    upper = next(i for i, value in enumerate(lengths) if value > length)
    low, high = lengths[upper - 1], lengths[upper]
    return table[low] + (table[high] - table[low]) * (length - low) / (high - low)


# ------------------------------------------------------------------ dişli kayış

def mesh_factor(teeth_in_mesh: int) -> float:
    """kz: kavrayan diş sayısı 6'dan azsa güç azalır."""
    return 1.0 if teeth_in_mesh >= FULL_MESH else 1 - 0.2 * (FULL_MESH - teeth_in_mesh)


def width_factor(pitch: str, width: float) -> float:
    """kw"""
    return (width / PITCHES[pitch].base_width) ** WIDTH_EXPONENT


def timing_power(pitch: str, width: float, speed: float, teeth_in_mesh: int) -> float:
    """P(b) [kW]; speed V [m/s]"""
    table = PITCHES[pitch]
    pull = (mesh_factor(teeth_in_mesh) * width_factor(pitch, width) * table.tension
            - width / table.base_width * table.mass * speed * speed)
    return max(0.0, pull * speed / 1000)


# ------------------------------------------------------------------ kuvvetler

@dataclass(frozen=True)
class Forces:
    """BeltResult'ın kuvvet alanları."""
    ft: float
    tight: float
    slack: float
    belt_mass: float
    centrifugal: float
    pretension: float
    shaft_force: float
    shaft_force_static: float
    shaft_angle: float
    force_factor: Pair
    span: float
    span_frequency: float
    bend_frequency: float


def belt_forces(drive: Drive, design_power: float, torques: Pair, tension_ratio: float | None, belt_mass: float) -> Forces:
    """tension_ratio: m = F1/F2; dişli kayışta None (F2 = 0)."""
    beta, v = drive.wrap[0], drive.speed
    ft = 1000 * design_power / v
    tight = ft if tension_ratio is None else ft * tension_ratio / (tension_ratio - 1)
    slack = 0.0 if tension_ratio is None else tight - ft
    centrifugal = belt_mass * v * v
    pretension = (tight + slack) / 2 + centrifugal
    shaft = math.sqrt(tight ** 2 + slack ** 2 - 2 * tight * slack * math.cos(beta))
    span = drive.center_distance * math.sin(beta / 2)
    return Forces(
        ft=ft, tight=tight, slack=slack, belt_mass=belt_mass, centrifugal=centrifugal, pretension=pretension,
        shaft_force=shaft, shaft_force_static=2 * pretension * math.sin(beta / 2),
        shaft_angle=math.atan((tight - slack) / (tight + slack) * math.tan((math.pi - beta) / 2)),
        force_factor=tuple(shaft * d / (2 * t) for d, t in zip(drive.diameter, torques)),
        span=span, span_frequency=math.sqrt(pretension / belt_mass) / (2 * span / 1000),
        bend_frequency=2000 * v / drive.length)

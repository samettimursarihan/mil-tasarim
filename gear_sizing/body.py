"""Dişlinin gövdesi: göbek deliği, feder yuvası (DIN 6885), diş dibi altında kalan kalınlık, kütle. Uzunluklar mm."""

from __future__ import annotations

import math

from shaft_sizing.keys import key_size_for

THIN_RIM = 1.2                   # sR/h bundan küçükse diş dibi gerilmesi YB ile büyür
MIN_RIM = 0.5                    # sR/h bu değerde ya da altındaysa gövde yetersiz
RIM_TOL = 1e-9
RIM_CONSTANTS = (1.6, 2.242)     # YB = 1,6·ln(2,242·h/sR)

RIM_OK, RIM_THIN, RIM_FAIL = "uygun", "ince", "yetersiz"


def keyway_size(bore: float) -> tuple[float, float]:
    """Delik çapına göre yuvanın genişliği b ve göbekteki derinliği t2. Tablo dışındaki çapta DesignError."""
    size = key_size_for(bore * 1e-3, "Göbek deliği")
    return round(size.b * 1e3, 9), round(size.t2 * 1e3, 9)


def keyway_depth(bore: float, keyway: bool) -> float:
    """t2; yuva yoksa 0."""
    return keyway_size(bore)[1] if keyway else 0.0


def bore_reach(bore: float, keyway: bool) -> float:
    """Deliğin merkezden en uzak noktası: feder yuvası varsa yuvanın köşesi."""
    return math.hypot(bore / 2 + keyway_size(bore)[1], keyway_size(bore)[0] / 2) if keyway else bore / 2


def rim_thickness(root_diameter: float, bore: float, keyway: bool) -> float | None:
    """sR: delik (varsa yuvanın tabanı) ile diş dibi arasında kalan kalınlık; deliksiz dişlide None."""
    return (root_diameter - bore) / 2 - keyway_depth(bore, keyway) if bore else None


def corner_at_root(root_diameter: float, bore: float, keyway: bool) -> bool:
    """Feder yuvasının köşesi diş dibi dairesine ulaşıyor mu? sR yuvanın ortasında ölçülür, köşe daha dışarıdadır."""
    return keyway and bore_reach(bore, keyway) >= root_diameter / 2


def rim_state(rim: float | None, tooth_height: float, corner: bool = False) -> str:
    """corner: yuvanın köşesi diş dibinde (corner_at_root); gövde sR ne olursa olsun yetersizdir."""
    if corner:
        return RIM_FAIL
    if rim is None or rim / tooth_height >= THIN_RIM - RIM_TOL:
        return RIM_OK
    return RIM_FAIL if rim / tooth_height <= MIN_RIM + RIM_TOL else RIM_THIN


def rim_factor(rim: float | None, tooth_height: float, state: str | None = None) -> float:
    """YB: ince gövdede diş dibi gerilmesini büyüten faktör; gövde yetersizse formülün sınırdaki değeri."""
    state = state or rim_state(rim, tooth_height)
    if state == RIM_OK:
        return 1.0
    factor, constant = RIM_CONSTANTS
    return factor * math.log(constant / (MIN_RIM if state == RIM_FAIL else rim / tooth_height))


def keyway_area(bore: float, keyway: bool) -> float:
    """Yuvanın delik dairesinin dışında kalan alanı [mm²]."""
    if not keyway:
        return 0.0
    (width, depth), radius = keyway_size(bore), bore / 2
    return width * (radius + depth) - (width / 2 * math.sqrt(radius ** 2 - width ** 2 / 4)
                                       + radius ** 2 * math.asin(width / (2 * radius)))


def net_area(area: float, bore: float, keyway: bool) -> float:
    """Dişlinin, delik ve yuva düşülmüş enine kesit alanı [mm²]."""
    return area - math.pi * bore ** 2 / 4 - keyway_area(bore, keyway)


def gear_mass(area: float, width: float, density: float, bore: float, keyway: bool, rim: float | None,
              corner: bool) -> float | None:
    """Gövdesi boşaltılmamış dişlinin kütlesi [kg]; delik, yuva ya da yuvanın köşesi diş dibine ulaşıyorsa None."""
    if corner or rim is not None and rim <= 0:
        return None
    return density * 1e-9 * width * net_area(area, bore, keyway)

"""Feder (paralel kama) seçimi. SI birimleri."""

from __future__ import annotations

from dataclasses import dataclass

from .assembly import GEOM_TOL, DesignError, fits_in_step, mm, num_mm, seat_step_index, sorted_steps
from .models import KeyInput, ShaftStep

STATUS_OK = "UYGUN"
STATUS_FAIL = "YETERSİZ"


@dataclass(frozen=True)
class KeySize:
    d_low: float     # alt < d
    d_high: float    # d ≤ üst
    b: float
    h: float
    t1: float        # mil yuva derinliği
    t2: float        # göbek yuva derinliği
    l_min: float
    l_max: float


_MM = 1e-3
KEY_TABLE: tuple[KeySize, ...] = tuple(      # boy sınırları: DIN 6885-1
    KeySize(*(v * _MM for v in row)) for row in (
        (12, 17, 5, 5, 3.0, 2.3, 10, 56),
        (17, 22, 6, 6, 3.5, 2.8, 14, 70),
        (22, 30, 8, 7, 4.0, 3.3, 18, 90),
        (30, 38, 10, 8, 5.0, 3.3, 22, 110),
        (38, 44, 12, 8, 5.0, 3.3, 28, 140),
        (44, 50, 14, 9, 5.5, 3.8, 36, 160),
    )
)
STANDARD_LENGTHS: tuple[float, ...] = tuple(v * _MM for v in (
    10, 12, 14, 16, 18, 20, 22, 25, 28, 32, 36, 40, 45, 50, 56, 63, 70, 80, 90, 100, 110, 125, 140, 160))


def key_size_for(diameter: float, label: str) -> KeySize:
    """alt < d ≤ üst kuralıyla kesit. Tablo dışı → DesignError."""
    for row in KEY_TABLE:
        if row.d_low + GEOM_TOL < diameter <= row.d_high + GEOM_TOL:
            return row
    raise DesignError(f"{label}: mil çapı Ø{mm(diameter, 1)} mm feder tablosunun dışında "
                      f"({mm(KEY_TABLE[0].d_low, 0)} < d ≤ {mm(KEY_TABLE[-1].d_high, 0)} mm).")


def next_standard_length(length: float) -> float | None:
    """length'e eşit ya da ondan büyük ilk standart boy; yoksa None."""
    for v in STANDARD_LENGTHS:
        if v >= length - GEOM_TOL:
            return v
    return None


def bearing_length(total_length: float, b: float, form: str) -> float:
    """Taşıyıcı boy: form A → L − b, form B → L."""
    return total_length - b if form == "A" else total_length


@dataclass(frozen=True)
class KeyResult:
    spec: KeyInput
    x: float                     # elemanın konumu
    seat_index: int
    seat: ShaftStep
    diameter: float
    size: KeySize
    torque: float
    l_shaft: float               # 2T/(d·t1·p_mil)
    l_hub: float                 # 2T/(d·t2·p_göbek)
    l_shear: float               # 2T/(d·b·τ)
    l_required: float            # üçünün en büyüğü
    length_calc: float           # form A: l + b, form B: l
    length_target: float         # max(L_hesap, Lmin)
    length: float | None         # seçilen standart boy
    p_shaft: float | None        # gerçek değerler [Pa]
    p_hub: float | None
    tau: float | None
    status: str
    reasons: tuple[str, ...]
    element: str = "Dişli"       # federin bağladığı elemanın adı

    @property
    def hub_start(self) -> float:
        return self.x - self.spec.hub_width / 2

    @property
    def hub_end(self) -> float:
        return self.x + self.spec.hub_width / 2


def select_key(spec: KeyInput, x: float, torque: float, steps: tuple[ShaftStep, ...],
               element: str = "Dişli") -> KeyResult:
    label = f"{spec.name} ({element.lower()})"
    idx = seat_step_index(steps, x, element)
    seat = sorted_steps(steps)[idx]
    d = seat.diameter
    size = key_size_for(d, label)
    if not fits_in_step(seat, x - spec.hub_width / 2, x + spec.hub_width / 2):
        raise DesignError(f"{label}: göbek ({mm(x - spec.hub_width / 2)}–{mm(x + spec.hub_width / 2)} mm) "
                          f"oturduğu kademeye ({mm(seat.start)}–{mm(seat.end)} mm, Ø{num_mm(d)}) sığmıyor; "
                          "feder ve göbek aynı kademede kalmalı.")

    t = abs(torque)
    l_shaft = 2 * t / (d * size.t1 * spec.p_shaft_allow)
    l_hub = 2 * t / (d * size.t2 * spec.p_hub_allow)
    l_shear = 2 * t / (d * size.b * spec.tau_allow)
    l_req = max(l_shaft, l_hub, l_shear)
    length_calc = l_req + size.b if spec.form == "A" else l_req
    length_target = max(length_calc, size.l_min)
    length = next_standard_length(length_target)

    reasons: list[str] = []
    if length is None or length > size.l_max + GEOM_TOL:
        reasons.append(f"gerekli boy {mm(length_target, 2)} mm, tablodaki üst sınırı "
                       f"(Lmax = {mm(size.l_max, 0)} mm) aşıyor")
        return KeyResult(spec, x, idx, seat, d, size, t, l_shaft, l_hub, l_shear, l_req, length_calc,
                         length_target, None, None, None, None, STATUS_FAIL, tuple(reasons), element)

    if not length < spec.hub_width - GEOM_TOL:
        reasons.append(f"feder boyu L = {mm(length, 0)} mm göbek genişliğinden "
                       f"({num_mm(spec.hub_width)} mm) kısa değil")
    if not fits_in_step(seat, x - length / 2, x + length / 2):
        reasons.append("feder oturduğu kademeye sığmıyor")

    l_eff = bearing_length(length, size.b, spec.form)
    p_shaft = 2 * t / (d * size.t1 * l_eff)
    p_hub = 2 * t / (d * size.t2 * l_eff)
    tau = 2 * t / (d * size.b * l_eff)
    status = STATUS_FAIL if reasons else STATUS_OK
    return KeyResult(spec, x, idx, seat, d, size, t, l_shaft, l_hub, l_shear, l_req, length_calc,
                     length_target, length, p_shaft, p_hub, tau, status, tuple(reasons), element)

"""Yuvarlatma ve pah kontrolleri ile tüm aşamaların uyarılarının toplanması.

cadquery gerektirmez. SI birimleri.
"""

from __future__ import annotations

from dataclasses import dataclass

from .assembly import GEOM_TOL, AxialSpan, DesignError, num_mm, sorted_steps
from .fatigue import FatigueResult, step_transitions
from .models import CadInput, FilletInput, ShaftStep
from .selection import SelectionResult

KIND_WARNING = "UYARI"
KIND_NOTE = "NOT"
RATIO_TOL = 1e-9     # r/d karşılaştırmalarında tolerans (sınır değer aralıkta sayılır)


@dataclass(frozen=True)
class Notice:
    kind: str        # UYARI | NOT
    text: str


@dataclass(frozen=True)
class FilletCheck:
    x: float
    radius: float
    d_small: float
    d_large: float

    @property
    def ratio(self) -> float:
        return self.radius / self.d_small

    @property
    def in_range(self) -> bool:
        return 1 / 20 - RATIO_TOL <= self.ratio <= 1 / 10 + RATIO_TOL


@dataclass(frozen=True)
class CadCheckResult:
    fillets: tuple[FilletCheck, ...]
    notices: tuple[Notice, ...]


def _transition(steps: tuple[ShaftStep, ...], x: float) -> tuple[float, float] | None:
    for xt, d_left, d_right in step_transitions(steps):
        if abs(xt - x) <= GEOM_TOL:
            return d_left, d_right
    return None


def validate_cad_geometry(steps: tuple[ShaftStep, ...], fillets: tuple[FilletInput, ...], chamfer: float) -> None:
    """Üretilemeyecek geometride Türkçe DesignError verir."""
    ordered = sorted_steps(steps)
    used = [0.0] * len(ordered)      # her kademede yuvarlatma ve pahın kapladığı boy
    seen: list[float] = []
    for f in fillets:
        x, r = num_mm(f.x), num_mm(f.radius)
        tr = _transition(steps, f.x)
        if tr is None:
            valid = ", ".join(num_mm(t[0]) for t in step_transitions(steps)) or "yok"
            raise DesignError(f"x = {x} mm'de kademe geçişi yok; buraya yuvarlatma verilemez. "
                              f"Kademe geçişleri: {valid}.")
        if any(abs(f.x - s) <= GEOM_TOL for s in seen):
            raise DesignError(f"x = {x} mm'deki geçişe birden fazla yuvarlatma verilmiş.")
        seen.append(f.x)
        delta = abs(tr[0] - tr[1]) / 2
        if f.radius >= delta - GEOM_TOL:
            raise DesignError(f"x = {x} mm'deki yuvarlatma r = {r} mm, yarıçap farkından "
                              f"({num_mm(delta)} mm) küçük olmalı.")
        left = next(i for i, s in enumerate(ordered) if abs(s.end - f.x) <= GEOM_TOL)
        used[left if tr[0] < tr[1] else left + 1] += f.radius
    if chamfer > 0:
        for step in (ordered[0], ordered[-1]):
            if chamfer >= step.diameter / 2 - GEOM_TOL:
                raise DesignError(f"Pah ({num_mm(chamfer)} mm) mil ucunun yarıçapından "
                                  f"({num_mm(step.diameter / 2)} mm) küçük olmalı.")
        used[0] += chamfer
        used[-1] += chamfer
    for step, u in zip(ordered, used):
        if u >= step.end - step.start - GEOM_TOL and u > 0:
            raise DesignError(f"{num_mm(step.start)}–{num_mm(step.end)} mm kademesine yuvarlatma ve pah sığmıyor "
                              f"(gereken {num_mm(u)} mm).")


def seat_notices(steps: tuple[ShaftStep, ...], fillets: tuple[FilletInput, ...],
                 spans: tuple[AxialSpan, ...]) -> list[Notice]:
    """Küçük çap tarafındaki yuvarlatma bölgesiyle kesişen eleman yuvarlatmaya biner.

    Bölge, omuzdan küçük çap tarafına doğru r uzunluğundadır. Bölgeye yalnızca ucuyla
    değen ve büyük çap tarafında kalan elemanlar uyarı almaz.
    """
    result = []
    for f in fillets:
        tr = _transition(steps, f.x)
        assert tr is not None
        lo, hi = (f.x - f.radius, f.x) if tr[0] < tr[1] else (f.x, f.x + f.radius)
        for s in spans:
            if min(s.end, hi) - max(s.start, lo) <= GEOM_TOL:
                continue
            r = num_mm(f.radius)
            need = (f"göbek deliğindeki pah {r} mm'den büyük olmalı" if s.label.endswith("göbeği")
                    else f"rulman köşe yarıçapı r={r} mm'den büyük olmalı")
            result.append(Notice(KIND_WARNING, f"{s.label} x={num_mm(f.x)} mm'deki r={r} mm "
                                               f"yuvarlatmaya biniyor; {need}."))
    return result


def check_cad(steps: tuple[ShaftStep, ...], cad: CadInput, sres: SelectionResult | None,
              auto_steps: tuple[float, ...] = ()) -> CadCheckResult:
    """auto_steps: βk'si yarıçaptan hesaplanan kademe geçişleri; bunlara tablo değeri notu yazılmaz."""
    checks, notices = [], []
    for f in sorted(cad.fillets, key=lambda f: f.x):
        tr = _transition(steps, f.x)
        assert tr is not None
        c = FilletCheck(f.x, f.radius, min(tr), max(tr))
        checks.append(c)
        if not c.in_range:
            notices.append(Notice(KIND_WARNING, (
                f"x={num_mm(c.x)} mm'deki r={num_mm(c.radius)} mm yuvarlatma önerilen d/20–d/10 aralığının "
                f"({num_mm(c.d_small / 20)}–{num_mm(c.d_small / 10)} mm) dışında.")))
        if c.ratio < 0.1 - RATIO_TOL and not any(abs(f.x - x) <= GEOM_TOL for x in auto_steps):
            ratio = f"{c.ratio:.3f}".replace(".", ",")
            notices.append(Notice(KIND_NOTE, (
                f"x={num_mm(c.x)} mm: r/d = {ratio} < 0,1. βk≈1,5 tablo değeri r/d=0,1 içindir, "
                "αk/ηk ile kontrol et.")))
    if sres is not None:
        notices = seat_notices(steps, cad.fillets, sres.spans) + notices
    return CadCheckResult(tuple(checks), tuple(notices))


def collect_notices(fres: FatigueResult | None, sres: SelectionResult | None,
                    cad: CadCheckResult | None, model_warnings: tuple[str, ...] = (),
                    stiffness_notices: tuple[Notice, ...] = ()) -> list[Notice]:
    """Tüm aşamaların uyarı ve notları, tekrarsız."""
    texts: list[str] = []
    if fres is not None:
        texts += fres.table_warnings
        # 3. aşamanın kapsam listesi 2. aşamanınkini de içerir
        texts += sres.coverage_warnings if sres is not None else fres.coverage_warnings
    if sres is not None:
        texts += [w for b in sres.bearings for w in b.warnings]
        texts += [p.heat_warning for p in sres.press_fits if p.heat_warning is not None]
    texts += model_warnings
    notices = [Notice(KIND_WARNING, t) for t in texts] + list(stiffness_notices)
    if cad is not None:
        notices += cad.notices
    return list(dict.fromkeys(notices))

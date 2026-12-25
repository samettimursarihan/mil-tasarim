"""Tüm aşamaları sırayla çalıştıran ortak akış (komut satırı ve arayüz bunu kullanır)."""

from __future__ import annotations

import math
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path

import matplotlib.pyplot as plt

from .cad_checks import KIND_NOTE, CadCheckResult, Notice, check_cad, collect_notices
from .cad_model import ModelResult
from .calculations import analyze_shaft
from .fatigue import FatigueResult, SectionResult, analyze_fatigue
from .fatigue_plotting import plot_profile, plot_smith
from .force_plotting import plot_forces
from .models import ShaftInput, ShaftResult
from .notch import KIND_STEP
from .plotting import plot_diagrams
from .report import bearing_order_note, key_axial_note, key_torsion_note, spline_axial_note, spline_torsion_note
from .selection import SelectionResult, analyze_selection
from .stiffness import StiffnessResult, analyze_stiffness, combine_overall, mark_not_computed
from .stiffness_plotting import plot_deflection

# pyplot tek bir genel durum kullanır; arayüzde iki oturum aynı anda çizim yapmamalı.
_PLOT_LOCK = threading.Lock()


@contextmanager
def plotting() -> Iterator[None]:
    """Çizimleri sıraya koyar; içinde açılan şekiller, dosya yazılamasa da kapatılır."""
    with _PLOT_LOCK:
        before = set(plt.get_fignums())
        try:
            yield
        finally:
            for number in set(plt.get_fignums()) - before:
                plt.close(number)


class Analysis:
    """Bir girdinin sonuçları. Her aşama ilk istendiğinde hesaplanır ve saklanır."""

    def __init__(self, inp: ShaftInput, stiffness_pending: bool = False):
        """stiffness_pending: rijitlik istendi ama kütleler eksik; genel sonuca not düşülür."""
        self.inp = inp
        self.stiffness_pending = stiffness_pending

    @cached_property
    def res(self) -> ShaftResult:
        return analyze_shaft(self.inp)

    @cached_property
    def fres(self) -> FatigueResult | None:
        return analyze_fatigue(self.inp, self.res) if self.inp.fatigue is not None else None

    @cached_property
    def sres(self) -> SelectionResult | None:
        wanted = self.inp.bearing_design is not None or bool(self.inp.keys or self.inp.press_fits or self.inp.splines)
        return analyze_selection(self.inp, self.res, self.fres) if self.fres is not None and wanted else None

    @cached_property
    def cad(self) -> CadCheckResult | None:
        if self.inp.fatigue is None or self.inp.cad is None:
            return None
        fat = self.inp.fatigue
        auto = tuple(s.x for s in fat.sections if s.auto and s.notch == KIND_STEP)
        return check_cad(fat.steps, self.inp.cad, self.sres, auto)

    @cached_property
    def stiff(self) -> StiffnessResult | None:
        return analyze_stiffness(self.inp, self.res) if self.inp.stiffness is not None else None

    @property
    def overall(self) -> str | None:
        """Genel sonuç; yalnızca 1. aşama varsa None."""
        if self.fres is None:
            return None
        base = self.sres.overall_status if self.sres is not None else self.fres.overall_status
        overall = combine_overall(base, self.stiff)
        return mark_not_computed(overall) if self.stiffness_pending else overall

    def run(self) -> Analysis:
        """Tüm aşamaları hemen hesaplar; hatalar burada ortaya çıkar."""
        _ = self.res, self.fres, self.sres, self.cad, self.stiff
        return self

    def notices(self, model: ModelResult | None = None) -> list[Notice]:
        notices = collect_notices(self.fres, self.sres, self.cad, model.warnings if model is not None else (),
                                  self.stiff.notices if self.stiff is not None else ())
        notes = (bearing_order_note(self.inp), key_torsion_note(self.inp), key_axial_note(self.inp),
                 spline_torsion_note(self.inp), spline_axial_note(self.inp),
                 *((self.sres.shoulder_note, *(p.heat_note for p in self.sres.press_fits))
                   if self.sres is not None else ()))
        return [Notice(KIND_NOTE, n) for n in notes if n is not None] + notices

    def lowest_fatigue(self) -> SectionResult | None:
        """S_yorulma değeri en küçük kesit; değişken gerilmeli kesit yoksa None."""
        if self.fres is None:
            return None
        loaded = [s for s in self.fres.sections
                  if s.governing.stress is not None and math.isfinite(s.governing.stress.safety_fatigue)]
        return min(loaded, key=lambda s: s.governing.stress.safety_fatigue, default=None)


def create_plots(a: Analysis, out_dir: str | Path, stem: str) -> list[tuple[str, Path]]:
    """PNG'leri yazar; (başlık, dosya) listesi döndürür."""
    out = Path(out_dir)
    with plotting():
        images = []
        if not a.inp.basic:
            images.append(("Kuvvet şeması (mile sol uçtan bakış)",
                           plot_forces(a.inp, a.res, out / f"{stem}_kuvvetler.png")))
        title = "Kesme kuvveti, eğilme momenti, tork ve eksenel kuvvet diyagramları" if a.res.has_axial else \
            "Kesme kuvveti, eğilme momenti ve tork diyagramları"
        images.append((title, plot_diagrams(a.inp, a.res, out / f"{stem}_diyagramlar.png")))
        if a.fres is not None:
            images.append(("Kademeli mil profili",
                           plot_profile(a.inp, a.fres, out / f"{stem}_profil.png", selection=a.sres, overall=a.overall)))
            images.append(("Eğilme Smith diyagramı", plot_smith(a.inp, a.fres, out / f"{stem}_smith.png")))
        if a.stiff is not None:
            images.append(("Şekil değişimi, sehim ve eğim eğrileri",
                           plot_deflection(a.inp, a.stiff, out / f"{stem}_sehim.png", a.res)))
    return images


def check_reportlab() -> None:
    """reportlab eksikse Türkçe hata verir."""
    try:
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise ValueError("PDF raporu için reportlab gerekli ama kurulu değil. Kurulum: "
                         "pip install -r requirements.txt") from exc


def write_pdf(a: Analysis, images: list[tuple[str, Path]], path: str | Path,
              model: ModelResult | None = None) -> Path:
    check_reportlab()
    from .pdf_report import ReportData, create_pdf
    return create_pdf(ReportData(a.inp, a.res, a.fres, a.sres, a.cad, model, tuple(a.notices(model)),
                                 tuple(images), a.stiff, a.overall), path)

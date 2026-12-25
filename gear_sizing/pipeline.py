"""Çizim ve PDF akışı (komut satırı ve arayüz bunu kullanır)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from shaft_sizing.pipeline import _PLOT_LOCK, check_reportlab

from .models import GearDesign

if TYPE_CHECKING:
    from .cad_model import GearModelResult


def create_plots(design: GearDesign, out_dir: str | Path, stem: str) -> list[tuple[str, Path]]:
    """PNG'leri yazar; (başlık, dosya) listesi döndürür. Modül seçilemediyse çizim yoktur."""
    from .plotting import plot_mesh, plot_pair, plot_root
    plots = (("Dişli çifti (enine kesit)", plot_pair, "cift"), ("Kavrama ayrıntısı", plot_mesh, "kavrama"),
             ("Diş dibi kesiti", plot_root, "dis_dibi"))
    files = [Path(out_dir) / f"{stem}_{name}.png" for *_, name in plots]
    if design.result is None:
        for path in files:
            path.unlink(missing_ok=True)     # önceki çalıştırmanın çizimleri yeni sonuç sanılmasın
        return []
    with _PLOT_LOCK:
        return [(title, plot(design.inp, design.result, path)) for (title, plot, _), path in zip(plots, files)]


def write_pdf(design: GearDesign, images: list[tuple[str, Path]], path: str | Path,
              model: GearModelResult | None = None) -> Path:
    check_reportlab()
    from .pdf_report import create_gear_pdf
    return create_gear_pdf(design, tuple(images), path, model)

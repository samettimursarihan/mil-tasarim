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
    if design.result is None:
        return []
    out, args = Path(out_dir), (design.inp, design.result)
    with _PLOT_LOCK:
        return [("Dişli çifti (enine kesit)", plot_pair(*args, out / f"{stem}_cift.png")),
                ("Kavrama ayrıntısı", plot_mesh(*args, out / f"{stem}_kavrama.png")),
                ("Diş dibi kesiti", plot_root(*args, out / f"{stem}_dis_dibi.png"))]


def write_pdf(design: GearDesign, images: list[tuple[str, Path]], path: str | Path,
              model: GearModelResult | None = None) -> Path:
    check_reportlab()
    from .pdf_report import create_gear_pdf
    return create_gear_pdf(design, tuple(images), path, model)

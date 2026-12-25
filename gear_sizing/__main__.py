"""Komut satırı: python -m gear_sizing tasarım_dosyası [--output-dir klasör] [--pdf] [--step]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .design import design_pair
from .input_loader import load_gear_input
from .report import print_gear_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gear_sizing", description="Dişli çifti hesabı")
    parser.add_argument("input", help="dişli tasarım dosyası")
    parser.add_argument("--output-dir", help="çıktı klasörü; verilirse çizimler de üretilir (--pdf ve --step'te varsayılan: cikti)")
    parser.add_argument("--pdf", action="store_true", help="çizimleri ve PDF hesap raporunu üretir")
    parser.add_argument("--step", action="store_true", help="çizimleri ve çiftin STEP modelini üretir (cadquery gerekir)")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    try:
        return _run(args)
    except ValueError as exc:            # InputError, DesignError ve CadError da ValueError'dur
        return _error(exc)
    except OSError as exc:
        return _error(f"Dosya yazılamadı: {exc.filename or exc}. Dosya başka bir programda açıksa kapatın, klasörü denetleyin.")


def _error(message: object) -> int:
    print(f"HATA: {message}", file=sys.stderr)
    return 1


def _run(args: argparse.Namespace) -> int:
    inp = load_gear_input(args.input)
    if not (args.output_dir or args.pdf or args.step):
        print_gear_report(design_pair(inp))
        return 0

    from .cad_model import CadError, create_gear_step, import_cadquery
    from .pipeline import check_reportlab, create_plots, write_pdf
    if args.step:
        import_cadquery()                # eksikse hesaba başlamadan bildir
    if args.pdf:
        check_reportlab()

    stem, out_dir = Path(args.input).stem, Path(args.output_dir or "cikti")
    design = design_pair(inp)
    print_gear_report(design)
    images = create_plots(design, out_dir, stem)
    if images:
        print("\nPNG dosyaları:")
        for _, path in images:
            print(f"  {path.resolve()}")
    else:
        print("\nModül seçilemediği için çizim yok.")

    model = failure = None
    if args.step:
        target = out_dir / f"{stem}_disli.step"
        target.unlink(missing_ok=True)   # eski dosya yeni sonuç sanılmasın
        try:
            model = create_gear_step(inp, design.result, target)
        except CadError as exc:          # model yoksa da istenen PDF yazılır
            failure = exc
        else:
            print(f"STEP modeli: {model.path.resolve()}")
            for text in model.warnings:
                print(f"  UYARI: {text}")
    if args.pdf:
        print(f"PDF raporu: {write_pdf(design, images, out_dir / f'{stem}_rapor.pdf', model).resolve()}")
    return 0 if failure is None else _error(failure)


if __name__ == "__main__":
    from shaft_sizing.__main__ import exit_process
    exit_process(main())

"""Komut satırı: python -m shaft_sizing girdi.yaml [--output-dir klasör] [--pdf] [--step]"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .cad_model import create_step_model, import_cadquery
from .cad_report import print_cad_report
from .fatigue_report import print_fatigue_report
from .input_loader import InputError, load_input
from .pipeline import Analysis, check_reportlab, create_plots, write_pdf
from .report import print_report
from .selection_report import print_selection_report
from .stiffness_report import print_stiffness_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shaft_sizing", description="Mil boyutlandırma")
    parser.add_argument("input", help="YAML girdi dosyası")
    parser.add_argument("--output-dir", default="cikti", help="çıktı klasörü (varsayılan: cikti)")
    parser.add_argument("--pdf", action="store_true", help="PDF hesap raporu üretir")
    parser.add_argument("--step", action="store_true", help="milin STEP modelini üretir (cadquery gerekir)")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    try:
        return _run(args)
    except (InputError, ValueError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    inp = load_input(args.input)
    if args.step:
        if inp.fatigue is None:
            raise InputError("STEP modeli için 'fatigue.steps' (kademeler) gerekli. 'fatigue' bloğunu ekleyin.")
        import_cadquery()   # eksikse hesaplara başlamadan bildir
    if args.pdf:
        check_reportlab()

    stem, out_dir = Path(args.input).stem, Path(args.output_dir)
    a = Analysis(inp)
    print_report(inp, a.res)
    model = None
    if a.fres is not None:
        sres, stiff = a.sres, a.stiff       # hata varsa 2. aşama raporundan önce bildir
        print_fatigue_report(inp, a.fres, final=sres is None and stiff is None)
        if sres is not None:
            print_selection_report(inp, sres, final=stiff is None)
        cad = a.cad
        if args.step:
            model = create_step_model(inp, sres, out_dir / f"{stem}_mil.step")
        if (cad is not None and cad.fillets) or model is not None:
            print_cad_report(cad, model)
        if stiff is not None:
            print_stiffness_report(inp, stiff, a.overall)

    images = create_plots(a, out_dir, stem)
    if a.fres is not None:
        print("\nPNG dosyaları:")
        for _, p in images:
            print(f"  {p.resolve()}")
    else:
        print(f"\nDiyagramlar kaydedildi: {', '.join(str(p.resolve()) for _, p in images)}")

    if model is not None:
        print(f"STEP modeli: {model.path.resolve()}")
    if args.pdf:
        pdf = write_pdf(a, images, out_dir / f"{stem}_rapor.pdf", model)
        print(f"PDF raporu: {pdf.resolve()}")
    return 0


def exit_process(code: int) -> None:
    """Süreci sonlandırır.

    Bazı Windows kurulumlarında yalnızca "import cadquery" bile Python kapanırken bellek
    hatasına (çıkış kodu 139) yol açıyor. cadquery yüklendiyse bu kapanış adımı atlanır;
    dosyalar bu noktada yazılıp kapatılmıştır.
    """
    if "cadquery" in sys.modules:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)


if __name__ == "__main__":
    exit_process(main())

"""Komut satırı: python -m gear_sizing tasarım_dosyası"""

from __future__ import annotations

import argparse
import sys

from .design import design_pair
from .input_loader import load_gear_input
from .report import print_gear_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gear_sizing", description="Dişli çifti hesabı")
    parser.add_argument("input", help="dişli tasarım dosyası")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    try:
        print_gear_report(design_pair(load_gear_input(args.input)))
    except ValueError as exc:            # InputError ve DesignError da ValueError'dur
        print(f"HATA: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

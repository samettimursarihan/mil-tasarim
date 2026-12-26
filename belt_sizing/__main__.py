"""Komut satırı: python -m belt_sizing tasarım_dosyası"""

from __future__ import annotations

import argparse
import sys

from .design import design_belt
from .input_loader import load_belt_input
from .report import print_belt_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="belt_sizing", description="Kayış-kasnak hesabı")
    parser.add_argument("input", help="kayış-kasnak tasarım dosyası")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    try:
        design = design_belt(load_belt_input(args.input))
    except ValueError as exc:            # InputError ve DesignError da ValueError'dur
        print(f"HATA: {exc}", file=sys.stderr)
        return 1
    print_belt_report(design)
    return 0


if __name__ == "__main__":
    sys.exit(main())

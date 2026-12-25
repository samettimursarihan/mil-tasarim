"""Dişli çiftinin STEP modelini ayrı bir Python sürecinde üretir (bkz. shaft_sizing.step_worker)."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from shaft_sizing.step_worker import run_worker, worker_main

from .cad_model import GearModelResult

STEP_TIMEOUT_S = 300.0           # binlerce yüzeyli çark uzun sürer


def _worker_command(input_path: Path, step_path: Path, result_path: Path) -> list[str]:
    return [sys.executable, "-m", "gear_sizing.step_worker", str(input_path), str(step_path), str(result_path)]


def _parse_model(result: dict[str, Any], path: Path) -> tuple[Sequence[float], GearModelResult]:
    (v1, v2), (m1, m2) = ([float(v) for v in result[k]] for k in ("volumes", "masses"))
    return (v1, v2, m1, m2), GearModelResult(path, (v1, v2), (m1, m2), tuple(str(w) for w in result["warnings"]))


def generate_gear_step(data: dict[str, Any], path: str | Path, timeout: float | None = None) -> GearModelResult:
    """`data` (dişli tasarım dosyasının tamamı) için STEP dosyasını üretir. Başarısızlıkta Türkçe CadError verir."""
    return run_worker(data, path, _worker_command, _parse_model, STEP_TIMEOUT_S if timeout is None else timeout)


def _produce(data: Any, step_path: Path) -> dict[str, Any]:
    from .cad_model import create_gear_step
    from .design import design_pair
    from .input_loader import parse_gear_input

    design = design_pair(parse_gear_input(data))
    model = create_gear_step(design.inp, design.result, step_path)
    return {"volumes": list(model.volumes), "masses": list(model.masses), "warnings": list(model.warnings)}


if __name__ == "__main__":
    code = worker_main(sys.argv[1:], _produce)
    os._exit(code)      # cadquery'nin kapanış çökmesini atla (bkz. shaft_sizing.__main__.exit_process)

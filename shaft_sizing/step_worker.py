"""STEP modelini ayrı bir Python sürecinde üretir.

cadquery bazı Windows kurulumlarında süreç kapanırken çöküyor. Bu yüzden arayüz cadquery'yi
hiç yüklemez; `generate_step` alt süreci başlatır ve sonucu JSON dosyasından okur. Başarı, çıkış
koduna göre değil, geçerli JSON sonucuna ve STEP dosyasına göre belirlenir.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TypeVar

from .cad_model import CadError, ModelResult

Model = TypeVar("Model")
STEP_TIMEOUT_S = 120.0
STEP_HEADER = b"ISO-10303-21"


def cadquery_available() -> bool:
    """cadquery kurulu mu? Paketi yüklemeden bakar."""
    try:
        return importlib.util.find_spec("cadquery") is not None
    except ValueError:      # sys.modules içinde __spec__ değeri olmayan kayıt
        return False


def _worker_command(input_path: Path, step_path: Path, result_path: Path) -> list[str]:
    return [sys.executable, "-m", "shaft_sizing.step_worker", str(input_path), str(step_path), str(result_path)]


def run_worker(data: dict[str, Any], path: str | Path, command: Callable[[Path, Path, Path], list[str]],
               parse: Callable[[dict[str, Any], Path], tuple[Sequence[float], Model]], timeout: float) -> Model:
    """STEP dosyasını ayrı süreçte üretir ve süreçten gelen sonucu döndürür. Başarısızlıkta Türkçe CadError verir.

    command: (girdi, STEP, sonuç) yollarından süreç komutu. parse: sonuç sözlüğü ve STEP yolundan (sonlu ve artı olması
    gereken sayılar, model).
    """
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)        # eski dosya yeni sonuç sanılmasın
    try:
        with tempfile.TemporaryDirectory(dir=path.parent, ignore_cleanup_errors=True) as tmp:
            input_path, result_path = Path(tmp) / "input.json", Path(tmp) / "result.json"
            input_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            try:
                proc = subprocess.run(
                    command(input_path, path, result_path), timeout=timeout,
                    cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired as exc:
                raise CadError(f"STEP modeli {timeout:g} saniye içinde tamamlanamadı ve işlem durduruldu. "
                               "Tekrar deneyin.") from exc
            except OSError as exc:
                raise CadError("STEP üretimi için ayrı süreç başlatılamadı.") from exc
            return _read_result(result_path, path, proc.returncode, parse)
    except CadError:
        path.unlink(missing_ok=True)    # yarım kalmış dosya bırakma
        raise


def _read_result(result_path: Path, step_path: Path, returncode: int,
                 parse: Callable[[dict[str, Any], Path], tuple[Sequence[float], Model]]) -> Model:
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("error"):
            raise CadError(f"STEP modeli üretilemedi: {result['error']}")
        values, model = parse(result, step_path)
    except CadError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CadError("STEP modeli üretilemedi: ayrı süreç geçerli bir sonuç vermeden sonlandı "
                       f"(çıkış kodu {returncode}).") from exc
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise CadError("STEP modeli üretilemedi: hacim ya da kütle geçersiz.")
    if not step_path.is_file() or not step_path.read_bytes()[:64].lstrip().startswith(STEP_HEADER):
        raise CadError("STEP modeli üretilemedi: STEP dosyası oluşmadı ya da geçersiz.")
    return model


def worker_main(argv: list[str], produce: Callable[[Any, Path], dict[str, Any]]) -> int:
    """Alt süreç: girdiyi okur, produce(veri, STEP yolu) sonucunu ya da hatayı JSON dosyasına yazar."""
    input_path, step_path, result_path = map(Path, argv)
    try:
        result = produce(json.loads(input_path.read_text(encoding="utf-8")), step_path)
    except ValueError as exc:           # InputError, DesignError, CadError
        result = {"error": str(exc)}
    except Exception as exc:            # OpenCASCADE hataları
        result = {"error": f"CAD çekirdeği hata verdi ({type(exc).__name__})."}
    result_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 1 if "error" in result else 0


def generate_step(data: dict[str, Any], path: str | Path, timeout: float | None = None) -> ModelResult:
    """`data` (YAML sözlüğü) için STEP dosyasını üretir. Başarısızlıkta Türkçe CadError verir."""
    return run_worker(data, path, _worker_command, _parse_model, STEP_TIMEOUT_S if timeout is None else timeout)


def _parse_model(result: dict[str, Any], path: Path) -> tuple[Sequence[float], ModelResult]:
    values = [float(result[k]) for k in ("volume", "mass", "density")]
    return values, ModelResult(path, *values, tuple(str(w) for w in result["warnings"]))


def _produce(data: Any, step_path: Path) -> dict[str, Any]:
    from .cad_model import create_step_model
    from .input_loader import parse_input
    from .pipeline import Analysis

    inp = parse_input(data)
    model = create_step_model(inp, Analysis(inp).sres, step_path)
    return {"volume": model.volume, "mass": model.mass, "density": model.density, "warnings": list(model.warnings)}


def main(argv: list[str]) -> int:
    return worker_main(argv, _produce)


if __name__ == "__main__":
    code = main(sys.argv[1:])
    os._exit(code)      # cadquery'nin kapanış çökmesini atla (bkz. __main__.exit_process)

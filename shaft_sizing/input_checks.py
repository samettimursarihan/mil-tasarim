"""Dişli ve kayış tasarım dosyalarının ortak denetleyicileri: aralık, tam sayı, seçenek, alt blok, ad, dosyayı okuma."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .fatigue_tables import ascii_key
from .input_loader import InputError, _as_number, _check_keys
from .text_report import plain

REPORT_FIELDS = ("project", "author")


def _in_range(value: Any, path: str, label: str, low: float, high: float, unit: str = "") -> float:
    number = _as_number(value, path)
    if not low <= number <= high:
        raise InputError(f"{label} ('{path}') {plain(low)}…{plain(high)}{unit} arasında olmalı (girilen: {plain(number)}).")
    return number


def _above_zero(value: Any, path: str, label: str, high: float | None = None) -> float:
    number = _as_number(value, path)
    if number <= 0 or high is not None and number > high:
        limit = "sıfırdan büyük" + (f" ve en çok {plain(high)}" if high is not None else "")
        raise InputError(f"{label} ('{path}') {limit} olmalı (girilen: {plain(number)}).")
    return number


def _at_least(value: Any, path: str, label: str, low: float) -> float:
    number = _as_number(value, path)
    if number < low:
        raise InputError(f"{label} ('{path}') en az {plain(low)} olmalı (girilen: {plain(number)}).")
    return number


def _integer(value: Any, path: str, label: str, low: int, high: int) -> int:
    number = _as_number(value, path)
    if number != int(number) or not low <= number <= high:
        raise InputError(f"{label} ('{path}') {low}…{high} arasında bir tam sayı olmalı (girilen: {plain(number)}).")
    return int(number)


def _boolean(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        raise InputError(f"'{path}' true ya da false olmalı (girilen: {value!r}).")
    return value


def _exactly_one(data: dict[str, Any], names: tuple[str, str], root: str) -> str:
    """İki alandan verileni; ikisi de varsa ya da ikisi de yoksa hata. root: iletide alanların önüne yazılan blok."""
    given = [n for n in names if n in data]
    both = f"'{root}.{names[0]}' ya da '{root}.{names[1]}'"
    if not given:
        raise InputError(f"Zorunlu alan eksik: {both}. Birini girin.")
    if len(given) == 2:
        raise InputError(f"{both} alanlarından yalnız biri verilmeli, ikisi birden değil.")
    return given[0]


def _block(data: dict[str, Any], name: str, required: tuple[str, ...], optional: tuple[str, ...],
           root: str) -> dict[str, Any]:
    """İsteğe bağlı alt blok; yoksa boş sözlük."""
    if data.get(name) is None:
        return {}
    _check_keys(data[name], dict.fromkeys(required), f"{root}.{name}", set(optional))
    return data[name]


def _parse_report(data: dict[str, Any]) -> dict[str, str]:
    """PDF raporunun kapağı: proje adı ve hazırlayan."""
    report = data.get("report")
    if report is None:
        return {}
    _check_keys(report, {}, "report", set(REPORT_FIELDS))
    for name, value in report.items():
        if value is not None and not isinstance(value, str):
            raise InputError(f"'report.{name}' bir metin olmalı (girilen: {value!r}).")
    return {name: (value or "").strip() for name, value in report.items()}


def find_name(name: Any, names: tuple[str, ...]) -> str | None:
    """Listedeki yazılışı; büyük/küçük harf ve Türkçe harfsiz yazım fark etmez. Yoksa None."""
    if not isinstance(name, str):
        return None
    return {ascii_key(n): n for n in names}.get(ascii_key(name))


def read_design(path: str | Path) -> Any:
    """Tasarım dosyasının içeriği, doğrulanmamış."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"Tasarım dosyası bulunamadı: {p}")
    try:
        with p.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise InputError(f"Tasarım dosyası okunamadı, biçim hatası var: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise InputError("Tasarım dosyası UTF-8 olarak okunamadı. Dosyayı UTF-8 kodlamasıyla kaydedin.") from exc
    if data is None:
        raise InputError("Tasarım dosyası boş.")
    return data

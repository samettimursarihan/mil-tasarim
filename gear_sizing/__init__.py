"""Dişli çifti hesabı: geometri, kuvvetler, diş dibi ve yüzey basıncı emniyeti."""

from .design import design_pair
from .geometry import involute_start
from .input_loader import load_gear_input, parse_gear_input
from .strength import tooth_form

__all__ = ["design_pair", "involute_start", "load_gear_input", "parse_gear_input", "tooth_form"]

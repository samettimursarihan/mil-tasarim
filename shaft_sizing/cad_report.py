"""4. aşama terminal raporu: yuvarlatma kontrolleri, mil modeli ve uyarılar."""

from __future__ import annotations

from collections.abc import Callable

from .assembly import num_mm
from .cad_checks import CadCheckResult
from .cad_model import ModelResult
from .report import fmt


def print_cad_report(cad: CadCheckResult | None, model: ModelResult | None,
                     out: Callable[[str], None] = print, details_only: bool = False) -> None:
    """details_only=True: uyarı listesi yazılmaz (PDF bunu özet bölümünde gösterir)."""
    out("")
    out("=" * 64)
    out("4. AŞAMA – MİL GEOMETRİSİ")
    out("=" * 64)
    if cad is not None and cad.fillets:
        out("")
        out("1. Yuvarlatmalar (d: küçük çap)")
        out("-------------------------------")
        for f in cad.fillets:
            state = "aralıkta" if f.in_range else "ARALIK DIŞI"
            out(f"x = {num_mm(f.x)} mm (Ø{num_mm(f.d_small)}/Ø{num_mm(f.d_large)}): r = {num_mm(f.radius)} mm")
            out(f"  yarıçap farkı = ({num_mm(f.d_large)} − {num_mm(f.d_small)})/2 = "
                f"{num_mm((f.d_large - f.d_small) / 2)} mm > r")
            out(f"  d/20…d/10 = {num_mm(f.d_small / 20)}…{num_mm(f.d_small / 10)} mm → {state}")
            out(f"  r/d = {num_mm(f.radius)}/{num_mm(f.d_small)} = {fmt(f.ratio, 3)}")
    if model is not None:
        out("")
        out("2. Mil modeli (STEP)")
        out("--------------------")
        out(f"V = {fmt(model.volume * 1e9, 1)} mm³ (CAD modelinden)")
        out("m = V·ρ")
        out(f"  = {fmt(model.volume * 1e9, 1)}·10⁻⁹·{fmt(model.density, 0)} = {fmt(model.mass, 4)} kg")
    if details_only:
        return
    notices = [f"{n.kind}: {n.text}" for n in cad.notices] if cad is not None else []
    notices += [f"UYARI: {w}" for w in model.warnings] if model is not None else []
    if notices:
        out("")
        out("Geometri uyarıları:")
        for n in notices:
            out(f"  • {n}")

"""Dişli hesabının kendi içinde tutarlılığı: rastgele çiftler ve diş dibinin takımla açma benzetimi."""
import math
import random
from functools import cache

import pytest

from gear_sizing.geometry import involute, tool_tip_half_width
from gear_sizing.input_loader import parse_gear_input
from gear_sizing.strength import tooth_form
from shaft_sizing.calculations import element_forces
from shaft_sizing.input_loader import DesignError
from shaft_sizing.models import GearInput
from tests.disli_ornekleri import design

COUNT = 300
NAMES = ("16MnCr5", "42CrMo4V", "GG-25", "GGG-60", "St60", "31CrMoV9V")


def random_gear(rng, **fixed):
    z1 = rng.randint(12, 60)
    data = {
        "torque_nm": round(10 ** rng.uniform(0.5, 4), 2), "speed_rpm": rng.randint(20, 4000),
        "teeth": [z1, rng.randint(z1, 6 * z1)], "module_mm": rng.choice([1, 1.5, 2.5, 4, 7, 12, 25]),
        "quality": rng.randint(4, 12), "materials": [rng.choice(NAMES), rng.choice(NAMES)],
        "application_factor": round(rng.uniform(1, 2.5), 2), "helix_angle_deg": rng.choice([0, 0, 8, 15.5, 30]),
        "pressure_angle_deg": rng.choice([15, 20, 20, 22.5]),
        "profile_shift": [round(rng.uniform(-0.3, 0.7), 3), round(rng.uniform(-0.5, 0.7), 3)],
    }
    data["width_mm"] = round(data["module_mm"] * rng.uniform(4, 25), 1)
    return data | fixed


def collect(make, count=COUNT, seed=11):
    """Yapılabilen ilk `count` rastgele çift."""
    rng, found = random.Random(seed), []
    while len(found) < count:
        data = {"gear_pair": make(rng)}
        try:
            found.append((parse_gear_input(data), design(data).result))
        except DesignError:
            continue
    return found


@cache
def pairs():
    return collect(random_gear)


def test_tooth_thicknesses_fill_the_pitch():
    """Yuvarlanma dairesinde iki dişin kalınlıkları toplamı bir adımdır (boşluksuz çift)."""
    for inp, r in pairs():
        total = sum(dw * ((math.pi / 2 + 2 * x * math.tan(inp.pressure_angle)) / z + involute(r.alpha_t)
                          - involute(r.alpha_wt)) for dw, x, z in zip(r.dw, r.x, inp.teeth))
        assert total == pytest.approx(math.pi * r.dw[0] / inp.teeth[0], rel=1e-9)


def test_contact_stress_is_the_hertz_stress_of_two_cylinders():
    spur = [(inp, r) for inp, r in pairs() if inp.helix_angle == 0]
    assert len(spur) > 80
    for inp, r in spur:
        compliance = sum((1 - m.poisson ** 2) / m.e_modulus for m in inp.materials)
        hertz = math.sqrt(r.fn / (math.pi * r.width) * sum(1 / rho for rho in r.curvature) / compliance)
        assert r.p_h0 / r.z_eps == pytest.approx(hertz, rel=1e-9)
        assert sum(r.curvature) == pytest.approx(r.line_length, rel=1e-9)


def test_equal_gears_have_equal_results():
    def equal(rng):
        data = random_gear(rng)
        z, x, m = data["teeth"][0], data["profile_shift"][0], data["materials"][0]
        return data | {"teeth": [z, z], "profile_shift": [x, x], "materials": [m, m]}
    pair_fields = ("d", "db", "dw", "da", "df", "tip_thickness", "x_min", "y_fa", "y_sa", "sigma_f", "s_f", "z_bd", "p_h",
                   "s_h")
    for _, r in collect(equal):
        for name in pair_fields:
            first, second = getattr(r, name)
            assert first == pytest.approx(second, rel=1e-9), name


def test_required_module_agrees_with_the_design_formulas():
    """Genişlik oranıyla gerekli modül, dibe ve yüzeye göre modül formüllerinin verdiği değerdir."""
    def with_ratio(rng):
        data = random_gear(rng, width_ratio=round(rng.uniform(2, 10), 2))
        del data["width_mm"]
        return data
    for inp, r in collect(with_ratio):
        z1, cos_b, u = inp.teeth[0], math.cos(inp.helix_angle), r.ratio
        psi = r.width / (math.pi * r.module)            # yuvarlanmış genişliğin oranı
        root = max((2 / math.pi * r.torque * cos_b / (z1 * psi * allow) * y_fa * y_sa * r.y_eps * r.y_beta
                    * r.k_a * r.k_v * r.k_f_beta * r.k_f_alpha) ** (1 / 3)
                   for allow, y_fa, y_sa in zip(r.sigma_f_allow, r.y_fa, r.y_sa))
        flank = max((2 / math.pi * r.torque * cos_b ** 2 / (z1 ** 2 * psi) * (u + 1) / u
                     * r.k_a * r.k_v * r.k_h_beta * r.k_h_alpha
                     * (z * r.z_h * r.z_e * r.z_eps * r.z_beta / allow) ** 2) ** (1 / 3)
                    for allow, z in zip(r.p_h_allow, r.z_bd))
        assert r.required_module == pytest.approx((root, flank), rel=1e-9)


def test_required_module_with_a_fixed_width():
    for inp, r in pairs():
        assert r.required_module == pytest.approx((r.module * math.sqrt(inp.root_safety / min(r.s_f)),
                                                   r.module * inp.flank_safety / min(r.s_h)), rel=1e-12)


def test_shaft_program_finds_the_same_forces():
    for _, r in pairs():
        for diameter, torque in zip(r.dw, (r.torque, r.torque_wheel)):
            forces = element_forces(GearInput(0.1, diameter / 1e3, r.alpha_wn, r.beta_w), torque / 1e3)
            assert (forces.tangential, forces.radial, forces.axial) == pytest.approx((r.ft_w, r.fr, r.fa), rel=1e-9)


def test_given_center_distance_leads_back_to_the_same_pair():
    for inp, r in pairs()[:100]:
        shifts = {"center_distance_mm": r.center_distance, "pinion_shift": r.x[0]}
        data = {"torque_nm": inp.torque / 1e3, "speed_rpm": inp.speed_rpm, "teeth": list(inp.teeth),
                "module_mm": inp.module, "width_mm": inp.width, "quality": inp.quality,
                "materials": [m.name for m in inp.materials], "application_factor": inp.application_factor,
                "helix_angle_deg": round(math.degrees(inp.helix_angle), 9),
                "pressure_angle_deg": round(math.degrees(inp.pressure_angle), 9)}
        again = design({"gear_pair": data | shifts}).result
        assert again.x == pytest.approx(r.x, abs=1e-7) and again.s_f == pytest.approx(r.s_f, rel=1e-6)


# ------------------------------------------------------------------ takımla açmanın benzetimi

def root_section(z, x, tip_ratio, alpha, hf, rf):
    """(sFn, hFa, ρF): takım ucunun açtığı eğri üzerinde sayısal olarak bulunan 30° teğet noktasından (β = 0)."""
    r, e = z / 2, tool_tip_half_width(alpha, hf, rf)

    def fillet(t):
        """Eğrinin noktası; diş ekseni y, dişlinin merkezi (0, 0)."""
        y = hf - rf - x + rf * math.sin(t)
        along = y / math.tan(t)
        phi = (e + rf * math.cos(t) - along) / r
        radius, psi = math.hypot(along, r - y), math.pi / z - math.atan2(along, r - y) - phi
        return radius * math.sin(psi), radius * math.cos(psi)

    def derivative(f, t, h):
        return [(8 * (b - c) - (a - d)) / (12 * h) for a, b, c, d in zip(f(t + 2 * h), f(t + h), f(t - h), f(t - 2 * h))]

    def slope(t):
        """Eğrinin teğetinin diş ekseniyle açısı."""
        dx, dy = derivative(fillet, t, 1e-4)
        return math.atan2(abs(dx), abs(dy))

    # Kök dairesinden (t = π/2, teğet eksene dik) yan yüze doğru nokta nokta; 30° ilk geçildiği yer inceltilir
    points = [math.pi / 2 - i * (math.pi / 2 - alpha) / 400 for i in range(1, 400)]
    high = next(i for i, t in enumerate(points) if slope(t) < math.pi / 6)
    a, b = points[high - 1], points[high]
    for _ in range(60):
        middle = (a + b) / 2
        a, b = (a, middle) if slope(middle) < math.pi / 6 else (middle, b)
    half, height = fillet(a)
    (dx, dy), step = derivative(fillet, a, 1e-4), 1e-3
    ddx, ddy = derivative(lambda t: derivative(fillet, t, step), a, step)
    curvature = abs(dx * ddy - dy * ddx) / math.hypot(dx, dy) ** 3

    # Diş başı köşesindeki yan yüz normalinin diş eksenini kestiği yer
    rb = r * math.cos(alpha)

    def flank(radius):
        angle = (math.pi / 2 + 2 * x * math.tan(alpha)) / z + involute(alpha) - involute(math.acos(rb / radius))
        return radius * math.sin(angle), radius * math.cos(angle)

    tip = r + tip_ratio / 2
    (px, py), (tx, ty) = flank(tip), derivative(flank, tip, 1e-5)
    crossing = py + px * tx / ty            # normal doğrultusu (−ty, tx)
    return 2 * half, crossing - height, 1 / curvature


@pytest.mark.parametrize("z, x, alpha, hf, rf", [
    (20, 0, 20, 1.25, 0.375), (12, 0, 20, 1.25, 0.375), (10, 0, 20, 1.25, 0.375), (9, 0.1, 20, 1.25, 0.3),
    (17, 0.5, 20, 1.25, 0.375), (30, -0.3, 20, 1.25, 0.375), (20, -0.4, 20, 1.4, 0.2), (60, 0.2, 20, 1.25, 0.25),
    (150, 0, 20, 1.25, 0.375), (25, 0, 25, 1.25, 0.3), (40, 0.4, 15, 1.25, 0.4), (14, 0, 15, 1.1, 0.2),
])
def test_tooth_form_agrees_with_the_generated_fillet(z, x, alpha, hf, rf):
    alpha, tip_ratio = math.radians(alpha), 2 * (1 + x)
    form = tooth_form(z, x, tip_ratio, alpha, hf, rf)
    assert (form.s_fn, form.h_fa, form.rho_f) == pytest.approx(root_section(z, x, tip_ratio, alpha, hf, rf), rel=1e-4)

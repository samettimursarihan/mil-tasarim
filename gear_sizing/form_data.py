"""Dişli formu ile tasarım dosyası arasındaki dönüşüm. Streamlit'e bağlı değildir, hesap yapmaz.

Form, düz bir sözlüktür. Dosyadan gelen sayılar float ya da None (boş), kullanıcının yazdıkları metindir; sayı yazımının
kuralları mil formununkilerdir. Dişliye özel alanların adı pinyonda `pinion_`, çarkta `wheel_` ile başlar. Dosyanın
yazımını (true/false, auto, köşeli liste) gösterecek hatalar burada, formdaki alan adıyla verilir; öteki doğrulamalar
`input_loader.parse_gear_input` ile yapılır.
"""

from __future__ import annotations

import math
from typing import Any

import yaml

from shaft_sizing.form_data import (
    HAND_CHOICES,
    _chosen,
    _dict,
    _NotRepresentable,
    _number,
    _required,
    _text,
    is_blank,
    is_positive,
)
from shaft_sizing.input_checks import REPORT_FIELDS, find_name
from shaft_sizing.input_loader import AUTO, DesignError, InputError, is_auto

from .body import keyway_size
from .formatting import plain
from .input_loader import (
    AT_LEAST_ONE,
    CAST_DENSITY,
    OPTIONAL,
    POSITIVE,
    POSITIVE_PAIRS,
    REQUIRED,
    REVERSING_ROOT_SAFETY,
    ROOT,
    STEEL_DENSITY,
    STEEL_E_GPA,
    parse_gear_input,
)
from .models import GEAR_NAMES, Tool
from .tables import DRIVERS, MACHINES, materials

GEARS = ("pinion", "wheel")
TITLES = tuple(name.capitalize() for name in GEAR_NAMES)

# Seçim listeleri
POWER, TORQUE = LOAD_CHOICES = ("Güç", "Pinyondaki tork")
WIDTH, WIDTH_RATIO = WIDTH_CHOICES = ("Genişlik b", "Genişlik oranı ψ")
KA_TABLE, KA_GIVEN = KA_CHOICES = ("Tablodan", "Elle")
SHIFTS, DISTANCE = SHIFT_CHOICES = ("x1 ve x2", "Eksen aralığı a")
QUALITIES = tuple(str(q) for q in range(4, 13))
MANUAL = "Elle gir"
SOFT, HARD, CAST = SURFACE_CHOICES = ("Sertleştirilmemiş", "Sertleştirilmiş", "Dökme demir")

# Biri yazılan alan çiftleri: form alanı → (seçimlerin dosyadaki alanı ve iletideki adı)
LOADS = {POWER: ("power_kw", "Güç"), TORQUE: ("torque_nm", "Pinyondaki tork")}
WIDTHS = {WIDTH: ("width_mm", "Genişlik b"), WIDTH_RATIO: ("width_ratio", "Genişlik oranı ψ")}

# Elle girilen malzeme: dosyadaki alan → (iletideki ad, zorunlu mu)
MATERIAL_FIELDS: dict[str, tuple[str, bool]] = {
    "root_strength_mpa": ("dip mukavemeti σFM", True),
    "contact_strength_mpa": ("yüzey mukavemeti pHlim", True),
    "e_gpa": ("elastiklik modülü E", False),
    "poisson": ("Poisson oranı ν", False),
    "density_kg_m3": ("yoğunluk", False),
}
DEFAULT_POISSON = 0.3
CAST_E_NEEDED = ("Dökme demirde bu değer girilmelidir: kır dökme demirde yaklaşık 118, temperde 170, küresel grafitlide 173 "
                 "GPa.")
# Boşken 0 değil, görünen varsayılanı olan alanlar: form alanı → (iletideki ad, varsayılan)
DEFAULTS: dict[str, tuple[str, float]] = {
    "helix_angle_deg": ("Helis açısı β", 0.0),
    "pressure_angle_deg": ("Kavrama açısı αn", 20.0),
    "x1": ("Profil kaydırma x1", 0.0),
    "x2": ("Profil kaydırma x2", 0.0),
    "dedendum": ("Takımın baş yüksekliği hf", Tool.dedendum),
    "tip_radius": ("Takımın uç yarıçapı ρf", Tool.tip_radius),
}
SAFETIES = {"root": ("root_safety", "Diş dibi emniyeti SFmin"), "flank": ("flank_safety", "Yüzey emniyeti SHmin")}
DEFAULT_ROOT_SAFETY, DEFAULT_FLANK_SAFETY, DEFAULT_KH_BETA = 1.4, 1.2, 1.25
FACTOR_NAMES = {
    "kv": "KV", "kh_beta": "KHβ", "kf_beta": "KFβ", "kh_alpha": "KHα", "kf_alpha": "KFα", "z_l": "ZL", "z_v": "ZV",
    "z_r": "ZR", "y_nt": "YNT", "y_delta_rel": "YδrelT", "y_r_rel": "YRrelT", "y_x": "YX", "z_nt": "ZNT", "z_w": "ZW",
    "z_x": "ZX", "z_bd": "ZB/ZD",
}
SINGLE_FACTORS, PAIR_FACTORS = (*AT_LEAST_ONE, *POSITIVE), POSITIVE_PAIRS      # iki dişli için ortak; dişli dişli
COMPUTED, UNIT = "hesaplanır", "1"
SHAFT_DESIGN = "Bu bir mil tasarımı; Mil sayfasında açın."
# Hesabın iletilerinde dosya yazımını gösteren parçalar → formdaki karşılığı
FORM_WORDS = {" (reversing: true)": "", "factors.kv ile girin": "Faktörler sekmesinden girin",
              "factors.kh_beta girin": "Faktörler sekmesinden daha büyük bir KHβ girin"}


def gear_field(i: int, name: str) -> str:
    """Dişliye (0 pinyon, 1 çark) özel alanın formdaki adı."""
    return f"{GEARS[i]}_{name}"


def has_bore(form: dict[str, Any], i: int) -> bool:
    """Göbek deliği girilmiş mi? Yuva yalnız o zaman açılabilir."""
    return is_positive(form[gear_field(i, "bore_mm")])


def form_words(text: str) -> str:
    """Hesabın uyarı ya da notu, dosyadaki alan adları yerine formdaki karşılıklarıyla."""
    for old, new in FORM_WORDS.items():
        text = text.replace(old, new)
    return text


# --------------------------------------------------------------------------- boş alanda geçerli olan değer

def material_hints(surface: str | None) -> dict[str, str]:
    """Elle girilen malzemede boş bırakılabilen alanlar → boşken geçerli değer. Dökme demirde E boş bırakılamaz."""
    cast = surface == CAST
    return {"e_gpa": "" if cast else plain(STEEL_E_GPA), "poisson": plain(DEFAULT_POISSON),
            "density_kg_m3": plain(CAST_DENSITY if cast else STEEL_DENSITY)}


def root_safety_hint(reversing: bool) -> str:
    return plain(REVERSING_ROOT_SAFETY if reversing else DEFAULT_ROOT_SAFETY)


def factor_hint(name: str, form: dict[str, Any]) -> str:
    """Boş faktörde geçerli olan: '1,25', '1' ya da 'hesaplanır'. ZL, ZV ve ZR yağ bilgisi girildiyse hesaplanır."""
    if name == "kh_beta":
        return plain(DEFAULT_KH_BETA)
    if name in ("z_l", "z_v"):
        return UNIT if is_blank(form["viscosity_40_mm2s"]) else COMPUTED
    if name == "z_r":
        return UNIT if all(is_blank(form[gear_field(i, "rz_um")]) for i in (0, 1)) else COMPUTED
    return COMPUTED if name in (*AT_LEAST_ONE, "y_x", "z_bd") else UNIT


# --------------------------------------------------------------------------- dosya → form

def _block(gear: dict[str, Any], name: str, allowed: tuple[str, ...]) -> dict[str, Any]:
    return _dict(gear.get(name), set(allowed))


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise _NotRepresentable
    return value


def _both(value: Any, convert) -> tuple[Any, Any]:
    """Tek değer ya da [pinyon, çark]."""
    if not isinstance(value, list):
        return convert(value), convert(value)
    if len(value) != 2:
        raise _NotRepresentable
    return convert(value[0]), convert(value[1])


def _pair_of(value: Any, convert) -> tuple[Any, Any]:
    """İki öğeli liste; yoksa iki boş alan."""
    if value is not None and not isinstance(value, list):
        raise _NotRepresentable
    return _both(value, convert)


def _which(gear: dict[str, Any], choices: dict[str, tuple[str, str]]) -> str:
    """Alan çiftinden dosyada yazılı olanın formdaki seçimi; ikisi de yoksa ilki."""
    given = [choice for choice, (field, _) in choices.items() if field in gear]
    if len(given) > 1:
        raise _NotRepresentable
    return given[0] if given else next(iter(choices))


def _convert_material(item: Any, i: int) -> dict[str, Any]:
    form: dict[str, Any] = {gear_field(i, name): None for name in ("material", *MATERIAL_FIELDS)}
    form[gear_field(i, "surface")] = SOFT
    if isinstance(item, dict):
        _dict(item, {*MATERIAL_FIELDS, "hardened", "cast_iron"})
        hardened, cast = (_bool(item.get(name, False)) for name in ("hardened", "cast_iron"))
        if hardened and cast:
            raise _NotRepresentable
        form[gear_field(i, "material")] = MANUAL
        form[gear_field(i, "surface")] = CAST if cast else HARD if hardened else SOFT
        form.update({gear_field(i, name): _number(item.get(name)) for name in MATERIAL_FIELDS})
    elif item is not None:
        name = find_name(item, tuple(materials()))
        if name is None:
            raise _NotRepresentable
        form[gear_field(i, "material")] = name
    return form


def _name(value: Any, names: tuple[str, ...]) -> str | None:
    if value is None:
        return None
    if (name := find_name(value, names)) is None:
        raise _NotRepresentable
    return name


def _convert(data: Any) -> dict[str, Any]:
    top = _dict(data, {ROOT, "report"})
    if ROOT not in top:
        raise _NotRepresentable
    gear = _dict(top.get(ROOT), {*REQUIRED, *OPTIONAL})
    form: dict[str, Any] = {"speed_rpm": _number(gear.get("speed_rpm"))}

    for kind, choices in (("load", LOADS), ("width", WIDTHS)):
        form[kind] = _which(gear, choices)
        form.update({field: _number(gear.get(field)) for field, _ in choices.values()})
    form["z1"], form["z2"] = _pair_of(gear.get("teeth"), _number)
    module = gear.get("module_mm")
    form["module_auto"] = is_auto(module)
    form["module_mm"] = None if form["module_auto"] else _number(module)
    quality = _number(gear.get("quality"))
    form["quality"] = None if quality is None else _chosen(quality, {q: float(q) for q in QUALITIES})

    if "application_factor" in gear and "application" in gear:
        raise _NotRepresentable
    application = _block(gear, "application", ("driver", "machine"))
    form["ka"] = KA_GIVEN if "application_factor" in gear else KA_TABLE
    form["driver"], form["machine"] = (_name(application.get(f), names) for f, names in
                                       (("driver", DRIVERS), ("machine", MACHINES)))
    form["application_factor"] = _number(gear.get("application_factor"))
    form["reversing"] = _bool(gear.get("reversing", False))
    form["pinion_hand"] = _chosen(gear.get("pinion_hand", "right"), HAND_CHOICES)

    shifts = gear.get("profile_shift")
    if shifts is not None and "center_distance_mm" in gear or "pinion_shift" in gear and "center_distance_mm" not in gear:
        raise _NotRepresentable
    form["shift"] = DISTANCE if "center_distance_mm" in gear else SHIFTS
    form["center_distance_mm"], form["pinion_shift"] = (_number(gear.get(f)) for f in ("center_distance_mm", "pinion_shift"))
    x1, x2 = _pair_of([0, 0] if shifts is None else shifts, _number)
    tool = _block(gear, "tool", ("dedendum", "tip_radius"))
    values = {"helix_angle_deg": gear.get("helix_angle_deg", 0), "pressure_angle_deg": gear.get("pressure_angle_deg", 20),
              "x1": x1, "x2": x2, "dedendum": tool.get("dedendum", Tool.dedendum),
              "tip_radius": tool.get("tip_radius", Tool.tip_radius)}
    form.update({field: _number(value) for field, value in values.items()})

    for i, item in enumerate(_pair_of(gear.get("materials"), lambda m: m)):
        form.update(_convert_material(item, i))
    bores, keyways = _both(gear.get("bore_mm"), _number), _both(gear.get("keyway", False), _bool)
    for i in (0, 1):
        form[gear_field(i, "bore_mm")] = bores[i] or None        # 0: deliksiz, formda boş alan
        form[gear_field(i, "keyway")] = keyways[i]

    safety = _block(gear, "safety", tuple(SAFETIES))
    form.update({field: _number(safety.get(name)) for name, (field, _) in SAFETIES.items()})
    lubrication = _block(gear, "lubrication", ("viscosity_40_mm2s", "roughness_rz_um"))
    form["viscosity_40_mm2s"] = _number(lubrication.get("viscosity_40_mm2s"))
    form["pinion_rz_um"], form["wheel_rz_um"] = _both(lubrication.get("roughness_rz_um"), _number)
    factors = _block(gear, "factors", (*SINGLE_FACTORS, *POSITIVE_PAIRS))
    form.update({name: _number(factors.get(name)) for name in SINGLE_FACTORS})
    for name in POSITIVE_PAIRS:
        form[gear_field(0, name)], form[gear_field(1, name)] = _both(factors.get(name), _number)

    report = _dict(top.get("report"), set(REPORT_FIELDS))
    form.update({field: _text(report.get(field)) for field in REPORT_FIELDS})
    return form


def form_from_data(data: Any) -> dict[str, Any]:
    """Tasarım dosyasından okunmuş sözlüğü forma çevirir.

    Okunabilen ama hesaba uymayan değerler (ör. güç 0) ve eksik alanlar forma aktarılır; kullanıcı formda düzeltir.
    Forma sığmayan dosyada doğrulama hatası yükseltilir.
    """
    if isinstance(data, dict) and ROOT not in data and ("bearings" in data or "elements" in data):
        raise InputError(SHAFT_DESIGN)
    problem = InputError("Tasarım dosyasının yapısı dişli girdisine uymuyor.")
    try:
        parse_gear_input(data)
    except InputError as exc:
        problem = exc
    except (OverflowError, TypeError, RecursionError):
        problem = InputError("Dosyada kabul edilmeyen bir değer var (ör. çok büyük sayı).")
    try:
        return _convert(data)
    except _NotRepresentable:
        raise problem from None


# --------------------------------------------------------------------------- form → dosya

def _choice(value: str | None, label: str) -> str:
    if not value:
        raise InputError(f"{label} seçilmedi. Listeden seçin.")
    return value


def _merged(first: Any, second: Any) -> Any:
    """İki dişlinin değeri eşitse tek değer, değilse [pinyon, çark]."""
    return first if first == second else [first, second]


def _optional_pair(form: dict[str, Any], name: str, label: str) -> Any:
    """İki dişliye ayrı girilen, boş bırakılabilen değer; ikisi de boşsa None."""
    values = [form[gear_field(i, name)] for i in (0, 1)]
    empty = [i for i in (0, 1) if is_blank(values[i])]
    if len(empty) == 2:
        return None
    if empty:
        raise InputError(f"{label}, {GEAR_NAMES[empty[0]]} boş. İki dişli için de girin ya da ikisini de boş bırakın.")
    return _merged(*(_required(v, f"{label}, {gear}") for v, gear in zip(values, GEAR_NAMES)))


def _changed(form: dict[str, Any], fields: tuple[str, ...]) -> dict[str, int | float]:
    """Alanlardan varsayılanı dışındakiler."""
    values = {field: _required(form[field], DEFAULTS[field][0]) for field in fields}
    return {field: value for field, value in values.items() if value != DEFAULTS[field][1]}


def _material(form: dict[str, Any], i: int) -> str | dict[str, Any]:
    name = _choice(form[gear_field(i, "material")], f"{TITLES[i]} malzemesi")
    if name != MANUAL:
        return name
    surface = form[gear_field(i, "surface")]
    if surface == CAST and is_blank(form[gear_field(i, "e_gpa")]):
        raise InputError(f"{TITLES[i]}, {MATERIAL_FIELDS['e_gpa'][0]} boş. {CAST_E_NEEDED}")
    item: dict[str, Any] = {}
    for field, (label, needed) in MATERIAL_FIELDS.items():
        value = form[gear_field(i, field)]
        if needed or not is_blank(value):
            item[field] = _required(value, f"{TITLES[i]}, {label}")
    return item | {HARD: {"hardened": True}, CAST: {"cast_iron": True}}.get(surface, {})


def _body(form: dict[str, Any]) -> dict[str, Any]:
    """Göbek delikleri ve feder yuvaları. Delik boş ya da 0 iken yuva yazılmaz."""
    bores, keyways = [], []
    for i, title in enumerate(("Pinyonun", "Çarkın")):
        text = form[gear_field(i, "bore_mm")]
        bore = 0 if is_blank(text) else _required(text, f"{TITLES[i]}, göbek deliği")
        keyway = has_bore(form, i) and bool(form[gear_field(i, "keyway")])
        if keyway:
            try:
                keyway_size(bore)
            except DesignError as exc:
                raise InputError(f"{title} {plain(bore)} mm çaplı deliğine feder yuvası açılamaz: DIN 6885 tablosu "
                                 "12 < d ≤ 50 mm içindir. Çapı değiştirin ya da feder yuvasını kapatın.") from exc
        bores.append(bore)
        keyways.append(keyway)
    result: dict[str, Any] = {}
    if any(bores):
        result["bore_mm"] = _merged(*bores)
    if any(keyways):
        result["keyway"] = _merged(*keyways)
    return result


def form_to_data(form: dict[str, Any]) -> dict[str, Any]:
    """Formu parse_gear_input'a verilecek sözlüğe çevirir. Boş zorunlu alanda ya da seçilmemiş listede InputError verir.

    Yalnız seçili seçeneğin alanları yazılır; varsayılanı formda sayı olarak duran alanlar değişmediyse yazılmaz.
    SFmin ve SHmin doluysa hep yazılır: SFmin'in varsayılanı, dişler iki yönde zorlanınca değişir."""
    gear: dict[str, Any] = {}
    field, label = LOADS[form["load"]]
    gear[field] = _required(form[field], label)
    gear["speed_rpm"] = _required(form["speed_rpm"], "Pinyonun devri n1")
    z1, z2 = (_required(form[z], f"Diş sayısı {z}") for z in ("z1", "z2"))
    if z1 > z2:
        raise InputError(f"Pinyon küçük dişlidir, z1 ≤ z2 olmalı (girilen: z1 = {plain(z1)}, z2 = {plain(z2)}). İki değerin "
                         "yerini değiştirin; devir ve güç de küçük dişlinindir.")
    gear["teeth"] = [z1, z2]
    by_distance = form["shift"] == DISTANCE
    if by_distance and form["module_auto"]:
        raise InputError("Eksen aralığı a seçiliyken modülü program seçemez. “Modülü program seçsin”i kapatıp modülü girin ya da "
                         "Profil kaydırma sekmesinde “x1 ve x2”yi seçin.")
    gear["module_mm"] = AUTO if form["module_auto"] else _required(form["module_mm"], "Modül mn")
    field, label = WIDTHS[form["width"]]
    gear[field] = _required(form[field], label)
    angles = _changed(form, ("helix_angle_deg", "pressure_angle_deg"))
    gear |= angles
    if is_positive(form["helix_angle_deg"]) and (hand := HAND_CHOICES[form["pinion_hand"]]) != "right":
        gear["pinion_hand"] = hand
    if by_distance:
        gear["center_distance_mm"] = _required(form["center_distance_mm"], "Eksen aralığı a")
        if not is_blank(form["pinion_shift"]):
            gear["pinion_shift"] = _required(form["pinion_shift"], "Profil kaydırma x1")
    elif shifts := _changed(form, ("x1", "x2")):
        gear["profile_shift"] = [shifts.get("x1", 0), shifts.get("x2", 0)]
    if tool := _changed(form, ("dedendum", "tip_radius")):
        gear["tool"] = tool

    gear["quality"] = int(_choice(form["quality"], "Kalite"))
    gear["materials"] = [_material(form, i) for i in (0, 1)]
    if form["ka"] == KA_GIVEN:
        gear["application_factor"] = _required(form["application_factor"], "Uygulama faktörü KA")
    else:
        gear["application"] = {"driver": _choice(form["driver"], "Tahrik"), "machine": _choice(form["machine"], "İş makinesi")}
    if form["reversing"]:
        gear["reversing"] = True
    gear |= _body(form)

    if safety := {name: _required(form[field], label) for name, (field, label) in SAFETIES.items() if not is_blank(form[field])}:
        gear["safety"] = safety
    lubrication = {}
    if not is_blank(form["viscosity_40_mm2s"]):
        lubrication["viscosity_40_mm2s"] = _required(form["viscosity_40_mm2s"], "Yağın viskozitesi ν40")
    if (roughness := _optional_pair(form, "rz_um", "Rz")) is not None:
        lubrication["roughness_rz_um"] = roughness
    if lubrication:
        gear["lubrication"] = lubrication
    factors = {name: _required(form[name], FACTOR_NAMES[name]) for name in SINGLE_FACTORS if not is_blank(form[name])}
    pairs = {name: _optional_pair(form, name, FACTOR_NAMES[name]) for name in POSITIVE_PAIRS}
    if factors := factors | {name: value for name, value in pairs.items() if value is not None}:
        gear["factors"] = factors

    data: dict[str, Any] = {ROOT: gear}
    if report := {field: form[field].strip() for field in REPORT_FIELDS if not is_blank(form[field])}:
        data["report"] = report
    return data


def dump_yaml(data: dict[str, Any]) -> bytes:
    """İndirilecek tasarım dosyası (UTF-8, Türkçe karakterler olduğu gibi; kısa listeler tek satırda)."""
    header = "# Dişli çifti girdisi – arayüzden kaydedildi\n"
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=math.inf, default_flow_style=None)
    return (header + body).encode("utf-8")

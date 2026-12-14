"""The cosy colour themes as plain data (no windows involved).

Shared by the desktop app (ui/theme.py) and the phone app. A theme is eight base colours in
_PALETTES; _build() works out the rest (hover shades, sheet shadows, ...) from them.
"""

DEFAULT_LIGHT = "oat_milk"
DEFAULT_DARK = "espresso_mint"


# ---- small colour helpers ------------------------------------------------------------
def _rgb(h):
    """"#RRGGBB" -> (r, g, b)."""
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(c):
    """(r, g, b) -> "#RRGGBB" (values are rounded and kept within 0-255)."""
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(v))) for v in c)


def _mix(a, b, t):
    """The colour ``t`` (0 to 1) of the way from ``a`` to ``b``."""
    return _hex([x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b))])


def _lum(h):
    """Relative luminance of a colour (0 black ... 1 white), as used for contrast ratios."""
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    """Contrast ratio between two colours (1 = identical, 21 = black on white)."""
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


WHITE, BLACK = "#FFFFFF", "#000000"


def _build(mode, bg, card, border, text, muted, pri, soft, acc):
    """Work out a complete theme from its eight base colours.

    bg / card / border / text / muted are the surfaces and text, pri is the main colour
    (buttons, sliders, headings), soft is the quiet button colour and acc is the accent
    (empty-circle outlines, the second colour).
    """
    dark = mode == "dark"
    # text on top of the main colour: white unless that would be hard to read
    ink = bg if dark else text
    on_pri = WHITE if _contrast(WHITE, pri) >= 3.0 else ink
    blush = _mix(bg, BLACK, 0.35) if dark else _mix(bg, border, 0.6)   # area behind the sheet
    paper = card if dark else WHITE
    return dict(
        MODE=mode,
        BG=bg, CARD=card, BORDER=border, TEXT=text, MUTED=muted,
        TEAL=pri, TEAL_HOVER=_mix(pri, WHITE, 0.14), TEAL_DARK=_mix(pri, BLACK, 0.2),
        ON_PRIMARY=on_pri,
        PETROL=_mix(pri, WHITE, 0.15) if dark else _mix(pri, text, 0.3),
        SAND=soft, SAND_HOVER=_mix(soft, text, 0.06), SAND_PRESS=_mix(soft, text, 0.14),
        ORCHID=acc, PLUM=_mix(acc, text, 0.35),
        WARN="#E8A15A" if dark else "#C9772B",
        HOVER_RING=pri, SELECT_RING=_mix(pri, WHITE if dark else text, 0.3), POPUP_EDGE=pri,
        BLUSH=blush,
        SHADOW_A=_mix(blush, BLACK, 0.25 if dark else 0.06),
        SHADOW=_mix(blush, BLACK, 0.4 if dark else 0.12),
        SHADOW_C=_mix(blush, BLACK, 0.55 if dark else 0.18),
        FIELD=_mix(card, text, 0.07) if dark else _mix(card, WHITE, 0.6),
        HOVER=_mix(card, soft, 0.7),
        PAPER=paper, PAPER_EDGE=border,
        EMPTY_FILL=_mix(paper, text, 0.04) if dark else _mix(paper, acc, 0.07),
        EMPTY_LINE=_mix(acc, paper, 0.35 if dark else 0.45),
        EMPTY_PLUS=_mix(acc, paper, 0.3 if dark else 0.35),
        PIN_EDGE=_mix(text, bg, 0.25), TICK=_mix(text, bg, 0.15),
        GUIDE=_mix(acc, WHITE, 0.55) if dark else WHITE, GUIDE_INK="#C0392B",
        ERR="#F08A7A" if dark else "#D95C5C",
        # crop window: colour the image fades to outside the pin, and the pin outline
        CROP_DIM=_rgb(bg), CROP_LINE=WHITE if dark else text,
        CROP_HALO=_mix(bg, BLACK, 0.4) if dark else WHITE)


# id, title, one-line note, mode, then the eight base colours for _build():
#   bg, card, border, text, muted, primary, soft button, accent
_PALETTES = [
    # --- light: every page is tinted its own colour so no two themes feel alike
    ("oat_milk", "Oat Milk", "Sage & cream · default", "light",
     "#F7EFDF", "#FFF9EC", "#E8D9BE", "#4A3B2E", "#786957", "#7E8F6A", "#EEE5CF", "#C98F6B"),
    ("vanilla_latte", "Vanilla Latte", "Caramel & cocoa", "light",
     "#F3E2C4", "#FBF0D9", "#E0C698", "#47301F", "#76593F", "#B5763A", "#EBD4AB", "#7A4E36"),
    ("linen_denim", "Linen & Denim", "Denim & linen", "light",
     "#E9EDF0", "#F7F8F6", "#CDD6DD", "#2F3A45", "#65727E", "#5B7FA6", "#DCE4EA", "#D9A25C"),
    ("strawberry_cream", "Strawberry Cream", "Rose & lilac", "light",
     "#FBE4E3", "#FFF4F1", "#EFC5C4", "#51302F", "#85605F", "#D4677A", "#F6D2D1", "#A292CC"),
    ("matcha_latte", "Matcha Latte", "Moss & oat milk", "light",
     "#E6EBD0", "#F6F8E8", "#CBD6A8", "#2F3A22", "#667252", "#5F8A3C", "#DAE3BA", "#D08F4E"),
    ("peach_honey", "Peach & Honey", "Apricot & sage", "light",
     "#FFE3CB", "#FFF3E4", "#F4C9A2", "#4D2F20", "#84604E", "#E5793F", "#FBD5B0", "#7E9E74"),
    ("lavender_milk", "Lavender Milk", "Lilac & butter", "light",
     "#EBE3F4", "#F9F5FC", "#D5C8E6", "#3E2F52", "#7A6A8F", "#8F6FCB", "#E0D4EF", "#DDAE5E"),
    # --- dark: each has its own hue, always with cream ink and soft glowing accents
    ("espresso_mint", "Espresso Mint", "Mint & butter · default", "dark",
     "#262420", "#312E29", "#45413A", "#F1E8D6", "#A9A292", "#8FC4A8", "#3A3631", "#E8C98A"),
    ("cocoa_cream", "Cocoa Cream", "Caramel & sage", "dark",
     "#2C2018", "#392A20", "#503C2D", "#F3E7D3", "#B8A48C", "#D9A66B", "#443429", "#9DB08A"),
    ("twilight_lilac", "Twilight Lilac", "Lilac & moonlight", "dark",
     "#241F33", "#2F2942", "#463E5E", "#F0EAF5", "#A9A0C2", "#B5A0EE", "#383152", "#F2C79E"),
    ("pine_cabin", "Pine Cabin", "Moss & firelight", "dark",
     "#1C2519", "#26321F", "#38482F", "#EDE6D2", "#A3AD8E", "#98C77A", "#2F3D27", "#E6B86E"),
    ("plum_wine", "Plum Wine", "Rose & honey", "dark",
     "#2D1719", "#3B2023", "#56302F", "#F6E6E2", "#BA9C98", "#E88CA0", "#472A2B", "#E8C38A"),
    ("fireside", "Fireside", "Ember & cream", "dark",
     "#2B1B12", "#3A261A", "#58392A", "#F7E5CC", "#BDA189", "#EE8F4A", "#46301F", "#E0BE72"),
    ("midnight_quilt", "Midnight Quilt", "Starlight & honey", "dark",
     "#1B2233", "#252E44", "#3A4562", "#EEE9DC", "#9FA9C0", "#86AEEA", "#2F3A55", "#F0C987"),
]

# Themes that were renamed keep working for people who had them chosen.
_ALIASES = {"carbon_blue": "midnight_quilt", "cocoa_denim": "midnight_quilt", "cream_denim": "linen_denim", "graphite_mint": "espresso_mint",
            "midnight_orchid": "twilight_lilac", "mocha_orchid": "twilight_lilac", "classic_light": "oat_milk",
            "classic_dark": "espresso_mint", "lagoon_sand": "oat_milk",
            "lagoon_night": "espresso_mint"}

THEMES = {}          # id -> every colour name
THEME_INFO = {}      # id -> (title, note)
THEME_ORDER = {"light": [], "dark": []}      # ids in the order the Options window lists them
for _id, _title, _note, _mode, *_base in _PALETTES:
    THEMES[_id] = _build(_mode, *_base)
    THEME_INFO[_id] = (_title, _note)
    THEME_ORDER[_mode].append(_id)


def mode_of(name):
    """"light" or "dark" for a theme id. The old settings file only stored "light" / "dark",
    which still works here; anything unknown counts as light.
    """
    name = _ALIASES.get(name, name)
    if name == "dark":
        return "dark"
    return THEMES[name]["MODE"] if name in THEMES else "light"


def resolve(name, mode):
    """``name`` if it is a theme of that ``mode``, otherwise the default theme for the mode."""
    name = _ALIASES.get(name, name)
    if name in THEMES and THEMES[name]["MODE"] == mode:
        return name
    return DEFAULT_DARK if mode == "dark" else DEFAULT_LIGHT


def theme_colours(name):
    """The colour dict for theme ``name`` (unknown names give the default light theme)."""
    name = _ALIASES.get(name, name)
    if name == "dark":
        name = DEFAULT_DARK
    return name if name in THEMES else DEFAULT_LIGHT, THEMES.get(name) or THEMES[DEFAULT_LIGHT]

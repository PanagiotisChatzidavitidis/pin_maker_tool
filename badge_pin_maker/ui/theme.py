"""Colours and ttk styling, with several light and dark themes.

The colour names (BG, TEAL, ...) are plain variables in this module. apply_theme() replaces
their values with the chosen theme, and the rest of the UI reads them as T.BG, T.TEAL, ...
at the moment it draws something. After a theme switch the screens are rebuilt so every
widget picks up the new colours.

A theme is a full set of colour names. The new themes are written as eight base colours in
_PALETTES; _build() works out the rest (hover shades, sheet shadows, ...) from them. The
original teal look is kept as the Lagoon pair.
"""

import platform
import tkinter as tk
from tkinter import ttk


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
    # --- light: warm cream pages, lighter cream cards, brown ink, dusty accents
    ("oat_milk", "Oat Milk", "Sage & cream · default", "light",
     "#F7EFDF", "#FFF9EC", "#E8D9BE", "#4A3B2E", "#786957", "#7E8F6A", "#EEE5CF", "#C98F6B"),
    ("vanilla_latte", "Vanilla Latte", "Caramel & cocoa", "light",
     "#F5EBDA", "#FFF8EA", "#E6D3B5", "#4A3828", "#776653", "#B98552", "#EDDFC6", "#7A5A44"),
    ("cream_denim", "Cream & Denim", "Denim & honey", "light",
     "#F6EFE2", "#FFFBF2", "#E7DAC0", "#433A33", "#756A5B", "#6F88A8", "#EEE3CC", "#D9A55B"),
    ("strawberry_cream", "Strawberry Cream", "Rose & lilac", "light",
     "#FBEFE6", "#FFF8F1", "#F0D8C9", "#4E3436", "#836566", "#D57A8A", "#F8E2D6", "#A99BCB"),
    ("matcha_latte", "Matcha Latte", "Moss & oat milk", "light",
     "#F3F1E0", "#FCFAEE", "#DFDDBF", "#3B3A26", "#706E56", "#6E8B4E", "#E9E7CC", "#D49A5A"),
    ("peach_honey", "Peach & Honey", "Apricot & sage", "light",
     "#FDEEDD", "#FFF8EE", "#F2D6B8", "#4D3326", "#82645A", "#E2875A", "#F9E0C7", "#8FA882"),
    ("lavender_milk", "Lavender Milk", "Lilac & butter", "light",
     "#F5EEF3", "#FDF8FA", "#E6D6E2", "#43344A", "#7E6F86", "#9C7FC4", "#EEE1EB", "#E3B66F"),
    # --- dark: coffee and cream instead of steel, cream ink, soft glowing accents
    ("espresso_mint", "Espresso Mint", "Mint & butter · default", "dark",
     "#262420", "#312E29", "#45413A", "#F1E8D6", "#A9A292", "#8FC4A8", "#3A3631", "#E8C98A"),
    ("cocoa_cream", "Cocoa Cream", "Caramel & sage", "dark",
     "#2A211C", "#352A24", "#4A3B32", "#F3E7D3", "#B5A28C", "#D9A66B", "#3F332B", "#9DB08A"),
    ("mocha_orchid", "Mocha Orchid", "Orchid & peach", "dark",
     "#2B2229", "#372C35", "#4C3F49", "#F2E6E4", "#B09DAA", "#C79BC4", "#403440", "#E8B79A"),
    ("pine_cabin", "Pine Cabin", "Moss & firelight", "dark",
     "#1F241D", "#2A3025", "#3C4533", "#EDE6D2", "#A3A98F", "#9CC27E", "#333B2C", "#E6B86E"),
    ("plum_wine", "Plum Wine", "Lilac & apricot", "dark",
     "#271C27", "#332633", "#493649", "#F4E7EA", "#B39CB0", "#C99AD6", "#3D2E3D", "#F0B28E"),
    ("fireside", "Fireside", "Ember & cream", "dark",
     "#2A1F18", "#372A21", "#4F3E31", "#F5E6D0", "#B8A48C", "#E69A5C", "#42332A", "#D9B76F"),
]

# Themes that were renamed keep working for people who had them chosen.
_ALIASES = {"carbon_blue": "cocoa_cream", "cocoa_denim": "cocoa_cream", "graphite_mint": "espresso_mint",
            "midnight_orchid": "mocha_orchid", "classic_light": "oat_milk",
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


def apply_theme(name):
    """Switch the colour names in this module to the theme ``name``. Unknown names (and the
    old "light") give the default light theme, the old "dark" the default dark one.
    """
    name = _ALIASES.get(name, name)
    if name == "dark":
        name = DEFAULT_DARK
    if name not in THEMES:
        name = DEFAULT_LIGHT
    colours = dict(THEMES[name])
    globals().update({k: v for k, v in colours.items() if k != "MODE"})
    globals()["THEME_NAME"] = name
    globals()["IS_DARK"] = colours["MODE"] == "dark"


apply_theme(DEFAULT_LIGHT)


def setup_style(root):
    """Configure every ttk style (buttons, labels, fields, scrollbars...) from the current
    colours. Returns the base font as (family, size).
    """
    root.configure(bg=BG)
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    base = ("Segoe UI", 10) if platform.system() == "Windows" else (
        ("Helvetica Neue", 11) if platform.system() == "Darwin" else ("DejaVu Sans", 10))
    st.configure(".", background=BG, foreground=TEXT, font=base)
    st.configure("TFrame", background=BG)
    st.configure("Card.TFrame", background=CARD)
    st.configure("Card.TLabel", background=CARD, foreground=TEXT)
    st.configure("Muted.TLabel", background=CARD, foreground=MUTED)
    st.configure("CardTitle.TLabel", background=CARD, foreground=PETROL,
                 font=("Georgia", 12, "bold"))
    st.configure("Title.TLabel", background=BG, foreground=PETROL, font=("Georgia", 20, "bold"))
    st.configure("Hint.TLabel", background=BG, foreground=MUTED)
    st.configure("Heading.TLabel", background=BG, foreground=PETROL, font=("Georgia", 15, "bold"))
    st.configure("Sub.TLabel", background=BG, foreground=MUTED)
    st.configure("Value.TLabel", background=CARD, foreground=PETROL,
                 font=(base[0], 10, "bold"))
    # small square-ish button for the - / + and rotate steps
    st.configure("Tool.TButton", background=SAND, foreground=TEXT, padding=(0, 5),
                 borderwidth=0, focusthickness=0, focuscolor=SAND, font=(base[0], 11))
    st.map("Tool.TButton", background=[("pressed", SAND_PRESS), ("active", SAND_HOVER)],
           foreground=[("disabled", BORDER)])
    st.configure("Card.TCheckbutton", background=CARD, foreground=TEXT, focuscolor=CARD)
    st.map("Card.TCheckbutton", background=[("active", CARD)],
           indicatorcolor=[("selected", TEAL)])
    st.configure("Accent.TButton", background=TEAL, foreground=ON_PRIMARY, padding=(16, 9),
                 borderwidth=0, focusthickness=0, focuscolor=TEAL, font=(base[0], 10, "bold"))
    st.map("Accent.TButton", background=[("pressed", TEAL_DARK), ("active", TEAL_HOVER)])
    st.configure("Soft.TButton", background=SAND, foreground=TEXT, padding=(12, 7),
                 borderwidth=0, focusthickness=0, focuscolor=SAND)
    st.map("Soft.TButton", background=[("pressed", SAND_PRESS), ("active", SAND_HOVER)])
    st.configure("Hero.TLabel", background=CARD, foreground=PETROL, font=("Georgia", 19, "bold"))
    st.configure("Page.TLabel", background=BG, foreground=PETROL, font=("Georgia", 24, "bold"))
    st.configure("Section.TLabel", background=CARD, foreground=MUTED, font=(base[0], 8, "bold"))
    st.configure("Hero.TButton", background=TEAL, foreground=ON_PRIMARY, padding=(16, 13),
                 borderwidth=0, focusthickness=0, focuscolor=TEAL, font=(base[0], 11, "bold"))
    st.map("Hero.TButton", background=[("pressed", TEAL_DARK), ("active", TEAL_HOVER)])
    st.configure("Ghost.TButton", background=CARD, foreground=TEXT, padding=(12, 9),
                 borderwidth=1, bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD,
                 focusthickness=0, focuscolor=CARD)
    st.map("Ghost.TButton", background=[("pressed", HOVER), ("active", HOVER)],
           bordercolor=[("active", TEAL), ("pressed", TEAL)],
           lightcolor=[("active", HOVER), ("pressed", HOVER)],
           darkcolor=[("active", HOVER), ("pressed", HOVER)])
    st.configure("Horizontal.TScale", background=TEAL, troughcolor=BORDER, bordercolor=BORDER,
                 lightcolor=TEAL, darkcolor=TEAL)
    st.map("Horizontal.TScale",
           background=[("pressed", TEAL_DARK), ("active", TEAL_HOVER)],
           lightcolor=[("pressed", TEAL_DARK), ("active", TEAL_HOVER)],
           darkcolor=[("pressed", TEAL_DARK), ("active", TEAL_HOVER)])
    st.configure("Teal.Horizontal.TProgressbar", troughcolor=BORDER, background=TEAL,
                 bordercolor=BG, lightcolor=TEAL, darkcolor=TEAL, thickness=6)
    # clam draws bevelled borders with light/dark edge colours (white/grey by default,
    # which glows in dark mode), so every field gets a themed edge and a teal focus ring.
    edge = dict(bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    focus = dict(bordercolor=[("focus", TEAL), ("active", TEAL)],
                 lightcolor=[("focus", TEAL)], darkcolor=[("focus", TEAL)])
    sel = dict(selectbackground=TEAL, selectforeground=ON_PRIMARY)
    st.configure("TCombobox", fieldbackground=FIELD, background=SAND, arrowcolor=TEAL,
                 padding=4, foreground=TEXT, **edge, **sel)
    st.map("TCombobox", fieldbackground=[("readonly", FIELD)],
           foreground=[("readonly", TEXT)],
           selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)],
           background=[("pressed", SAND_PRESS), ("active", SAND_HOVER)], **focus)
    st.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, padding=3,
                 insertcolor=TEXT, **edge, **sel)
    st.map("TEntry", **focus)
    st.configure("TSpinbox", fieldbackground=FIELD, foreground=TEXT, background=SAND,
                 arrowcolor=TEAL, insertcolor=TEXT, **edge, **sel)
    st.map("TSpinbox", background=[("pressed", SAND_PRESS), ("active", SAND_HOVER)], **focus)
    st.configure("Vertical.TScrollbar", background=SAND, troughcolor=BG, bordercolor=BG,
                 lightcolor=SAND, darkcolor=SAND, arrowcolor=TEXT)
    st.map("Vertical.TScrollbar", background=[("pressed", SAND_PRESS), ("active", SAND_HOVER)])
    root.option_add("*TCombobox*Listbox.selectBackground", TEAL)
    root.option_add("*TCombobox*Listbox.selectForeground", ON_PRIMARY)
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    return base

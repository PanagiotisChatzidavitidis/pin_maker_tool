"""Phone colours: the same cosy palettes as the desktop app, as Kivy RGBA lists."""

from badge_pin_maker import palettes as P


def rgba(hexcol, a=1.0):
    h = hexcol.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [a]


def colours(theme_id):
    return P.theme_colours(theme_id)[1]


def theme_list():
    """[(id, title, note, mode)] light ones first."""
    out = []
    for mode in ("light", "dark"):
        for tid in P.THEME_ORDER[mode]:
            out.append((tid,) + P.THEME_INFO[tid] + (mode,))
    return out

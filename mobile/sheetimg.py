"""Drawing the sheet as one picture (Pillow only), for the phone's editor and preview."""

from PIL import Image, ImageDraw

from badge_pin_maker.imaging import render_art
from badge_pin_maker.shapes import mask, outline
from badge_pin_maker.palettes import _rgb

_thumbs = {}


def pin_thumb(art, p, px_per_mm):
    """The pin's picture, cut to its shape, as RGBA (cached)."""
    key = (art.key(), p["shape"], round(p["w"], 2), round(p["h"], 2), round(p["fw"], 2),
           round(p["fh"], 2), round(px_per_mm, 2))
    im = _thumbs.get(key)
    if im is None:
        if len(_thumbs) > 300:
            _thumbs.clear()
        im = render_art(art, p["w"], px_per_mm, small=True, h_mm=p["h"],
                        face=(p["shape"], p["fw"], p["fh"])).convert("RGBA")
        im.putalpha(mask(p["shape"], im.size[0], im.size[1]))
        _thumbs[key] = im
    return im


def render_sheet(project, page, width_px, colours, number=True):
    """Draw one page. Returns (image, info) where info has what a tap needs: the scale in
    pixels per mm, the layout and the pin's size.
    """
    p = project.params(page)
    lay = project.layout(page)
    W, H = lay["page_w"], lay["page_h"]
    s = width_px / W
    img = Image.new("RGBA", (int(W * s), int(H * s)), _rgb(colours["PAPER"]) + (255,))
    dr = ImageDraw.Draw(img, "RGBA")
    edge, line = _rgb(colours["PIN_EDGE"]), _rgb(colours["EMPTY_LINE"])
    fill, plus = _rgb(colours["EMPTY_FILL"]), _rgb(colours["EMPTY_PLUS"])
    cut = outline(p["shape"], p["w"], p["h"])
    for i, (cx, cy) in enumerate(lay["points"]):
        X, Y = cx * s, cy * s
        poly = [(X + x * s, Y + y * s) for x, y in cut]
        art = page["slots"].get(i)
        if art is None:
            dr.polygon(poly, fill=fill, outline=line)
            r = min(p["w"], p["h"]) * s * 0.14
            dr.line([(X - r, Y), (X + r, Y)], fill=plus, width=max(2, int(s * 0.7)))
            dr.line([(X, Y - r), (X, Y + r)], fill=plus, width=max(2, int(s * 0.7)))
        else:
            t = pin_thumb(art, p, s)
            img.alpha_composite(t, (int(X - t.size[0] / 2), int(Y - t.size[1] / 2)))
            dr.polygon(poly, outline=edge)
    return img, dict(scale=s, layout=lay, params=p)


def slot_at(info, x_mm, y_mm):
    """The index of the pin under the point (in mm on the paper), or None."""
    p = info["params"]
    best = None
    for i, (cx, cy) in enumerate(info["layout"]["points"]):
        dx, dy = x_mm - cx, y_mm - cy
        if abs(dx) <= p["w"] / 2 and abs(dy) <= p["h"] / 2:
            d = dx * dx + dy * dy
            if best is None or d < best[0]:
                best = (d, i)
    return None if best is None else best[1]

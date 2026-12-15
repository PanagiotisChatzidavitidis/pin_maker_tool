"""The crop area: drag to move the picture, pinch (or use the slider) to zoom."""

import math

from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.graphics.texture import Texture
from kivy.uix.widget import Widget
from PIL import Image, ImageDraw

from badge_pin_maker.imaging import base_crop, render_art
from badge_pin_maker.shapes import mask, outline

MIN_ZOOM, MAX_ZOOM = 1.0, 8.0


def to_texture(im):
    im = im.convert("RGBA")
    tex = Texture.create(size=im.size)
    tex.blit_buffer(im.tobytes(), colorfmt="rgba", bufferfmt="ubyte")
    tex.flip_vertical()
    return tex


class CropView(Widget):
    def __init__(self, art, params, bg_rgb, on_change=None, **kw):
        super().__init__(**kw)
        self.art, self.p, self.bg_rgb, self.on_change = art, params, bg_rgb, on_change
        self._touches = {}
        self._gesture = None
        self._tex = None
        self._pending = None
        self.bind(pos=self.redraw, size=self.redraw)

    # ---- drawing -----------------------------------------------------------------
    def redraw(self, *_):
        if self._pending is None:
            self._pending = Clock.schedule_once(self._render, 0)

    def _scale(self):
        pad = 24
        return max(0.5, min((self.width - pad) / self.p["w"], (self.height - pad) / self.p["h"]))

    def _render(self, *_):
        self._pending = None
        if self.width < 10 or self.height < 10:
            return
        p, art = self.p, self.art
        disp = self._scale()
        rs = min(disp, 640 / max(p["w"], p["h"]))
        full = render_art(art, p["w"], rs, small=True, h_mm=p["h"],
                          face=(p["shape"], p["fw"], p["fh"])).convert("RGB")
        m = mask(p["shape"], full.size[0], full.size[1])
        dim = Image.blend(full, Image.new("RGB", full.size, self.bg_rgb), 0.72)
        out = Image.composite(full, dim, m).convert("RGBA")
        dr = ImageDraw.Draw(out)
        W, H = out.size
        for pts, col, wd in ((outline(p["shape"], p["w"], p["h"]), (255, 255, 255, 230), 2),
                             (outline(p["shape"], p["fw"], p["fh"]), (255, 255, 255, 170), 1)):
            poly = [(W / 2 + x * rs, H / 2 + y * rs) for x, y in pts]
            dr.line(poly + [poly[0]], fill=col, width=wd)
        self._tex = to_texture(out)
        w, h = p["w"] * disp, p["h"] * disp
        self.canvas.clear()
        with self.canvas:
            Color(1, 1, 1, 1)
            Rectangle(texture=self._tex, size=(w, h),
                      pos=(self.center_x - w / 2, self.center_y - h / 2))

    # ---- fingers -----------------------------------------------------------------
    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        if getattr(touch, "is_mouse_scrolling", False):        # mouse wheel = zoom
            f = 1.12 if touch.button == "scrollup" else 1 / 1.12
            self.art.zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.art.zoom * f))
            self._changed()
            return True
        touch.grab(self)
        self._touches[touch.uid] = touch
        self._gesture = None
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        ts = list(self._touches.values())
        if len(ts) >= 2:
            a, b = ts[0], ts[1]
            d_now = math.dist(a.pos, b.pos)
            d_was = math.dist(a.ppos, b.ppos)
            if d_was > 4:
                self.art.zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.art.zoom * d_now / d_was))
            mid_now = ((a.x + b.x) / 2, (a.y + b.y) / 2)
            mid_was = ((a.px + b.px) / 2, (a.py + b.py) / 2)
            self._pan(mid_now[0] - mid_was[0], mid_now[1] - mid_was[1])
        else:
            self._pan(touch.dx, touch.dy)
        self._changed()
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            self._touches.pop(touch.uid, None)
            return True
        return False

    def _pan(self, dx, dy):
        """Move the picture with the finger (dx, dy are screen pixels, y pointing up)."""
        art, p = self.art, self.p
        iw, ih = art.source.full.size
        aspect = p["w"] / p["h"]
        # source pixels per screen pixel
        k = base_crop(art.source.full.size, aspect) / art.zoom / (p["w"] * self._scale())
        ex, ey = dx, -dy
        a = math.radians(art.angle)
        sx = k * (math.cos(a) * ex + math.sin(a) * ey)
        sy = k * (-math.sin(a) * ex + math.cos(a) * ey)
        art.cx = max(0.0, min(1.0, art.cx - sx / iw))
        art.cy = max(0.0, min(1.0, art.cy - sy / ih))

    def _changed(self):
        self.redraw()
        if self.on_change:
            self.on_change()

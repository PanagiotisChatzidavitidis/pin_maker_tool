"""Small reusable interface pieces: cards, statistic tiles, the on/off switch and a rounded-
rectangle helper.
"""

import math
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import smooth, theme as T


class RoundCard(tk.Canvas):
    """A card with rounded corners: a smooth plate painted behind a frame that holds the
    contents (``inner``). The card is as tall as its contents and as wide as its parent.
    """
    PADX, PADY, RADIUS = 16, 12, 16

    def __init__(self, parent):
        super().__init__(parent, bg=T.BG, highlightthickness=0, width=10, height=40)
        self.inner = ttk.Frame(self, style="Card.TFrame")
        self._win = self.create_window(self.PADX, self.PADY, window=self.inner, anchor="nw")
        self._art, self._size = None, (0, 0)
        self.bind("<Configure>", self._resized)
        self.inner.bind("<Configure>", self._fit)

    def _fit(self, _e=None):
        """The contents changed size: make the card as tall as they need."""
        h = self.inner.winfo_reqheight() + 2 * self.PADY
        w = self.inner.winfo_reqwidth() + 2 * self.PADX
        if int(self.cget("height")) != h or int(self.cget("width")) != w:
            self.configure(height=h, width=w)

    def _resized(self, e):
        """The card was given a new size: stretch the contents across it, repaint the plate."""
        w, h = e.width, e.height
        self.itemconfigure(self._win, width=max(1, w - 2 * self.PADX))
        if (w, h) != self._size and w > 20 and h > 20:
            self._size = (w, h)
            self._art = smooth.plate(w, h, T.BG, T.CARD, T.BORDER, 1, radius=self.RADIUS)
            self.delete("plate")
            self.create_image(0, 0, image=self._art, anchor="nw", tags="plate")
            self.tag_lower("plate")


def make_card(parent, title, pady=(0, 10), desc=None):
    """A rounded card with an optional title and a muted line of description under it.
    Returns the inner frame to put widgets in.
    """
    card = RoundCard(parent)
    card.pack(fill="x", pady=pady)
    inner = card.inner
    if title:
        ttk.Label(inner, text=title, style="CardTitle.TLabel").pack(
            anchor="w", pady=(0, 2 if desc else 6))
    if desc:
        ttk.Label(inner, text=desc, style="Muted.TLabel", wraplength=250, justify="left").pack(
            anchor="w", pady=(0, 8))
    return inner


class StatTile(tk.Frame):
    """A slim statistic card: a small icon, a value (with an optional muted "/ total") and a
    caption beside it, and, for a tile with a bar, a thin progress strip along its bottom edge.
    """
    BAR_H = 3

    def __init__(self, parent, font_family, icon, label=None, bar=False):
        """Build an empty tile; fill it with set(). ``icon`` is a smooth.stat_icon kind."""
        super().__init__(parent, bg=T.BORDER)
        inner = tk.Frame(self, bg=T.CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self._bar = None
        if bar:
            self._frac, self._goal, self._job = 0.0, 0.0, None
            self._bar = tk.Canvas(inner, height=self.BAR_H, bg=T.CARD, highlightthickness=0)
            self._bar.pack(side="bottom", fill="x")
            self._bar.bind("<Configure>", lambda e: self._draw_bar())
        row = tk.Frame(inner, bg=T.CARD)
        row.pack(fill="x", padx=14, pady=8)
        self._icon = smooth.stat_icon(icon, T.TEAL, T.CARD)
        tk.Label(row, image=self._icon, bg=T.CARD).pack(side="left", padx=(0, 12))
        col = tk.Frame(row, bg=T.CARD)
        col.pack(side="left", fill="x", expand=True)
        top = tk.Frame(col, bg=T.CARD)
        top.pack(fill="x")
        self.value = tk.Label(top, bg=T.CARD, fg=T.PETROL, anchor="w",
                              font=("Georgia", 15, "bold"))
        self.value.pack(side="left")
        self.total = tk.Label(top, bg=T.CARD, fg=T.MUTED, anchor="w", font=(font_family, 10))
        self.total.pack(side="left", padx=(6, 0), pady=(3, 0))
        self.caption = tk.Label(col, bg=T.CARD, fg=T.MUTED, anchor="w", font=(font_family, 9))
        self.caption.pack(fill="x")

    def set(self, value, caption="", total=None, progress=None, warn=False):
        """Show ``value`` (big), an optional muted ``total`` after it, a ``caption`` under it
        and a ``progress`` bar position (0 to 1). ``warn`` colours the caption as a warning.
        """
        self.value.config(text=value)
        self.total.config(text="" if total is None else f"/ {total}")
        self.caption.config(text=caption, fg=T.WARN if warn else T.MUTED)
        if self._bar is not None and progress is not None:
            self._goal = max(0.0, min(1.0, progress))
            if self._job is None:
                self._job = self.after(0, self._glide)

    def _glide(self):
        """Ease the bar towards its new position over a few quick frames."""
        self._job = None
        gap = self._goal - self._frac
        self._frac = self._goal if abs(gap) < 0.004 else self._frac + gap * 0.3
        self._draw_bar()
        if self._frac != self._goal:
            self._job = self.after(16, self._glide)

    def _draw_bar(self):
        """Paint the track and the accent fill."""
        c, w = self._bar, self._bar.winfo_width()
        c.delete("all")
        if w < 4:
            return
        c.create_rectangle(0, 0, w, self.BAR_H, fill=T._mix(T.CARD, T.TEXT, 0.12), outline="")
        fw = int(w * self._frac)
        if fw > 0:
            c.create_rectangle(0, 0, fw, self.BAR_H, fill=T.TEAL, outline="")


class StatBar(tk.Frame):
    """One slim line above the sheet: paper size, pins per sheet, how many are done (with a
    thin progress bar) and a low-resolution warning when it applies.
    """
    BAR_W, BAR_H = 150, 6

    def __init__(self, parent, font_family):
        super().__init__(parent, bg=T.BORDER)
        inner = tk.Frame(self, bg=T.CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        row = tk.Frame(inner, bg=T.CARD)
        row.pack(fill="x", padx=16, pady=9)
        self._fam = font_family
        self._frac = 0.0
        self.paper = self._label(row, bold=True)
        self._dot(row)
        self.pins = self._label(row)
        self._dot(row)
        self.done = self._label(row, bold=True)
        self.bar = tk.Canvas(row, width=self.BAR_W, height=self.BAR_H, bg=T.CARD,
                             highlightthickness=0)
        self.bar.pack(side="left", padx=(10, 0))
        self.warn = tk.Label(row, bg=T.CARD, fg=T.WARN, font=(font_family, 9, "bold"))
        self.warn.pack(side="right")

    def _label(self, row, bold=False):
        lbl = tk.Label(row, bg=T.CARD, fg=T.TEXT if bold else T.MUTED,
                       font=(self._fam, 10, "bold" if bold else "normal"))
        lbl.pack(side="left")
        return lbl

    def _dot(self, row):
        tk.Label(row, text="·", bg=T.CARD, fg=T.MUTED, font=(self._fam, 12)).pack(
            side="left", padx=10)

    def set(self, paper, pins, filled, total, low=0):
        """Show the paper line, the pins-per-sheet line and the progress."""
        self.paper.config(text=paper)
        self.pins.config(text=pins)
        pct = round(100 * filled / total) if total else 0
        self.done.config(text=f"{filled} / {total} done  ({pct}%)")
        self.warn.config(text=f"!  {low} low-res" if low else "")
        frac = filled / total if total else 0
        self.bar.delete("all")
        w, h = self.BAR_W, self.BAR_H
        self.bar.create_line(h / 2, h / 2, w - h / 2, h / 2, width=h, capstyle="round",
                             fill=T._mix(T.CARD, T.TEXT, 0.12))
        if frac > 0.005:
            self.bar.create_line(h / 2, h / 2, max(h / 2 + 1, w * frac - h / 2), h / 2, width=h,
                                 capstyle="round", fill=T.TEAL)


def round_rect(canvas, x0, y0, x1, y1, r, **kw):
    """Rounded rectangle on a canvas."""
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kw)


class FlatSlider(tk.Canvas):
    """A slim rounded slider bound to a DoubleVar: a rounded track, a teal fill and a round
    knob. Clicking the track jumps there, dragging follows the mouse and the wheel nudges it.

    ``origin`` is the value the teal fill grows from (the left end by default; 0 makes a
    centred slider for rotation). ``snaps`` are values the knob sticks to when it is dragged
    within ``snap_tol`` of them; small ticks mark them. ``command`` runs only when the person
    moves the slider, not when the variable is changed from code.
    """
    H = 28
    PAD = 12          # room for the knob at each end
    TRACK = 6
    KNOB = 9          # knob radius

    def __init__(self, parent, variable, from_, to, origin=None, snaps=(), snap_tol=0.0,
                 command=None, bg=None):
        """``variable`` is a tk.DoubleVar; ``from_`` / ``to`` are the value range."""
        super().__init__(parent, height=self.H, bg=bg or T.CARD, highlightthickness=0,
                         cursor="hand2")
        self.var, self.lo, self.hi = variable, from_, to
        self.origin = from_ if origin is None else origin
        self.snaps, self.snap_tol, self.command = tuple(snaps), snap_tol, command
        self._hover = self._drag = False
        self._tid = variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<MouseWheel>", lambda e: self._nudge(1 if e.delta > 0 else -1))
        self.bind("<Button-4>", lambda e: self._nudge(1))
        self.bind("<Button-5>", lambda e: self._nudge(-1))
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, e):
        """Stop listening to the variable once the slider has been destroyed."""
        if e.widget is self:
            try:
                self.var.trace_remove("write", self._tid)
            except (tk.TclError, ValueError):
                pass

    def set_range(self, lo, hi):
        """Change the value range (the knob keeps its value; the caller re-clamps it)."""
        if (lo, hi) != (self.lo, self.hi):
            self.lo, self.hi = lo, hi
            self.origin = lo
            self._draw()

    def _x_of(self, value):
        """Pixel position of a value along the track."""
        span = max(1, self.winfo_width() - 2 * self.PAD)
        return self.PAD + span * (value - self.lo) / (self.hi - self.lo)

    def _value_at(self, x):
        """The slider value for a pixel position (snapped to a tick when close to one)."""
        span = max(1, self.winfo_width() - 2 * self.PAD)
        v = self.lo + (self.hi - self.lo) * (x - self.PAD) / span
        v = min(self.hi, max(self.lo, v))
        for s in self.snaps:
            if abs(v - s) <= self.snap_tol:
                return s
        return v

    def _user_set(self, value):
        """Change the value because the person moved the slider."""
        if self.command:
            self.command()
        self.var.set(value)

    def _press(self, e):
        """Jump to the clicked spot and start a drag."""
        self._drag = True
        self._user_set(self._value_at(e.x))
        self._draw()

    def _move(self, e):
        """Follow the mouse while it is held down."""
        if self._drag:
            self._user_set(self._value_at(e.x))

    def _release(self, _e):
        """End the drag."""
        self._drag = False
        self._draw()

    def _set_hover(self, on):
        """Make the knob a little bigger while the mouse is over the slider."""
        self._hover = on
        self._draw()

    def _nudge(self, direction):
        """Mouse wheel: move by 2% of the range."""
        step = (self.hi - self.lo) * 0.02 * direction
        self._user_set(min(self.hi, max(self.lo, self.var.get() + step)))

    def _draw(self):
        """Paint the track, ticks, teal fill and knob for the current value."""
        try:
            value = float(self.var.get())
            self.delete("all")
        except (tk.TclError, ValueError):
            return
        w, cy = self.winfo_width(), self.H / 2
        if w < 2 * self.PAD + 4:
            return
        self.create_line(self.PAD, cy, w - self.PAD, cy, width=self.TRACK, capstyle="round",
                         fill=T.BORDER)
        for s in self.snaps:
            x = self._x_of(s)
            self.create_line(x, cy - 8, x, cy - 5, width=2, fill=T.MUTED)
        x0, x1 = sorted((self._x_of(self.origin), self._x_of(value)))
        if x1 - x0 > 0.5:
            self.create_line(x0, cy, x1, cy, width=self.TRACK, capstyle="round", fill=T.TEAL)
        r = self.KNOB + (2 if self._hover or self._drag else 0)
        kx = self._x_of(value)
        self.create_oval(kx - r, cy - r + 1.5, kx + r, cy + r + 1.5, fill=T.SHADOW_A,
                         outline="")                               # soft drop shadow
        self.create_oval(kx - r, cy - r, kx + r, cy + r, fill="white", outline=T.TEAL, width=2)


class Toggle(tk.Canvas):
    """A small on/off pill switch bound to a BooleanVar (reads cleanly in both themes)."""
    W, H = 44, 24

    def __init__(self, parent, variable, command=None, bg=None):
        """``variable`` is a tk.BooleanVar. ``command`` (optional) runs after each click."""
        super().__init__(parent, width=self.W, height=self.H, bg=bg or T.CARD,
                         highlightthickness=0, cursor="hand2")
        self.var, self.command = variable, command
        self._tid = variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Button-1>", self._click)
        self.bind("<Destroy>", self._on_destroy)
        self._draw()

    def _on_destroy(self, e):
        """Stop listening to the variable once the switch has been destroyed."""
        if e.widget is self:
            try:
                self.var.trace_remove("write", self._tid)
            except (tk.TclError, ValueError):
                pass

    def _click(self, _e=None):
        """Flip the value when the switch is clicked."""
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def _draw(self):
        """Paint the pill and its sliding knob for the current on / off state."""
        try:
            on = bool(self.var.get())
            self.delete("all")
        except tk.TclError:
            return
        self._img = smooth.switch(self.W, self.H, on, T.TEAL if on else T.SAND_PRESS, "#FFFFFF",
                                  self.cget("bg"))
        self.create_image(0, 0, anchor="nw", image=self._img)


class Segmented(tk.Frame):
    """A row of side-by-side choices where exactly one is selected (like "Full screen |
    Windowed"), bound to a StringVar."""
    def __init__(self, parent, variable, options, command=None, bg=None):
        """``options`` is a list of (value, label) pairs. ``command`` (optional) runs after the
        person picks one.
        """
        super().__init__(parent, bg=T.BORDER)
        self.var, self.command = variable, command
        self._labels = {}
        font = ttk.Style().lookup("TLabel", "font") or "TkDefaultFont"   # same font as the app
        for col, (value, text) in enumerate(options):
            lbl = tk.Label(self, text=text, padx=18, pady=8, cursor="hand2", bg=T.CARD,
                           font=font)
            lbl.grid(row=0, column=col, sticky="nsew", padx=1, pady=1)
            self.columnconfigure(col, weight=1, uniform="segments")
            lbl.bind("<Button-1>", lambda e, v=value: self._pick(v))
            lbl.bind("<Enter>", lambda e, v=value: self._paint(hover=v))
            lbl.bind("<Leave>", lambda e: self._paint())
            self._labels[value] = lbl
        self._tid = variable.trace_add("write", lambda *_: self._paint())
        self.bind("<Destroy>", self._on_destroy)
        self._paint()

    def _on_destroy(self, e):
        """Stop listening to the variable once the control has been destroyed."""
        if e.widget is self:
            try:
                self.var.trace_remove("write", self._tid)
            except (tk.TclError, ValueError):
                pass

    def _pick(self, value):
        """Select a choice."""
        self.var.set(value)
        if self.command:
            self.command()

    def _paint(self, hover=None):
        """Colour the selected choice teal and the others plain (a hovered one lightly
        highlighted).
        """
        try:
            current = self.var.get()
        except tk.TclError:
            return
        for value, lbl in self._labels.items():
            if value == current:
                lbl.config(bg=T.TEAL, fg=T.ON_PRIMARY)
            else:
                lbl.config(bg=T.HOVER if value == hover else T.CARD, fg=T.TEXT)


class ThemeTile(tk.Canvas):
    """A clickable card that previews one theme in its own colours: its background, its
    title and note, and four colour dots (surface, main, accent, text). The chosen theme
    gets a thick outline in its main colour and a tick.
    """
    W, H = 292, 48

    def __init__(self, parent, colours, title, note, selected, command, font_family, bg=None):
        """``colours`` is the theme's colour dict (see theme.THEMES). ``command`` runs when
        the tile is clicked.
        """
        super().__init__(parent, width=self.W, height=self.H, bg=bg or T.BG,
                         highlightthickness=0, cursor="hand2")
        self.c, self.title, self.note = colours, title, note
        self.selected, self.command, self.fam = selected, command, font_family
        self._hover = False
        self.W = self.W                                    # per tile: it grows with its column
        self.bind("<Button-1>", lambda e: self.command())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Configure>", self._resized)
        self._draw()

    def _resized(self, e):
        """The tile was stretched to its column: repaint at the new width."""
        if abs(e.width - self.W) > 1 and e.width > 120:
            self.W = e.width
            self._draw()

    def _set_hover(self, on):
        """Outline the tile lightly while the mouse is over it."""
        self._hover = on
        self._draw()

    def _draw(self):
        """Paint the tile."""
        c, w, h = self.c, self.W, self.H
        self.delete("all")
        if self.selected:
            edge, width = c["TEAL"], 3
        else:
            edge, width = (c["MUTED"] if self._hover else c["BORDER"]), 1
        # the card, the colour dots and the tick are one smooth picture; the words go on top
        x = w - 124
        dots = [(c[key], c["BORDER"] if key == "CARD" else c[key])
                for key in ("CARD", "TEAL", "ORCHID", "TEXT")]
        tick = (w - 24, c["TEAL"], c["ON_PRIMARY"]) if self.selected else None
        self._img = smooth.tile_face(w, h, self.cget("bg"), c["BG"], edge, width, dots, x, tick)
        self.create_image(0, 0, anchor="nw", image=self._img)
        self.create_text(20, 20, text=self.title, anchor="w", fill=c["TEXT"],
                         font=(self.fam, 12, "bold"))
        self.create_text(20, 37, text=self.note, anchor="w", fill=c["MUTED"],
                         font=(self.fam, 9))


class InfoButton(tk.Canvas):
    """A small round "i" button that lights up teal when the pointer is over it."""
    SIZE = 26

    def __init__(self, parent, command, tip="", on_tip=None):
        super().__init__(parent, width=self.SIZE, height=self.SIZE, bg=T.CARD,
                         highlightthickness=0, cursor="hand2")
        self._imgs = {on: smooth.nav_icon("info", T.TEAL if on else T.MUTED, T.CARD, 20)
                      for on in (False, True)}
        self._pic = self.create_image(self.SIZE // 2, self.SIZE // 2, image=self._imgs[False])
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._hover(True, tip, on_tip))
        self.bind("<Leave>", lambda e: self._hover(False, tip, on_tip))

    def _hover(self, on, tip, on_tip):
        self.itemconfigure(self._pic, image=self._imgs[on])
        if on_tip:
            on_tip(tip if on else None)


class IconButton(tk.Canvas):
    """A small square button with a drawn icon ("undo" or "redo": a curved arrow). Drawn
    rather than typed, so it looks the same on every system and font. It can be greyed out
    with state(["disabled"]) / state(["!disabled"]), like a ttk button.
    """
    SIZE = 34

    def __init__(self, parent, kind, command, tip="", on_tip=None, bg=None):
        """``kind`` is "undo" or "redo"; ``on_tip(text or None)`` is told when to show / hide
        the hint ``tip``; ``bg`` is the colour it sits on.
        """
        super().__init__(parent, width=self.SIZE, height=self.SIZE, bg=bg or T.BG,
                         highlightthickness=0, cursor="hand2")
        self.kind, self.command, self.tip, self.on_tip = kind, command, tip, on_tip
        self._disabled, self._hover, self._down = False, False, False
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def state(self, spec=None):
        """["disabled"] / ["!disabled"] changes the state; without an argument it returns the
        current flags (so "disabled" in btn.state() works).
        """
        if spec is None:
            return ("disabled",) if self._disabled else ()
        for s in spec:
            if s == "disabled":
                self._disabled = True
            elif s == "!disabled":
                self._disabled = False
        self.config(cursor="arrow" if self._disabled else "hand2")
        self._draw()

    def instate(self, spec):
        """True if the button is in the given state: ["disabled"] or ["!disabled"]."""
        return all(self._disabled if f == "disabled" else not self._disabled for f in spec)

    def invoke(self):
        """Press the button from code (does nothing while it is greyed out)."""
        if not self._disabled:
            self.command()

    def _set(self, hover=None, down=None):
        """Remember the mouse state, redraw, and show / hide the hint."""
        if hover is not None:
            self._hover = hover
            if self.on_tip:
                self.on_tip(self.tip if hover and not self._disabled else None)
        if down is not None:
            self._down = down
        self._draw()

    def _release(self, _e=None):
        """Mouse up: run the command if the button was pressed and is usable."""
        was, self._down = self._down, False
        self._draw()
        if was and self._hover and not self._disabled:
            self.command()

    def _draw(self):
        """Paint the tile and the arrow."""
        self.delete("all")
        bg = T.SAND_PRESS if (self._down and not self._disabled) else (
            T.SAND_HOVER if (self._hover and not self._disabled) else T.SAND)
        # greyed out = the text colour faded toward the tile, but still clearly visible
        fg = T._mix(T.TEXT, bg, 0.5) if self._disabled else T.TEXT
        self._img = smooth.arrow_icon(self.kind, fg, bg, T.BORDER, self.SIZE)
        self.create_image(0, 0, anchor="nw", image=self._img)


class PillButton(tk.Canvas):
    """A rounded button with a drawn curved arrow and a word: "Undo" or "Redo". It behaves like
    IconButton (state(["disabled"]), instate(), invoke()) but is bigger and easier to spot.
    """
    W, H = 98, 38

    def __init__(self, parent, kind, command, tip="", on_tip=None, bg=None):
        super().__init__(parent, width=self.W, height=self.H, bg=bg or T.BG,
                         highlightthickness=0, cursor="hand2")
        self.kind, self.command, self.tip, self.on_tip = kind, command, tip, on_tip
        self._disabled, self._hover, self._down = False, False, False
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    state = IconButton.state
    instate = IconButton.instate
    invoke = IconButton.invoke
    _set = IconButton._set
    _release = IconButton._release

    def _arrow(self, cx, cy, colour):
        """The curved arrow: most of a circle with a head on one end (mirrored for redo)."""
        sign = 1 if self.kind == "undo" else -1
        r, pts = 6.5, []
        for k in range(0, 15):                          # from the lower right, over the top
            t = math.radians(-35 + k * 16.5)
            pts += [cx + sign * r * math.cos(t), cy - r * math.sin(t)]
        self.create_line(*pts, fill=colour, width=2, capstyle="round", joinstyle="round",
                         smooth=True)
        ex, ey = pts[-2], pts[-1]                       # the head, at the far end
        hx = ex - sign * 1
        self.create_polygon(ex - sign * 4.5, ey - 3.5, ex + sign * 4.5, ey - 2.5, ex, ey + 4.5,
                            fill=colour, outline=colour, width=1, joinstyle="round")

    def _draw(self):
        self.delete("all")
        on = not self._disabled
        fill = T.SAND_PRESS if (self._down and on) else (
            T.SAND_HOVER if (self._hover and on) else T.CARD)
        edge = T.TEAL if (self._hover and on) else T.BORDER
        round_rect(self, 1, 1, self.W - 1, self.H - 1, self.H // 2, fill=fill, outline=edge)
        ink = T.TEXT if on else T._mix(T.TEXT, fill, 0.55)
        self._arrow(26, self.H / 2 + 1, ink)
        self.create_text(44, self.H / 2, text=self.kind.capitalize(), anchor="w", fill=ink,
                         font=(self._font(), 11, "bold"))

    @staticmethod
    def _font():
        from tkinter import font as tkfont
        return tkfont.nametofont("TkDefaultFont").actual("family")


class MascotTile(tk.Canvas):
    """A card showing one mascot's portrait and name, for the Options window. The one in use
    has a coloured outline and a tick. Clicking runs ``command``; the portrait hops when it is
    picked.
    """
    W, H, PORTRAIT = 88, 116, 62

    def __init__(self, parent, mid, name, selected, command, fam):
        """``mid`` is the mascot's id, ``name`` what is written under it."""
        super().__init__(parent, width=self.W, height=self.H, bg=T.CARD, highlightthickness=0,
                         cursor="hand2")
        from . import mascot
        self.mid, self.name, self.selected, self.command, self.fam = mid, name, selected, command, fam
        self._hover, self._hop_job, self._dy = False, None, 0
        self._portrait = mascot.photo(mid, self.PORTRAIT)
        if self._portrait is None:                         # no picture file: the pin icon
            from .icons import load_logo
            self._portrait = load_logo(self.PORTRAIT)
        self.bind("<Button-1>", lambda e: self.command())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._draw()

    def _set_hover(self, on):
        """Light up while the mouse is over the card."""
        self._hover = on
        self._draw()

    def set_selected(self, on):
        """Show (or take away) the outline and tick."""
        self.selected = on
        self._draw()

    def _draw(self):
        """Paint the plate, the portrait and the name."""
        self.delete("all")
        w, h = self.W, self.H
        edge = T.TEAL if self.selected else T.BORDER
        fill = T.HOVER if (self._hover and not self.selected) else T.BG
        badge = (w - 17, 17, T.TEAL, T.ON_PRIMARY) if self.selected else None
        self._plate = smooth.plate(w, h, T.CARD, fill, edge, 2 if self.selected else 1,
                                   badge=badge)
        self.create_image(0, 0, anchor="nw", image=self._plate)
        self._item = self.create_image(w / 2, 14 + self.PORTRAIT / 2 + self._dy,
                                       image=self._portrait)
        self.create_text(w / 2, h - 16, text=self.name, fill=T.PETROL if self.selected else T.TEXT,
                         font=("Georgia", 10, "bold"))

    def hop(self):
        """A little jump, to say hello."""
        if self._hop_job is not None:
            self.after_cancel(self._hop_job)
        steps = (0, -10, -14, -9, 0, -4, 0)

        def frame(i):
            self._hop_job = None
            if i >= len(steps):
                return
            try:
                self.move(self._item, 0, steps[i] - self._dy)
                self._dy = steps[i]
                self._hop_job = self.after(45, frame, i + 1)
            except tk.TclError:
                pass
        frame(0)


class _Pill(tk.Canvas):
    """A rounded pill-shaped control: a smooth background picture that changes with hover and
    focus, and room for icons and text on top. The base of the search field and sort menu.
    """
    H = 40

    def __init__(self, parent, width, outer=None, fill=None):
        """``outer`` is the colour behind the pill's rounded corners (the page it sits on) and
        ``fill`` the pill's own colour.
        """
        self.outer, self.fill = outer or T.BG, fill or T.CARD
        super().__init__(parent, width=width, height=self.H, bg=self.outer,
                         highlightthickness=0, bd=0)
        self.w, self.state = width, "rest"
        self._bg_img = None
        self._set_state("rest")

    def _set_state(self, state):
        """Redraw the pill for "rest", "hover" or "focus"."""
        self.state = state
        edge = {"rest": T.BORDER, "hover": T._mix(T.BORDER, T.TEAL, 0.5), "focus": T.TEAL}[state]
        self._bg_img = smooth.pill(self.w, self.H, self.fill, edge, self.outer,
                                   2 if state == "focus" else 1)
        if self.find_withtag("pillbg"):
            self.itemconfig("pillbg", image=self._bg_img)
        else:
            self.create_image(0, 0, image=self._bg_img, anchor="nw", tags="pillbg")
            self.tag_lower("pillbg")


class SearchField(_Pill):
    """A search box: a magnifier, the text you type (with a faint hint when empty) and a small
    cross to clear it. ``variable`` holds the text.
    """

    def __init__(self, parent, variable, hint="Search projects", width=340, family="TkDefaultFont"):
        super().__init__(parent, width)
        self.var = variable
        self._icon = smooth.nav_icon("search", T.MUTED, T.CARD, 18)
        self.create_image(16, self.H // 2, image=self._icon, anchor="w")
        self.entry = tk.Entry(self, textvariable=variable, bd=0, relief="flat", bg=T.CARD,
                              fg=T.TEXT, insertbackground=T.TEXT, highlightthickness=0,
                              font=(family, 10), selectbackground=T._mix(T.CARD, T.TEAL, 0.4),
                              selectforeground=T.TEXT)
        self.create_window(44, self.H // 2, window=self.entry, anchor="w", width=width - 44 - 40,
                           height=22)
        self._hint = self.create_text(46, self.H // 2, text=hint, anchor="w", fill=T.MUTED,
                                      font=(family, 10))
        self._x_img = smooth.nav_icon("close", T.MUTED, T.CARD, 18)
        self._x_hover = smooth.nav_icon("close", T.TEAL, T.CARD, 18)
        self._x = self.create_image(width - 18, self.H // 2, image=self._x_img, tags="clear")
        self.tag_bind("clear", "<Button-1>", lambda e: (variable.set(""), self.entry.focus_set()))
        self.tag_bind("clear", "<Enter>", lambda e: (self.itemconfig(self._x, image=self._x_hover),
                                                     self.config(cursor="hand2")))
        self.tag_bind("clear", "<Leave>", lambda e: (self.itemconfig(self._x, image=self._x_img),
                                                     self.config(cursor="")))
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<Escape>", lambda e: (variable.set(""), "break")[1])
        self.entry.bind("<FocusIn>", lambda e: self._set_state("focus"))
        self.entry.bind("<FocusOut>", lambda e: self._set_state("rest"))
        for w in (self, self.entry):
            w.bind("<Enter>", lambda e: self.state == "rest" and self._set_state("hover"), add="+")
            w.bind("<Leave>", lambda e: self.state == "hover" and self._set_state("rest"), add="+")
        self._tid = variable.trace_add("write", lambda *_: self._sync())
        self.bind("<Destroy>", self._on_destroy)
        self._sync()

    def _sync(self):
        """Show the hint only when empty, and the clear cross only when there is text."""
        try:
            has = bool(self.var.get())
            self.itemconfig(self._hint, state="hidden" if has else "normal")
            self.itemconfig(self._x, state="normal" if has else "hidden")
        except tk.TclError:
            pass

    def _on_destroy(self, e):
        """Stop listening to the variable once this has been destroyed."""
        if e.widget is self:
            try:
                self.var.trace_remove("write", self._tid)
            except (tk.TclError, ValueError):
                pass


class Dropdown(_Pill):
    """A pill-shaped choice menu: an icon, the current choice and a chevron. Clicking opens a
    small rounded list of the choices (the current one ticked); picking one closes it. The
    "Sort by" menu and the paper / pin size pickers are all this.
    """

    def __init__(self, parent, variable, options, command=None, width=214, family="TkDefaultFont",
                 icon="sort", outer=None, fill=None, option_icon=None, align="right"):
        """``option_icon(option, colour, bg)``, when given, returns a picture for each choice:
        it is shown beside every row and in the pill for the current choice.
        """
        super().__init__(parent, width, outer, fill)
        self.option_icon = option_icon
        self.align = align                 # which edge of the pill the open list lines up with
        self.var, self.options, self.command, self.family = variable, list(options), command, family
        self.popup = None
        self._imgs = {k: smooth.nav_icon(k, T.MUTED, self.fill, 18) for k in (icon, "chevron")}
        self._pic = self.create_image(16, self.H // 2, image=self._imgs[icon], anchor="w")
        self._text = self.create_text(44, self.H // 2, anchor="w", fill=T.TEXT, font=(family, 10))
        self.create_image(width - 20, self.H // 2, image=self._imgs["chevron"])
        self.config(cursor="hand2")
        self.bind("<Button-1>", lambda e: self.toggle())
        self.bind("<Enter>", lambda e: self.state == "rest" and self._set_state("hover"))
        self.bind("<Leave>", lambda e: self.state == "hover" and self._set_state("rest"))
        self._tid = variable.trace_add("write", lambda *_: self._sync())
        self.bind("<Destroy>", self._on_destroy)
        self._sync()

    def _sync(self):
        """Show what is chosen now."""
        try:
            self.itemconfig(self._text, text=self.var.get().replace(" – ", "  ·  "))
            if self.option_icon:
                self._cur_icon = self.option_icon(self.var.get(), T.MUTED, self.fill)
                self.itemconfig(self._pic, image=self._cur_icon)
        except tk.TclError:
            pass

    def _on_destroy(self, e):
        """Close the list and stop listening when this goes away."""
        if e.widget is self:
            self.close()
            try:
                self.var.trace_remove("write", self._tid)
            except (tk.TclError, ValueError):
                pass

    def toggle(self):
        """Open the list, or close it if it is open."""
        if self.popup is not None:
            self.close()
        else:
            self.open()

    def open(self):
        """Show the choices in a small themed box just under the pill."""
        self._set_state("focus")
        pop = self.popup = tk.Toplevel(self)
        pop.withdraw()
        pop.overrideredirect(True)
        pop.configure(bg=T.BORDER)
        inner = tk.Frame(pop, bg=T.CARD)
        inner.pack(padx=1, pady=1, fill="both", expand=True)
        check = smooth.nav_icon("check", T.TEAL, T.CARD, 18)
        blank = smooth.nav_icon("check", T.CARD, T.CARD, 18)
        pop._imgs = [check, blank]
        rows = []
        # Choices written "<size> – <name>" are set in two tidy columns, so the sizes line up
        # and the names line up, however long they are.
        bold = tkfont.Font(family=self.family, size=10, weight="bold")
        lefts = [o.split(" – ", 1)[0] for o in self.options if " – " in o]
        col_w = max((bold.measure(t) for t in lefts), default=0) + 12
        for opt in self.options:
            row = tk.Frame(inner, bg=T.CARD, cursor="hand2")
            row.pack(fill="x", padx=6, pady=(6 if opt == self.options[0] else 0,
                                             6 if opt == self.options[-1] else 0))
            on = opt == self.var.get()
            if self.option_icon:
                pic = self.option_icon(opt, T.TEAL if on else T.MUTED, T.CARD)
                pop._imgs.append(pic)
                icon = tk.Label(row, image=pic, bg=T.CARD, bd=0)
            else:
                icon = tk.Label(row, image=check if on else blank, bg=T.CARD, bd=0)
            icon.pack(side="left", padx=(8, 6), pady=7)
            weight = "bold" if on else "normal"
            extra = []
            if " – " in opt:
                size, name = opt.split(" – ", 1)
                cell = tk.Frame(row, bg=T.CARD, width=col_w, height=bold.metrics("linespace"))
                cell.pack_propagate(False)
                cell.pack(side="left")
                size_l = tk.Label(cell, text=size, bg=T.CARD, anchor="w",
                                  fg=T.TEAL if on else T.MUTED, font=(self.family, 10, weight))
                size_l.pack(fill="both", expand=True)
                text = tk.Label(row, text=name, bg=T.CARD, fg=T.TEAL if on else T.TEXT,
                                anchor="w", font=(self.family, 10, weight))
                extra = [cell, size_l]
            else:
                text = tk.Label(row, text=opt, bg=T.CARD, fg=T.TEAL if on else T.TEXT,
                                anchor="w", font=(self.family, 10, weight))
            text.pack(side="left", fill="x", expand=True, padx=(0, 16))
            rows.append((row, icon, text, extra))
            for w in (row, icon, text, *extra):
                w.bind("<Button-1>", lambda e, o=opt: self._choose(o))
                w.bind("<Enter>", lambda e, r=row: self._tint(r, True))
                w.bind("<Leave>", lambda e, r=row: self._tint(r, False))
        pop._rows = rows
        pop.update_idletasks()
        w = max(pop.winfo_reqwidth(), self.winfo_width())   # never narrower than the pill
        x = self.winfo_rootx() + (0 if self.align == "left" else self.winfo_width() - w)
        y = self.winfo_rooty() + self.winfo_height() + 6
        pop.geometry(f"{w}x{pop.winfo_reqheight()}+{x}+{y}")
        pop.deiconify()
        pop.lift()
        pop.bind("<Escape>", lambda e: self.close())
        pop.bind("<FocusOut>", lambda e: self.after(80, self._lost_focus))
        pop.focus_force()

    def _tint(self, row, on):
        """Light up the row under the pointer."""
        if self.popup is None:
            return
        col = T.HOVER if on else T.CARD
        for r, icon, text, extra in self.popup._rows:
            if r is row:
                for w in (r, icon, text, *extra):
                    w.config(bg=col)

    def _lost_focus(self):
        """Close the list when you click anywhere else."""
        try:
            if self.popup is not None and self.popup.focus_displayof() is None:
                self.close()
        except tk.TclError:
            self.close()

    def _choose(self, option):
        """A choice was clicked."""
        changed = option != self.var.get()
        self.var.set(option)
        self.close()
        if changed and self.command:
            self.command()

    def set_options(self, options):
        """Replace the choices (the menu is rebuilt the next time it opens)."""
        self.close()
        self.options = list(options)

    def close(self):
        """Close the list (if open)."""
        pop, self.popup = self.popup, None
        if pop is not None:
            try:
                pop.destroy()
            except tk.TclError:
                pass
        try:
            self._set_state("rest")
        except tk.TclError:
            pass



class SortMenu(Dropdown):
    """The "Sort by" pill on the start screen."""
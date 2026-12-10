"""Small reusable pieces of the crop window's side pages: a grid of captioned previews
(``Tiles``) and rows of round colour swatches (``Swatches``).
"""

import tkinter as tk
from tkinter import ttk

import math

from PIL import ImageDraw, ImageTk

from .. import ring as ring_mod
from . import theme as T
from .ring_picker import _disc


class Tiles(tk.Frame):
    """A grid of previews with a caption each; one can be marked as the current one."""

    def __init__(self, parent, items, cols, thumb, on_pick, bold_first=False):
        super().__init__(parent, bg=T.CARD)
        self.on_pick, self.thumb = on_pick, thumb
        self._cells, self._imgs, self._current = {}, {}, None
        for n, (ident, label) in enumerate(items):
            cell = tk.Frame(self, bg=T.CARD, highlightthickness=2, highlightbackground=T.CARD,
                            width=thumb + 16, height=thumb + 32, cursor="hand2")
            cell.grid(row=n // cols, column=n % cols, padx=3, pady=3)
            cell.pack_propagate(False)
            pic = tk.Label(cell, bg=T.CARD, bd=0, width=thumb, height=thumb)
            pic.pack(pady=(4, 0))
            first = bold_first and n == 0
            cap = tk.Label(cell, text=label, bg=T.CARD, cursor="hand2",
                           fg=T.TEAL if first else T.TEXT,
                           font=("TkDefaultFont", 8, "bold" if first else "normal"))
            cap.pack(pady=(1, 2))
            for w in (cell, pic, cap):
                w.bind("<Button-1>", lambda e, i=ident: self.on_pick(i))
                w.bind("<Enter>", lambda e, i=ident: self._hover(i, True))
                w.bind("<Leave>", lambda e, i=ident: self._hover(i, False))
            self._cells[ident] = (cell, pic)

    def set_image(self, ident, img):
        ph = ImageTk.PhotoImage(img)
        self._imgs[ident] = ph
        self._cells[ident][1].config(image=ph, width=self.thumb, height=self.thumb)

    def select(self, ident):
        self._current = ident
        for i, (cell, _p) in self._cells.items():
            cell.config(highlightbackground=T.TEAL if i == ident else T.CARD)

    def _hover(self, ident, inside):
        if ident != self._current:
            self._cells[ident][0].config(highlightbackground=T.BORDER if inside else T.CARD)


class Chips(tk.Frame):
    """A row of small pill buttons (wrapping onto more rows when it must) to pick one category.
    ``on_change(name)`` runs when another one is chosen.
    """

    def __init__(self, parent, names, on_change, current=None):
        super().__init__(parent, bg=T.CARD)
        self.on_change, self.cur, self._flow_w = on_change, current or names[0], 0
        self._chips = {}
        for n in names:
            lbl = tk.Label(self, text=n, padx=11, pady=3, cursor="hand2",
                           font=("TkDefaultFont", 9))
            lbl.bind("<Button-1>", lambda e, n=n: self.choose(n))
            self._chips[n] = lbl
        self._paint()
        self.configure(height=28)
        self.bind("<Configure>", self._flow)

    def _paint(self):
        for n, lbl in self._chips.items():
            on = n == self.cur
            lbl.config(bg=T.TEAL if on else T.SAND, fg="white" if on else T.TEXT)

    def _flow(self, e=None):
        """Lay the pills out in rows that fit the width (placed by hand, so rows stay left)."""
        width = self.winfo_width()
        if width <= 1 or width == self._flow_w:
            return
        self._flow_w = width
        x = y = 0
        rh = 0
        for lbl in self._chips.values():
            w, h = lbl.winfo_reqwidth(), lbl.winfo_reqheight()
            if x and x + w > width:
                x, y = 0, y + rh + 6
            lbl.place(x=x, y=y)
            x += w + 6
            rh = h
        self.configure(height=y + rh)

    def choose(self, name, notify=True):
        if name == self.cur:
            return
        self.cur = name
        self._paint()
        if notify:
            self.on_change(name)


class Gallery(tk.Frame):
    """Every choice in one grid, with category pills on top that only filter what shows.
    ``items`` is [(ident, label, category)]; a category of None is always shown. The current
    choice is marked, and recommended choices carry a star.
    """

    def __init__(self, parent, items, cols, thumb, on_pick, categories, reveal=None):
        super().__init__(parent, bg=T.CARD)
        self.on_pick, self.thumb, self.cols, self.reveal = on_pick, thumb, cols, reveal
        self._items = list(items)
        self._cells, self._imgs, self._caps, self._labels, self._raw = {}, {}, {}, {}, {}
        self._cat_of = {i: c for i, _l, c in self._items}
        self._current, self._stars, self.cat = None, set(), "All"
        self.chips = Chips(self, ["All", *categories], self._set_cat)
        self.chips.pack(fill="x", padx=18, pady=(0, 4))
        self.box = tk.Frame(self, bg=T.CARD)
        self.box.pack(anchor="w", padx=12)
        for ident, label, _cat in self._items:
            cell = tk.Frame(self.box, bg=T.CARD, highlightthickness=2, highlightbackground=T.CARD,
                            width=thumb + 16, height=thumb + 34, cursor="hand2")
            cell.pack_propagate(False)
            pic = tk.Label(cell, bg=T.CARD, bd=0, width=thumb, height=thumb)
            pic.pack(pady=(4, 0))
            cap = tk.Label(cell, text=label, bg=T.CARD, fg=T.TEXT, cursor="hand2",
                           font=("TkDefaultFont", 9))
            cap.pack(pady=(2, 2))
            for w in (cell, pic, cap):
                w.bind("<Button-1>", lambda e, i=ident: self.on_pick(i))
                w.bind("<Enter>", lambda e, i=ident: self._hover(i, True))
                w.bind("<Leave>", lambda e, i=ident: self._hover(i, False))
            self._cells[ident], self._caps[ident], self._labels[ident] = cell, cap, pic
        self._layout()

    def _visible(self, ident):
        c = self._cat_of[ident]
        return c is None or self.cat == "All" or c == self.cat

    def _layout(self):
        for cell in self._cells.values():
            cell.grid_forget()
        n = 0
        for ident, _l, _c in self._items:
            if self._visible(ident):
                self._cells[ident].grid(row=n // self.cols, column=n % self.cols, padx=3, pady=3)
                n += 1

    def _set_cat(self, name):
        self.cat = name
        self._layout()

    def set_image(self, ident, img):
        self._raw[ident] = img
        self._render(ident)

    def _render(self, ident):
        """Show a preview; a recommended choice gets a little star in its corner."""
        img = self._raw.get(ident)
        if img is None:
            return
        if ident in self._stars:
            img = img.convert("RGB")
            d = ImageDraw.Draw(img)
            r, cx, cy = max(8, self.thumb // 7), self.thumb - self.thumb // 6, self.thumb // 6
            pts = []
            for k in range(10):
                a = -math.pi / 2 + k * math.pi / 5
                rr = r if k % 2 == 0 else r * 0.45
                pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
            d.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=(255, 255, 255))
            d.polygon(pts, fill=T._rgb(T.TEAL))
        ph = ImageTk.PhotoImage(img)
        self._imgs[ident] = ph
        self._labels[ident].config(image=ph, width=self.thumb, height=self.thumb)

    def set_stars(self, idents):
        """Mark the recommended choices with a star on their preview."""
        self._stars = set(idents)
        for ident, _l, _c in self._items:
            self._caps[ident].config(fg=T.TEAL if ident in self._stars else T.TEXT)
            self._render(ident)

    def select(self, ident, reveal=False):
        """Mark ``ident`` as the current choice (None = none). A choice that the category pill
        is hiding switches the list back to All. The list stays where it is (choosing a
        recommended look just ticks the same one in the list); ``reveal`` scrolls to it.
        """
        changed = ident != self._current
        self._current = ident
        for i, cell in self._cells.items():
            cell.config(highlightbackground=T.TEAL if i == ident else T.CARD)
        if ident is None or not changed:
            return
        if not self._visible(ident):
            self.chips.choose("All", notify=False)
            self.cat = "All"
            self._layout()
        if reveal and self.reveal:
            self.after_idle(lambda: self.reveal(self._cells[ident]))

    def _hover(self, ident, inside):
        if ident != self._current:
            self._cells[ident].config(highlightbackground=T.BORDER if inside else T.CARD)


class Swatches(tk.Frame):
    """Rows of round colours with a small name under each. The chosen one gets a teal rim.
    The rows are built only when the set of colours changes; choosing a colour (or dragging
    the hue bar) just swaps the rims, so nothing is rebuilt or blinks.
    """

    def __init__(self, parent):
        super().__init__(parent, bg=T.CARD)
        self._key = None
        self._cells = []                 # (colour, label widget, caption widget)
        self._cur = None

    def show(self, rows, current, on_pick):
        key = tuple((t, tuple(tuple(s) for s in sw)) for t, sw in rows)
        if key != self._key:
            self._key = key
            self._cur = None
            self._cells = []
            for c in self.winfo_children():
                c.destroy()
            for title, swatches in rows:
                if title:
                    tk.Label(self, text=title, bg=T.CARD, fg=T.MUTED, anchor="w",
                             font=("TkDefaultFont", 8)).pack(fill="x", pady=(6, 2))
                row = tk.Frame(self, bg=T.CARD)
                row.pack(fill="x")
                for name, col in swatches:
                    cell = tk.Frame(row, bg=T.CARD, cursor="hand2")
                    cell.pack(side="left", padx=(0, 6))
                    lab = tk.Label(cell, bg=T.CARD, bd=0)
                    lab.pack()
                    cap = tk.Label(cell, text=name, bg=T.CARD, font=("TkDefaultFont", 7),
                                   width=7)
                    cap.pack()
                    for w in (cell, lab, cap):
                        w.bind("<Button-1>", lambda e, c=col: on_pick(c))
                    self._cells.append((tuple(col), lab, cap))
        self.mark(current)

    def mark(self, current):
        """Draw the rim round the swatch that is ``current`` (only those that changed)."""
        cur = tuple(current)
        if cur == self._cur:
            return
        for col, lab, cap in self._cells:
            was, now = col == self._cur, col == cur
            if was == now and getattr(lab, "image", None) is not None:
                continue
            img = _disc(30, ring_mod.to_hex(col), T.TEAL if now else T.BORDER,
                        3 if now else 1)
            lab.config(image=img)
            lab.image = img
            cap.config(fg=T.TEXT if now else T.MUTED)
        self._cur = cur


class ScrollPage(tk.Frame):
    """A page that scrolls when its content is taller than the space (mouse wheel or bar).
    Put the content in ``.inner``; call ``bind_wheel()`` once it is built."""

    def __init__(self, parent, bg=None):
        super().__init__(parent, bg=bg or T.CARD)
        self.cv = tk.Canvas(self, bg=bg or T.CARD, highlightthickness=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.cv, bg=bg or T.CARD)
        self._win = self.cv.create_window(0, 0, anchor="nw", window=self.inner)
        self.inner.bind("<Configure>", lambda e: self._fit())
        self.cv.bind("<Configure>", self._resized)
        self._bar = False

    def _resized(self, e):
        self.cv.itemconfigure(self._win, width=e.width)
        self._fit()

    def _fit(self):
        self.cv.configure(scrollregion=self.cv.bbox("all"))
        need = self.inner.winfo_reqheight() > self.cv.winfo_height() > 1
        if need and not self._bar:
            self.sb.pack(side="right", fill="y")
            self._bar = True
        elif not need and self._bar:
            self.sb.pack_forget()
            self._bar = False
            self.cv.yview_moveto(0)

    def reveal(self, widget):
        """Scroll just enough to bring ``widget`` into view (centred if it was out of sight)."""
        try:
            self.update_idletasks()
            total, view = self.inner.winfo_height(), self.cv.winfo_height()
            if total <= view:
                return
            y = widget.winfo_rooty() - self.inner.winfo_rooty()
            h = widget.winfo_height()
            top = self.cv.canvasy(0)
            if y < top + 4 or y + h > top + view - 4:
                self.cv.yview_moveto(max(0.0, (y + h / 2 - view / 2) / total))
        except tk.TclError:
            pass

    def bind_wheel(self, widget=None):
        widget = widget or self.inner
        widget.bind("<MouseWheel>", self._wheel, add="+")
        widget.bind("<Button-4>", lambda e: self._scroll(-2), add="+")
        widget.bind("<Button-5>", lambda e: self._scroll(2), add="+")
        for child in widget.winfo_children():
            self.bind_wheel(child)

    def _scroll(self, n):
        if self._bar:
            self.cv.yview_scroll(n, "units")

    def _wheel(self, e):
        self._scroll(-2 if e.delta > 0 else 2)
        return "break" if self._bar else None

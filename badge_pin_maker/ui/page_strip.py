"""The strip of pages under the sheet: one small card per page, plus an "Add page" button.

Each card shows a miniature of its sheet (the pins in their places, the filled ones in the
main colour), the page's name, and its pin shape and size. Click a card to open that page; the
open page has a ⋯ button, and right-clicking any card opens the same menu: rename, duplicate,
move left or right, delete.
"""

import tkinter as tk

from . import theme as T
from .buttons import Btn
from .widgets import round_rect


class PageChip(tk.Canvas):
    """One page's card. It is drawn again by PageStrip whenever anything about the page changes."""
    W, H = 214, 60

    def __init__(self, parent, app, i, fam):
        super().__init__(parent, width=self.W, height=self.H, bg=T.BG, highlightthickness=0,
                         cursor="hand2")
        self.app, self.i, self.fam = app, i, fam
        self._hover = False
        self._more = None                              # the ⋯ button's box, when it has one
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Button-3>", lambda e: self.app.page_menu(self.i, e))
        self.bind("<Button-2>", lambda e: self.app.page_menu(self.i, e))
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.draw()

    def _set_hover(self, on):
        self._hover = on
        self.draw()

    def _press(self, e):
        self._x0, self._moved = e.x_root, False
        self.app.strip.cv.scan_mark(e.x_root, 0)

    def _drag(self, e):
        """Dragging a card slides the whole strip sideways (it is not a click)."""
        if abs(e.x_root - self._x0) > 5:
            self._moved = True
        if self._moved:
            self.app.strip.cv.scan_dragto(e.x_root, 0, gain=1)
            self.app.strip.sync_arrows()

    def _release(self, e):
        if not self._moved:
            self._click(e)

    def _click(self, e):
        if self._more and self._more[0] <= e.x <= self._more[2] and self._more[1] <= e.y <= self._more[3]:
            self.app.page_menu(self.i, e)
        else:
            self.app.goto_page(self.i)

    def draw(self):
        """Paint the card: the miniature, the name and the details."""
        app, i = self.app, self.i
        self.delete("all")
        on = i == app.page_i
        pg = app.pages[i]
        L, p, filled = app.page_summary(i)
        edge = T.TEAL if on else (T.MUTED if self._hover else T.BORDER)
        round_rect(self, 1, 1, self.W - 1, self.H - 1, 12,
                   fill=T.CARD if on or self._hover else T.BG, outline=edge, width=2 if on else 1)
        # the miniature: the paper with a dot for every pin place
        bw, bh = 38, 44
        pw, ph = L["page_w"], L["page_h"]
        k = min(bw / pw, bh / ph)
        x0, y0 = 12 + (bw - pw * k) / 2, (self.H - ph * k) / 2
        self.create_rectangle(x0, y0, x0 + pw * k, y0 + ph * k, fill=T.PAPER, outline=T.PAPER_EDGE)
        pts = L["points"]
        r = max(0.9, min(p["w"], p["h"]) * k / 2 * 0.8)
        for n, (cx, cy) in enumerate(pts):
            x, y = x0 + cx * k, y0 + cy * k
            if n in filled:
                self.create_oval(x - r, y - r, x + r, y + r, fill=T.TEAL, outline="")
            else:
                self.create_oval(x - r, y - r, x + r, y + r, fill=T.EMPTY_FILL,
                                 outline=T.EMPTY_LINE)
        # the words
        tx = 12 + bw + 12
        name = pg["name"] if len(pg["name"]) <= 14 else pg["name"][:13] + "…"
        self.create_text(tx, 21, text=name, anchor="w", fill=T.TEXT, font=(self.fam, 10, "bold"))
        self.create_text(tx, 39, text=app.page_detail(i, p, len(pts), len(filled)), anchor="w",
                         fill=T.MUTED, font=(self.fam, 8))
        self._more = None
        if on:
            bx, by = self.W - 20, 20
            self._more = (bx - 12, by - 12, bx + 12, by + 12)
            if self._hover:
                self.create_oval(*self._more, fill=T.SAND, outline="")
            for dx in (-6, 0, 6):
                self.create_oval(bx + dx - 1.6, by - 1.6, bx + dx + 1.6, by + 1.6,
                                 fill=T.MUTED, outline="")


class PageStrip(tk.Frame):
    """The row of page cards (it scrolls sideways when there are many) and the Add button."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=T.BG)
        self.app = app
        fam = app.base_font[0]
        self.fam = fam
        # always visible at the right, in the main colour, so adding a page is easy to find
        add = Btn(self, "Add page", app.add_page, kind="accent", icon="plus", bg=T.BG,
                  height=PageChip.H - 8, width=128)
        add.pack(side="right", padx=(10, 0))
        self.left = _Arrow(self, -1, self._slide)
        self.right = _Arrow(self, 1, self._slide)
        self.right.pack(side="right", padx=(6, 0))
        self.left.pack(side="left", padx=(0, 6))
        self.cv = tk.Canvas(self, height=PageChip.H, bg=T.BG, highlightthickness=0,
                            xscrollincrement=1)
        self.cv.pack(side="left", fill="x", expand=True)
        self.cv.bind("<Configure>", lambda e: self.sync_arrows())
        self.row = tk.Frame(self.cv, bg=T.BG)
        self._win = self.cv.create_window(0, 0, window=self.row, anchor="nw")
        self.row.bind("<Configure>", self._row_resized)
        self.chips = []
        for w in (self.cv, self.row):
            w.bind("<MouseWheel>", self._wheel)
            w.bind("<Button-4>", lambda e: self._wheel(type("E", (), {"delta": 1})))
            w.bind("<Button-5>", lambda e: self._wheel(type("E", (), {"delta": -1})))
            w.bind("<ButtonPress-1>", lambda e: self.cv.scan_mark(e.x_root, 0))
            w.bind("<B1-Motion>", lambda e: (self.cv.scan_dragto(e.x_root, 0, gain=1),
                                             self.sync_arrows()))

    def _row_resized(self, e):
        self.cv.configure(scrollregion=(0, 0, e.width, PageChip.H))
        self.sync_arrows()

    def _wheel(self, e):
        self.cv.xview_scroll(-120 if e.delta > 0 else 120, "units")
        self.sync_arrows()

    def _slide(self, step):
        """The ‹ › buttons: slide by about two cards, smoothly."""
        goal = self.cv.canvasx(0) + step * (PageChip.W + 8) * 2
        goal = max(0, min(goal, self.row.winfo_reqwidth() - self.cv.winfo_width()))
        self._glide(goal)

    def _glide(self, goal, n=8):
        cur = self.cv.canvasx(0)
        if n <= 0 or abs(goal - cur) < 1:
            self.cv.xview_moveto(goal / max(self.row.winfo_reqwidth(), 1))
            self.sync_arrows()
            return
        self.cv.xview_moveto((cur + (goal - cur) / 2.5) / max(self.row.winfo_reqwidth(), 1))
        self.after(16, lambda: self._glide(goal, n - 1))

    def sync_arrows(self):
        """Show ‹ and › only while there is more to see on that side."""
        try:
            total, view, x = self.row.winfo_reqwidth(), self.cv.winfo_width(), self.cv.canvasx(0)
        except tk.TclError:
            return
        for arrow, show in ((self.left, x > 2), (self.right, x + view < total - 2)):
            if show:
                arrow.show()
            else:
                arrow.hide()

    def refresh(self):
        """Rebuild every card (cheap: a handful of small drawings) and bring the open page
        into view.
        """
        for c in self.chips:
            c.destroy()
        self.chips = []
        for i in range(len(self.app.pages)):
            chip = PageChip(self.row, self.app, i, self.fam)
            chip.pack(side="left", padx=(0, 8))
            chip.bind("<MouseWheel>", self._wheel)
            chip.bind("<Button-4>", lambda e: self._wheel(type("E", (), {"delta": 1})))
            chip.bind("<Button-5>", lambda e: self._wheel(type("E", (), {"delta": -1})))
            self.chips.append(chip)
        self.after_idle(self._reveal)

    def _reveal(self):
        """Scroll so the open page's card is fully visible."""
        try:
            self.update_idletasks()
            i = self.app.page_i
            chip = self.chips[i]
            total = max(self.row.winfo_reqwidth(), 1)
            view = self.cv.winfo_width()
            if total <= view:
                self.cv.xview_moveto(0)
                self.sync_arrows()
                return
            left, right = chip.winfo_x(), chip.winfo_x() + chip.winfo_reqwidth()
            cur = self.cv.canvasx(0)
            if left < cur:
                self.cv.xview_moveto(left / total)
            elif right > cur + view:
                self.cv.xview_moveto((right - view) / total)
            self.sync_arrows()
        except (tk.TclError, IndexError):
            pass


class _Arrow(tk.Canvas):
    """A small ‹ or › button at the end of the strip. It is only there when the strip can slide
    that way."""
    W = 30

    def __init__(self, parent, step, command):
        super().__init__(parent, width=self.W, height=PageChip.H, bg=T.BG, highlightthickness=0,
                         cursor="hand2")
        self.step, self.command, self._shown = step, command, False
        self._hover = False
        self.bind("<Button-1>", lambda e: self._shown and self.command(self.step))
        self.bind("<Enter>", lambda e: self._set(True))
        self.bind("<Leave>", lambda e: self._set(False))
        self._draw()

    def _set(self, on):
        self._hover = on
        self._draw()

    def _draw(self):
        self.delete("all")
        if not self._shown:
            self.config(cursor="")
            return
        self.config(cursor="hand2")
        round_rect(self, 2, 8, self.W - 2, PageChip.H - 8, 10,
                   fill=T.SAND if self._hover else T.CARD, outline=T.BORDER)
        x, y, k = self.W / 2, PageChip.H / 2, 5
        d = -1 if self.step < 0 else 1
        self.create_line(x - d * k * 0.6, y - k, x + d * k * 0.6, y, x - d * k * 0.6, y + k,
                         fill=T.TEXT, width=2, capstyle="round", joinstyle="round")

    def show(self):
        """Light up: there is more to see on this side."""
        if not self._shown:
            self._shown = True
            self._draw()

    def hide(self):
        """Fade out (it keeps its place, so the strip never jumps)."""
        if self._shown:
            self._shown = False
            self._draw()

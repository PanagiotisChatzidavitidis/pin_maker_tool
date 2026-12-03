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
        self.bind("<Button-1>", self._click)
        self.bind("<Button-3>", lambda e: self.app.page_menu(self.i, e))
        self.bind("<Button-2>", lambda e: self.app.page_menu(self.i, e))
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.draw()

    def _set_hover(self, on):
        self._hover = on
        self.draw()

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
        add = Btn(self, "Add page", app.add_page, kind="soft", icon="plus", bg=T.BG, height=40)
        add.pack(side="right", padx=(10, 0))
        self.cv = tk.Canvas(self, height=PageChip.H, bg=T.BG, highlightthickness=0)
        self.cv.pack(side="left", fill="x", expand=True)
        self.row = tk.Frame(self.cv, bg=T.BG)
        self._win = self.cv.create_window(0, 0, window=self.row, anchor="nw")
        self.row.bind("<Configure>", lambda e: self.cv.configure(
            scrollregion=(0, 0, e.width, PageChip.H)))
        self.chips = []
        for w in (self.cv, self.row):
            w.bind("<MouseWheel>", self._wheel)
            w.bind("<Button-4>", lambda e: self.cv.xview_scroll(-2, "units"))
            w.bind("<Button-5>", lambda e: self.cv.xview_scroll(2, "units"))

    def _wheel(self, e):
        self.cv.xview_scroll(-1 if e.delta > 0 else 1, "units")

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
                return
            left, right = chip.winfo_x(), chip.winfo_x() + chip.winfo_reqwidth()
            cur = self.cv.canvasx(0)
            if left < cur:
                self.cv.xview_moveto(left / total)
            elif right > cur + view:
                self.cv.xview_moveto((right - view) / total)
        except (tk.TclError, IndexError):
            pass

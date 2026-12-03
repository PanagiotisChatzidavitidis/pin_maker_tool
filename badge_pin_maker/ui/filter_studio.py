"""The Filter page of the crop window's side panel.

A filter is optional. At the top: the on / off card. Then one strip of the looks that suit this
picture, and below it every look in a single grid (category pills only filter what shows; the
recommended ones carry a star, and the one in use is marked in both places). Once a filter is on,
its intensity and a "hold to compare" button stay pinned at the bottom. Every tile is a live
preview on the pin's own picture at the strength it would get. The panel only edits the crop
window's filter state (``dlg.filter_set`` / ``dlg.filter_change``).
"""

import tkinter as tk
from tkinter import ttk

from .. import filters as filters_mod
from . import theme as T
from .buttons import Btn
from .ring_card import FilterCard
from .tiles import Gallery, ScrollPage, Tiles
from .widgets import FlatSlider, Toggle

BIG, SMALL = 84, 76      # preview sizes in pixels: the strip, the grid


class FilterStudio(tk.Frame):
    """``dlg`` is the crop window."""

    def __init__(self, parent, dlg):
        super().__init__(parent, bg=T.CARD)
        self.dlg = dlg
        self._job = None
        self._tkeys = {}
        self._shown = None

        self.card = FilterCard(self, dlg)
        self.card.pack(side="top", fill="x", padx=18, pady=(10, 2))

        # intensity + compare stay pinned under the card (only while a filter is on)
        self.bar = tk.Frame(self, bg=T.CARD)
        ttk.Label(self.bar, text="Intensity", style="Card.TLabel").grid(row=0, column=0,
                                                                     sticky="w")
        self.pct = ttk.Label(self.bar, text="", style="Value.TLabel", anchor="e")
        self.pct.grid(row=0, column=2, sticky="e")
        self.slider = FlatSlider(self.bar, dlg.v_f_amount, 0.05, 1.0, origin=0.05,
                                 command=lambda: self.after_idle(self._slid))
        self.slider.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(4, 8))
        self.bar.columnconfigure(1, weight=1)
        self.cmp = Btn(self.bar, "Hold to compare", icon="compare", height=34)
        self.cmp.grid(row=2, column=0, columnspan=3, sticky="ew")
        # the filter can colour the ring too (so the whole pin matches)
        rr = tk.Frame(self.bar, bg=T.CARD)
        rr.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        names = tk.Frame(rr, bg=T.CARD)
        names.pack(side="left")
        ttk.Label(names, text="Apply to the ring too", style="Card.TLabel").pack(anchor="w")
        self.ring_note = ttk.Label(names, text="", style="Muted.TLabel")
        self.ring_note.pack(anchor="w")
        self.v_ring_too = tk.BooleanVar(value=dlg.f_ring)
        Toggle(rr, self.v_ring_too, bg=T.CARD).pack(side="right")
        self.v_ring_too.trace_add("write", lambda *_: dlg.filter_ring_set(self.v_ring_too.get()))
        self.cmp.bind("<ButtonPress-1>", lambda e: dlg.compare(True), add="+")
        self.cmp.bind("<ButtonRelease-1>", lambda e: dlg.compare(False), add="+")
        self.cmp.bind("<Leave>", lambda e: dlg.compare(False), add="+")

        self.page = ScrollPage(self)
        self.page.pack(side="top", fill="both", expand=True)
        body = self.page.inner

        tk.Label(body, text="BEST FOR YOUR PICTURE", bg=T.CARD, fg=T.MUTED,
                 font=("TkDefaultFont", 8, "bold")).pack(anchor="w", padx=18, pady=(16, 6))
        self.picks = None                    # built once the picture is there
        self.picks_box = tk.Frame(body, bg=T.CARD)
        self.picks_box.pack(anchor="w", padx=12)

        tk.Label(body, text="ALL LOOKS", bg=T.CARD, fg=T.MUTED,
                 font=("TkDefaultFont", 8, "bold")).pack(anchor="w", padx=18, pady=(18, 6))
        items = [("_none", "Original", None)] + [
            (n, label, g) for g in filters_mod.GROUPS for n, label in filters_mod.in_group(g)]
        self.gallery = Gallery(body, items, 4, SMALL, self._pick, list(filters_mod.GROUPS),
                               reveal=self.page.reveal)
        self.gallery.pack(fill="x")
        tk.Label(body, text="Every look keeps shadows and highlights inside what paper can "
                            "hold. Screens glow, paper does not: Pop adds a little back.",
                 bg=T.CARD, fg=T.MUTED, font=("TkDefaultFont", 8), wraplength=400,
                 justify="left").pack(anchor="w", padx=18, pady=(18, 24))
        self.page.bind_wheel()

    # ---- actions -----------------------------------------------------------------
    def _pick(self, ident):
        self.dlg.filter_set(None if ident == "_none" else ident)

    def _slid(self):
        self.dlg.filter_change(self.dlg.v_f_amount.get())

    # ---- keeping the panel in step with the filter -------------------------------
    def refresh(self):
        """The page was just opened: draw everything afresh."""
        self._tkeys = {}
        self.sync()
        self.soon(0)

    def sync(self):
        d = self.dlg
        self.card.refresh()
        f = d.cur_filter()
        if (f is not None) != self._shown:
            self._shown = f is not None
            if f is not None:
                self.bar.pack(side="bottom", fill="x", padx=18, pady=(8, 12), before=self.page)
            else:
                self.bar.pack_forget()
        if f is not None:
            if self.v_ring_too.get() != d.f_ring:
                self.v_ring_too.set(d.f_ring)
            self.ring_note.config(text="The border gets the same look" if d.v_ring.get()
                                  else "Needs a ring: add one on the Ring tab")
            if abs(d.v_f_amount.get() - f.amount) > 1e-6:
                d.v_f_amount.set(f.amount)
            self.pct.config(text=f"{round(f.amount * 100)}%")
        name = f.name if f else "_none"
        self.gallery.select(name)
        if self.picks:
            self.picks.select(name)
        self.soon()

    def soon(self, ms=150):
        """Redraw the previews shortly (so dragging stays smooth)."""
        if self._job is not None:
            self.after_cancel(self._job)
        self._job = self.after(ms, self._thumbs)

    def _thumbs(self):
        """Draw every look on the pin's own picture. Only what changed is redrawn."""
        self._job = None
        d = self.dlg
        src = d.view_picture(raw=True)
        if src is None or not self.winfo_ismapped():
            if d.v_tab.get() == "filter":
                self._job = self.after(200, self._thumbs)      # not on screen yet
            return
        recs = d.filter_picks()
        if self.picks is None and recs:
            items = [(n, filters_mod.NAMES[n]) for n, _a in recs] + [("_none", "Original")]
            self.picks = Tiles(self.picks_box, items, 4, BIG, self._pick, bold_first=True)
            self.picks.pack()
            self.page.bind_wheel(self.picks_box)
            self.picks.select(d.f_name or "_none")
            self.gallery.set_stars({n for n, _a in recs})
        vk = (round(d.cx, 3), round(d.cy, 3), round(d.zoom, 3), round(d.v_angle.get()),
              d.flipped, d.f_amount if d._f_touched else None)
        if self._tkeys.get("all") == vk:
            return
        self._tkeys["all"] = vk
        if self.picks is not None:
            for n, _a in recs:
                self.picks.set_image(n, d.thumb(filters_mod.apply(
                    src, (n, d.amount_for(n))), BIG))
            self.picks.set_image("_none", d.thumb(src, BIG))
        self.gallery.set_image("_none", d.thumb(src, SMALL))
        for n in filters_mod.NAMES:
            self.gallery.set_image(n, d.thumb(filters_mod.apply(src, (n, d.amount_for(n))), SMALL))

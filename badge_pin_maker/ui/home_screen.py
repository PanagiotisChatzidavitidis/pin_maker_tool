"""The start screen: a sidebar with the main actions and a grid of saved projects."""

import os
import random
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

from ..settings import save_settings
from ..version import version_text
from . import smooth
from . import theme as T
from .dialogs import messagebox
from .widgets import SearchField, SortMenu
from .icons import load_logo, make_icon, render_icon_image

# the choices of the "Sort by" box; the first one is the default
SORTS = ("Recently edited", "Recently opened", "Name A–Z", "Name Z–A", "Oldest first",
         "Most pins")


# One of these greets you each time you come to the menu.
TAGLINES = (
    "Make your own badges, little and lovely!",
    "Let's craft some teeny tiny cuties!",
    "Your very own badges, made with love!",
    "Pop out some sweet little pins!",
    "Sparkly badges are just a click away!",
)

class NavRow(tk.Frame):
    """A sidebar row: a small line icon and a label, soft highlight on hover, click to run."""

    def __init__(self, parent, kind, text, command, family):
        super().__init__(parent, bg=T.CARD, cursor="hand2")
        self.kind, self.command, self.t, self.goal, self.job = kind, command, 0.0, 0.0, None
        self.icon = tk.Label(self, bg=T.CARD, bd=0)
        self.icon.pack(side="left", padx=(12, 10), pady=9)
        self.text = tk.Label(self, text=text, bg=T.CARD, fg=T.TEXT, font=(family, 10), anchor="w")
        self.text.pack(side="left", fill="x", expand=True)
        for w in (self, self.icon, self.text):
            w.bind("<Enter>", lambda e: self._go(1.0), add="+")
            w.bind("<Leave>", self._leave, add="+")
            w.bind("<Button-1>", lambda e: self.command(), add="+")
        self.bind("<Destroy>", self._stop, add="+")
        self._paint(0.0)

    def _stop(self, e):
        """Stop the hover fade if the row goes away mid-way."""
        if e.widget is self and self.job is not None:
            try:
                self.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None

    def _paint(self, t):
        col = T._mix(T.CARD, T.HOVER, t)
        ink = T._mix(T.TEXT, T.TEAL, t)
        try:
            self._img = smooth.nav_icon(self.kind, ink, col)
            self.config(bg=col)
            self.icon.config(bg=col, image=self._img)
            self.text.config(bg=col, fg=ink)
        except tk.TclError:
            return False
        return True

    def _go(self, goal):
        self.goal = goal
        if self.job is None:
            try:
                self.job = self.after(0, self._step)
            except tk.TclError:                  # the window is closing
                self.job = None

    def _step(self):
        self.job = None
        d = 1 / 6
        self.t = min(self.goal, self.t + d) if self.t < self.goal else max(self.goal, self.t - d)
        if self._paint(self.t * self.t * (3 - 2 * self.t)) and self.t != self.goal:
            try:
                self.job = self.after(16, self._step)
            except tk.TclError:
                self.job = None

    def _leave(self, _e):
        try:
            x, y = self.winfo_pointerxy()
            under = self.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            under = None
        if under is None or not (under == self or str(under).startswith(str(self) + ".")):
            self._go(0.0)


class HomeScreen(tk.Frame):
    """Start screen: sidebar (brand, actions, options, exit) + projects list."""
    ICON = 84                   # round thumbnail on each card
    SIDE_W = 276
    CARD_MIN_W = 250            # cards are at least this wide; the grid fits as many as it can
    CARD_H = 218
    GAP = 18

    def __init__(self, app):
        """Build the sidebar (brand, actions, options) and the empty, scrollable project list.
        """
        super().__init__(app, bg=T.BG)
        self.app = app
        self._icons = {}                # (path, mtime, size) -> finished thumbnail
        self._pending = {}              # thumbnail key -> [(label, art)] still being made
        self.shown = []                 # names of the projects listed, in order
        self._cards = []                # the card frames in the grid (the "New project" tile first)
        self._cols = 0                  # columns the grid currently has
        self._items = []                # every project found in the folder
        self._gen = 0                   # bumped on every redraw, so old thumbnail jobs stop
        self._search_job = None
        self._sb_on = False
        fam = app.base_font[0]
        self._placeholder = make_icon(None, self.ICON)       # shown until a thumbnail is ready
        sort = app.settings.get("sort")
        self.v_sort = tk.StringVar(value=sort if sort in SORTS else SORTS[0])
        self.v_search = tk.StringVar()

        # ---- sidebar -------------------------------------------------------
        side = tk.Frame(self, bg=T.CARD, width=self.SIDE_W)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(self, bg=T.BORDER, width=1).pack(side="left", fill="y")
        pad = ttk.Frame(side, style="Card.TFrame", padding=(22, 26, 22, 18))
        pad.pack(fill="both", expand=True)

        # the header: the mascot big on a soft round plate, then the name and a cute line
        self._hero = smooth.hero_logo(112, T._mix(T.CARD, T.TEAL, 0.16), T.CARD)
        self.logo_lbl = tk.Label(pad, image=self._hero, bg=T.CARD, bd=0)
        self.logo_lbl.pack(pady=(4, 12))
        tk.Label(pad, text="Ozzie's Pin Studio", bg=T.CARD, fg=T.PETROL,
                 font=("Georgia", 19, "bold")).pack()
        self.tagline = tk.Label(pad, text=random.choice(TAGLINES), bg=T.CARD, fg=T.MUTED,
                                font=(fam, 9), wraplength=self.SIDE_W - 60, justify="center")
        self.tagline.pack(pady=(6, 22))

        self.btn_new = ttk.Button(pad, text="+  New project", style="Hero.TButton",
                                  command=app.new_canvas)
        self.btn_new.pack(fill="x")

        nav = tk.Frame(pad, bg=T.CARD)
        nav.pack(fill="x", pady=(18, 0))
        self.btn_browse = NavRow(nav, "folder", "Browse for a project…", app.open_canvas, fam)
        self.btn_browse.pack(fill="x")
        more = self.more_row = tk.Frame(nav, bg=T.CARD)
        more.pack(fill="x", pady=(2, 0))
        NavRow(more, "sliders", "Options", app.open_options, fam).pack(fill="x")
        NavRow(more, "info", "About", app.open_about, fam).pack(fill="x", pady=(2, 0))

        foot = tk.Frame(pad, bg=T.CARD)
        foot.pack(side="bottom", fill="x")
        NavRow(foot, "exit", "Exit", app.on_close, fam).pack(fill="x")
        tk.Label(foot, text=version_text(), bg=T.CARD, fg=T.MUTED, font=(fam, 8),
                 anchor="w").pack(fill="x", padx=12, pady=(8, 0))

        # ---- main area -----------------------------------------------------
        main = ttk.Frame(self, padding=(40, 32, 40, 0))
        main.pack(side="left", fill="both", expand=True)
        top = ttk.Frame(main)
        top.pack(fill="x")
        ttk.Label(top, text="Your projects", style="Page.TLabel").pack(side="left")
        self.count_lbl = ttk.Label(main, style="Hint.TLabel")
        self.count_lbl.pack(anchor="w", pady=(2, 0))

        bar = self.search_row = ttk.Frame(main)
        bar.pack(fill="x", pady=(16, 0))
        SearchField(bar, self.v_search, family=fam).pack(side="left")
        self.v_search.trace_add("write", lambda *_: self._search_changed())
        SortMenu(bar, self.v_sort, SORTS, command=self._sort_changed, family=fam).pack(side="right")

        body = self.body = ttk.Frame(main)
        body.pack(fill="both", expand=True, pady=(16, 0))
        self.cv = tk.Canvas(body, bg=T.BG, highlightthickness=0)
        self.sb = ttk.Scrollbar(body, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self._on_scroll)
        self.cv.pack(side="left", fill="both", expand=True)
        self.list = tk.Frame(self.cv, bg=T.BG)
        # the list is a gap wider than the window and shifted left by half of it, so the equal
        # half-gap margins around every card hang outside the visible area
        self._win = self.cv.create_window(-self.GAP // 2, 0, anchor="nw", window=self.list)
        self.list.bind("<Configure>", lambda e: self._fit_scrollregion())
        self.cv.bind("<Configure>", self._canvas_resized)
        self._fam = fam
        # bind_all (without add=) so a rebuilt HomeScreen replaces the old handler
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(seq, self._on_wheel)

    def _fit_scrollregion(self):
        """The scrollable area is never smaller than the window, so a short list can't be
        dragged up and away, leaving blank space.
        """
        h = max(self.list.winfo_reqheight(), self.cv.winfo_height())
        self.cv.configure(scrollregion=(0, 0, max(1, self.cv.winfo_width()), h))

    def _canvas_resized(self, e):
        """The window changed size: stretch the list and re-flow the cards."""
        self.cv.itemconfigure(self._win, width=e.width + self.GAP)
        self._layout()
        self._fit_scrollregion()

    def _on_scroll(self, lo, hi):
        """Show the scrollbar only when the list is taller than the window."""
        self.sb.set(lo, hi)
        need = float(lo) > 0.0 or float(hi) < 1.0
        if need and not self._sb_on:
            self._sb_on = True
            self.sb.pack(side="right", fill="y", before=self.cv)
        elif not need and self._sb_on:
            self._sb_on = False
            self.sb.pack_forget()

    def _on_wheel(self, e):
        """Scroll the list with the mouse wheel. Windows and macOS report ``delta``; Linux
        sends buttons 4 and 5.
        """
        try:
            if not self.winfo_ismapped():
                return
            if e.num == 4:
                step = -1
            elif e.num == 5:
                step = 1
            else:
                step = -1 if e.delta > 0 else 1
            lo, hi = self.cv.yview()
            if lo <= 0.0 and hi >= 1.0:           # everything fits: nothing to scroll
                return
            self.cv.yview_scroll(step * 2, "units")
        except tk.TclError:
            pass

    def refresh(self):
        """Look at the projects folder again and redraw the list."""
        self._items = self.app.scan_canvases()
        self._render()

    def _search_changed(self):
        """The search text changed: redraw shortly after the last keystroke."""
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(150, self._render)

    def _sort_changed(self):
        """A different sort order was chosen: remember it and redraw."""
        self.app.settings["sort"] = self.v_sort.get()
        save_settings(self.app.settings)
        self._render()

    def _sorted(self, items):
        """``items`` in the order chosen in the "Sort by" box."""
        how = self.v_sort.get()
        if how == "Name A–Z":
            return sorted(items, key=lambda i: i["name"].casefold())
        if how == "Name Z–A":
            return sorted(items, key=lambda i: i["name"].casefold(), reverse=True)
        if how == "Oldest first":
            return sorted(items, key=lambda i: i["mtime"])
        if how == "Most pins":
            return sorted(items, key=lambda i: (-i["pins"], i["name"].casefold()))
        if how == "Recently opened":
            order = {os.path.normcase(p): n for n, p in enumerate(self.app.recent_paths())}
            return sorted(items, key=lambda i: (
                order.get(os.path.normcase(os.path.abspath(i["path"])), len(order)),
                -i["mtime"]))
        return sorted(items, key=lambda i: i["mtime"], reverse=True)      # recently edited

    def _render(self):
        """Draw the list: the search filter and sort order applied, a "Jump back in" row of
        recent projects, and the cards. Thumbnails are filled in afterwards, in the
        background.
        """
        if self._search_job is not None:          # a queued redraw would only repeat this one
            self.after_cancel(self._search_job)
            self._search_job = None
        self._gen += 1
        self._pending = {}
        self.shown = []
        self._cards, self._cols = [], 0
        for w in self.list.winfo_children():
            w.destroy()
        query = self.v_search.get().strip().casefold()
        total = len(self._items)
        items = [i for i in self._items
                 if not query or query in i["name"].casefold()]
        noun = "project" if total == 1 else "projects"
        if query:
            self.count_lbl.config(text=f"{len(items)} of {total} {noun}")
        else:
            self.count_lbl.config(text=f"{total} {noun}")
        if not total:
            self._welcome()
        elif not items:
            self._empty_state("Nothing found", f"No project matches “{self.v_search.get().strip()}”.")
        else:
            self.grid_host = tk.Frame(self.list, bg=T.BG)
            self.grid_host.pack(fill="x", pady=(2, 0))
            if not query:
                self._cards.append(self._new_tile())
            for info in self._sorted(items):
                self.shown.append(info["name"])
                self._cards.append(self._card(info))
            self._layout(force=True)
        self.update_idletasks()
        self._fit_scrollregion()
        self.cv.yview_moveto(0)
        self._start_thumbs()

    def new_tagline(self):
        """Pick a different greeting (called each time the menu is shown)."""
        others = [t for t in TAGLINES if t != self.tagline.cget("text")]
        self.tagline.config(text=random.choice(others))

    def _welcome(self):
        """The first-run page: a greeting and three big cards (new project, open one, tour)."""
        box = tk.Frame(self.list, bg=T.BG)
        box.pack(fill="x", pady=(40, 0))
        self._empty_icon = load_logo(96)
        tk.Label(box, image=self._empty_icon, bg=T.BG).pack()
        tk.Label(box, text="Welcome! Let's make some pins", bg=T.BG, fg=T.PETROL,
                 font=("Georgia", 20, "bold")).pack(pady=(14, 4))
        tk.Label(box, text="Your projects will show up here once you have made some.", bg=T.BG,
                 fg=T.MUTED, font=(self._fam, 10)).pack()
        row = tk.Frame(box, bg=T.BG)
        row.pack(pady=(26, 0))
        self._welcome_imgs = []
        cards = (("page", "New project", "Start a fresh project and fill it with your pictures.",
                  self.app.new_canvas),
                 ("folder", "Open a project", "Pick up a project you saved earlier.",
                  self.app.open_canvas),
                 ("play", "Take the tour", "Ozzie shows you around in about a minute.",
                  self.app.replay_guide))
        for i, (icon, title, note, cmd) in enumerate(cards):
            edge = tk.Frame(row, bg=T.BORDER, cursor="hand2")
            edge.pack(side="left", padx=(0 if i == 0 else 16, 0))
            card = tk.Frame(edge, bg=T.CARD, width=230, height=170, cursor="hand2")
            card.pack(padx=1, pady=1)
            card.pack_propagate(False)
            img = smooth.nav_icon(icon, T.TEAL, T.CARD, 34)
            self._welcome_imgs.append(img)
            tk.Label(card, image=img, bg=T.CARD, bd=0).pack(pady=(22, 8))
            tk.Label(card, text=title, bg=T.CARD, fg=T.TEXT,
                     font=(self._fam, 12, "bold")).pack()
            tk.Label(card, text=note, bg=T.CARD, fg=T.MUTED, font=(self._fam, 9),
                     wraplength=190, justify="center").pack(pady=(4, 0))
            def hover(on, e=edge):
                e.configure(bg=T.TEAL if on else T.BORDER)
            for w in (edge, card, *card.winfo_children()):
                w.bind("<Button-1>", lambda e, c=cmd: c())
                w.bind("<Enter>", lambda e, h=hover: h(True))
                w.bind("<Leave>", lambda e, h=hover: h(False))

    def _empty_state(self, title, text, button=False):
        """The friendly message shown when there is nothing to list."""
        box = tk.Frame(self.list, bg=T.BG)
        box.pack(fill="x", pady=(70, 0))
        self._empty_icon = load_logo(96)
        tk.Label(box, image=self._empty_icon, bg=T.BG).pack()
        tk.Label(box, text=title, bg=T.BG, fg=T.PETROL,
                 font=("Georgia", 18, "bold")).pack(pady=(16, 4))
        tk.Label(box, text=text, bg=T.BG, fg=T.MUTED, font=(self._fam, 10)).pack()
        if button:
            ttk.Button(box, text="+  New project", style="Hero.TButton",
                       command=self.app.new_canvas).pack(pady=(18, 0))
        else:
            ttk.Button(box, text="Clear search", style="Ghost.TButton",
                       command=lambda: self.v_search.set("")).pack(pady=(18, 0))

    # ---- thumbnails: made in a background thread so the list appears at once
    def _thumb(self, parent, info, bg):
        """A label with the project's round thumbnail. It shows a placeholder first if the
        real picture still has to be made.
        """
        key = (info["path"], info["mtime"], self.ICON)
        photo = self._icons.get(key)
        lbl = tk.Label(parent, bg=bg)
        if photo is None and info["art"] is None:
            photo = self._icons[key] = make_icon(None, self.ICON)
        if photo is not None:
            lbl.config(image=photo)
        else:
            lbl.config(image=self._placeholder)
            self._pending.setdefault(key, []).append((lbl, info["art"]))
        return lbl

    def _start_thumbs(self):
        """Make the missing thumbnails one by one in a thread; the main thread picks them up
        and puts them in place as they arrive.
        """
        if not self._pending:
            return
        gen, jobs = self._gen, {k: v[0][1] for k, v in self._pending.items()}
        ready = queue.Queue()

        def work():
            for key, art in jobs.items():
                if gen != self._gen:
                    return
                try:
                    ready.put((key, render_icon_image(art, self.ICON)))
                except Exception:  # noqa: BLE001 - a broken picture just keeps the placeholder
                    ready.put((key, None))

        threading.Thread(target=work, daemon=True).start()
        self._poll_thumbs(ready, gen, len(jobs))

    def _poll_thumbs(self, ready, gen, left):
        """Collect finished thumbnails (main thread only: Tk images are made here)."""
        if gen != self._gen:
            return
        while left:
            try:
                key, im = ready.get_nowait()
            except queue.Empty:
                break
            left -= 1
            if im is None:
                continue
            photo = self._icons[key] = ImageTk.PhotoImage(im)
            for lbl, _art in self._pending.get(key, []):
                try:
                    lbl.config(image=photo)
                except tk.TclError:
                    pass
        if left:
            self.after(30, self._poll_thumbs, ready, gen, left)

    # ---- the card grid
    def _layout(self, force=False):
        """Flow the cards into as many equal columns as fit the window."""
        if not self._cards:
            return
        width = max(self.cv.winfo_width(), 1)
        cols = max(1, (width + self.GAP) // (self.CARD_MIN_W + self.GAP))
        if cols == self._cols and not force:
            return
        host = self.grid_host
        for c in range(max(cols, self._cols)):
            host.columnconfigure(c, weight=1 if c < cols else 0,
                                 uniform="cards" if c < cols else "")
        for n, card in enumerate(self._cards):
            r, c = divmod(n, cols)
            card.grid(row=r, column=c, sticky="nsew",
                      padx=self.GAP // 2,
                      pady=(0, self.GAP))
        self._cols = cols

    def _shell(self, bg):
        """An empty fixed-size card: a 1px border frame (lights up on hover) around the body."""
        outer = tk.Frame(self.grid_host, bg=T.BORDER, height=self.CARD_H)
        outer.pack_propagate(False)
        card = tk.Frame(outer, bg=bg)
        card.pack(fill="both", expand=True, padx=1, pady=1)
        return outer, card

    def _new_tile(self):
        """The first tile of the grid: a gentle "start a new project" invitation."""
        outer, card = self._shell(T.BG)
        S = self.ICON
        self._plus_img = smooth.plus_icon(T.TEAL, T.BG, S)
        plus = tk.Label(card, image=self._plus_img, bg=T.BG, bd=0)
        plus.pack(pady=(28, 12))
        name = tk.Label(card, text="New project", bg=T.BG, fg=T.TEAL,
                        font=("Georgia", 13, "bold"))
        name.pack()
        sub = tk.Label(card, text="Start a fresh project", bg=T.BG, fg=T.MUTED,
                       font=(self._fam, 9))
        sub.pack(pady=(2, 0))

        def recolour(col):                       # the picture has its background baked in
            self._plus_img = smooth.plus_icon(T.TEAL, col, S)
            plus.config(image=self._plus_img)
        self._make_clickable(outer, (card, plus, name, sub), self.app.new_canvas, rest=T.BG,
                             on_paint=recolour)
        return outer

    def _card(self, info):
        """One project card: round thumbnail, name, details, date and a Delete link.
        Clicking the card opens the project.
        """
        fam = self._fam
        outer, card = self._shell(T.CARD)

        foot = tk.Frame(card, bg=T.CARD)
        foot.pack(side="bottom", fill="x", padx=16, pady=(0, 12))
        when = time.strftime("%d %b %Y", time.localtime(info["mtime"]))
        date = tk.Label(foot, text=when, bg=T.CARD, fg=T.MUTED, font=(fam, 9))
        date.pack(side="left")
        dele = tk.Label(foot, text="Delete", bg=T.CARD, fg=T.MUTED, cursor="hand2",
                        font=(fam, 9, "underline"))
        dele.pack(side="right")
        dele.bind("<Button-1>", lambda e, i=info: self.delete(i))
        dele.bind("<Enter>", lambda e: dele.config(fg=T.WARN))
        dele.bind("<Leave>", lambda e: dele.config(fg=T.MUTED))
        ren = tk.Label(foot, text="Rename", bg=T.CARD, fg=T.MUTED, cursor="hand2",
                       font=(fam, 9, "underline"))
        ren.pack(side="right", padx=(0, 10))
        ren.bind("<Button-1>", lambda e, i=info: self.app.rename_project(i["path"]))
        ren.bind("<Enter>", lambda e: ren.config(fg=T.TEAL))
        ren.bind("<Leave>", lambda e: ren.config(fg=T.MUTED))

        icon = self._thumb(card, info, T.CARD)
        icon.pack(pady=(24, 10))
        title = info["name"] if len(info["name"]) <= 22 else info["name"][:21].rstrip() + "…"
        name = tk.Label(card, text=title, bg=T.CARD, fg=T.PETROL, font=("Georgia", 13, "bold"))
        name.pack()
        n = info["pins"]
        sub = tk.Label(card, bg=T.CARD, fg=T.MUTED, font=(fam, 9),
                       text=(f"{info['paper']}  ·  {info['pages']} pages  ·  {n} pin{'s' if n != 1 else ''}"
                             if info.get("pages", 1) > 1 else
                             f"{info['paper']}  ·  {info['pin']}  ·  {n} pin{'s' if n != 1 else ''}"))
        sub.pack(pady=(3, 0))

        self._make_clickable(outer, (card, icon, name, sub, foot, date, dele, ren),
                             lambda p=info["path"]: self.app.open_path(p), skip=(dele, ren))
        return outer

    def _make_clickable(self, outer, widgets, action, skip=(), rest=None, on_paint=None):
        """Make a card run ``action`` when clicked. Hovering fades its background and border
        towards the theme's hover colours (and back), a few quick frames, nothing flashy.
        ``rest`` is the card's normal colour (the theme's card colour unless given); colours
        are read when the card is used, so they always match the current theme.
        """
        state = {"t": 0.0, "goal": 0.0, "job": None}
        STEPS, MS = 7, 16

        def paint(t):
            base = rest or T.CARD
            try:
                outer.config(bg=T._mix(T.BORDER, T.TEAL, t))
                col = T._mix(base, T.HOVER, t)
                for w in widgets:
                    w.config(bg=col)
                if on_paint:
                    on_paint(col)
            except tk.TclError:                  # the card was destroyed mid-fade
                state["job"] = None
                return False
            return True

        def step():
            state["job"] = None
            d = 1.0 / STEPS
            if state["t"] < state["goal"]:
                state["t"] = min(state["goal"], state["t"] + d)
            else:
                state["t"] = max(state["goal"], state["t"] - d)
            ease = state["t"] * state["t"] * (3 - 2 * state["t"])       # smoothstep
            if paint(ease) and state["t"] != state["goal"]:
                state["job"] = outer.after(MS, step)

        def go(goal):
            state["goal"] = goal
            if state["job"] is None:
                state["job"] = outer.after(0, step)

        def leave(_e):
            try:
                x, y = outer.winfo_pointerxy()
                under = outer.winfo_containing(x, y)
            except (tk.TclError, KeyError):
                under = None
            if under is None or not (under == outer or str(under).startswith(str(outer) + ".")):
                go(0.0)

        for w in widgets:
            w.bind("<Enter>", lambda e: go(1.0), add="+")
            w.bind("<Leave>", leave, add="+")
            if w not in skip:
                w.config(cursor="hand2")
                w.bind("<Button-1>", lambda e: action())

    def delete(self, info):
        """Ask first, then remove the project file. The images are never touched."""
        if not messagebox.askyesno(
                "Delete project?",
                f"Do you really want me to delete “{info['name']}”?\n\n"
                "Only the project file goes away. Your images stay safe, I promise!",
                icon="warning", parent=self.app, yes="Delete it", no="Keep it"):
            return
        try:
            os.remove(info["path"])
        except OSError as ex:
            messagebox.showerror("Oh no!", f"I couldn't delete that project:\n{ex}")
            self.refresh()
            return
        self.app.forget_recent(info["path"])
        self.refresh()
        self.app.toasts.show("deleted", name=info["name"])

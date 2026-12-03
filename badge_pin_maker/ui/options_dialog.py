"""The Options page: every setting of the app in one place.

It is opened from the Options button on the start screen and in the editor. It holds the
display mode (full screen or windowed), the light and dark themes, the tutorial and the
projects folder, and a button that puts everything back to its default.
"""

import tkinter as tk
from tkinter import ttk

from . import mascot, smooth, theme as T
from .dialogs import messagebox
from ..system_actions import reveal_folder
from .buttons import Btn
from .screens import Screen
from .widgets import MascotTile, Segmented, ThemeTile


class OptionsDialog(Screen):
    """The Options page. Changes apply straight away, so the only buttons are Restore defaults
    and Return (which goes back to the start screen or the project, whichever it came from).
    """
    def __init__(self, app):
        """Build the page over the app's window."""
        super().__init__(app)
        self.app = app
        self._build()
        self.bind("<Return>", lambda e: self.back())
        self.focus_set()

    def _build(self):
        """Fill the window with the current theme's colours. It is called again after a theme
        change, so the window itself changes colour too.

        Layout: a header with the logo, then two columns: Display and Projects folder on the
        left, the Themes on the right, and a footer bar with Restore defaults and Return.
        """
        keep = getattr(self, "_cover_cv", None)             # the loading cover stays
        self._mascot_role = self._tour_note = None          # the old labels are about to go
        for child in self.winfo_children():
            if child is not keep:
                child.destroy()
        self.configure(bg=T.BG)
        app = self.app
        fam = app.base_font[0]
        self._mode_imgs = []                                   # keep the icons alive

        # ---- header: the mascot on a soft plate, a big title and a friendly line
        head = tk.Frame(self, bg=T.BG)
        head.pack(fill="x", padx=30, pady=(16, 12))
        Btn(head, "Return", self.back, kind="ghost", bg=T.BG, icon="back").pack(side="left", padx=(0, 18))
        self._logo = smooth.hero_logo(68, T._mix(T.BG, T.TEAL, 0.16), T.BG)
        self._logo_lbl = tk.Label(head, image=self._logo, bg=T.BG, bd=0)
        self._logo_lbl.pack(side="left", padx=(0, 16))
        titles = tk.Frame(head, bg=T.BG)
        titles.pack(side="left")
        tk.Label(titles, text="Options", bg=T.BG, fg=T.PETROL,
                 font=("Georgia", 22, "bold")).pack(anchor="w")
        ttk.Label(titles, text="Make the app feel like yours. Changes apply right away.",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 0))
        tk.Frame(self, bg=T.BORDER, height=1).pack(fill="x")

        body = tk.Frame(self, bg=T.BG)
        body.pack(fill="both", expand=True, padx=30, pady=(14, 14))
        left = tk.Frame(body, bg=T.BG)
        left.pack(side="left", fill="y", anchor="n")
        tk.Frame(left, bg=T.BG, width=330, height=1).pack()          # the column's width
        right = tk.Frame(body, bg=T.BG)
        right.pack(side="left", fill="both", expand=True, padx=(18, 0), anchor="n")

        # ---- left: the mascot
        f = self._card(left, "face", "Mascot", pady=(0, 14))
        row = tk.Frame(f, bg=T.CARD)
        row.pack(anchor="w")
        self._mascot_tiles = {}
        for i, (mid, (name, _note)) in enumerate(mascot.INFO.items()):
            tile = MascotTile(row, mid, name, mid == mascot.current,
                              lambda m=mid: self._mascot_picked(m), fam)
            tile.pack(side="left", padx=(0, 8) if i < 2 else 0)
            self._mascot_tiles[mid] = tile
        self._mascot_role = tk.Label(f, bg=T.CARD, fg=T.TEAL, anchor="w",
                                     font=(fam, 11, "bold"))
        self._mascot_role.pack(anchor="w", pady=(12, 0))
        self._mascot_note = tk.Label(f, bg=T.CARD, fg=T.MUTED, anchor="w", justify="left",
                                     font=(fam, 9), wraplength=300)
        self._mascot_note.pack(anchor="w", pady=(2, 0))
        self._mascot_text()

        # ---- left: display
        f = self._card(left, "monitor", "Display", pady=(0, 14))
        self._setting(f, "Window", "Press F11 at any time to switch.")
        Segmented(f, app.v_window, [("fullscreen", "Full screen"), ("windowed", "Windowed")],
                  command=self._mode_changed).pack(fill="x", pady=(8, 0))

        # ---- left: the tutorial
        f = self._card(left, "play", "Tutorial", pady=(0, 0))
        self._tour_note = ttk.Label(f, style="Muted.TLabel", justify="left", wraplength=300)
        self._tour_note.pack(anchor="w")
        self._mascot_text()
        ttk.Button(f, text="Watch the tutorial again", style="Ghost.TButton",
                   command=self._replay).pack(fill="x", pady=(12, 0))

        # ---- right: themes, a light column and a dark column of preview tiles
        f = self._card(right, "palette", "Themes", pady=(0, 0))
        ttk.Label(f, text="Pick a theme to use it. A light theme gives the light look, a dark "
                          "one the dark look.", style="Muted.TLabel", justify="left",
                  wraplength=700).pack(anchor="w", pady=(0, 12))
        cols = tk.Frame(f, bg=T.CARD)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1, uniform="themes")
        cols.columnconfigure(1, weight=1, uniform="themes")
        for c, (mode, label) in enumerate((("light", "LIGHT"), ("dark", "DARK"))):
            col = tk.Frame(cols, bg=T.CARD)
            col.grid(row=0, column=c, sticky="new", padx=(0, 18) if c == 0 else 0)
            hd = tk.Frame(col, bg=T.CARD)
            hd.pack(fill="x", pady=(0, 8))
            img = smooth.mode_icon(mode, T.ORCHID if mode == "light" else T.TEAL, T.CARD)
            self._mode_imgs.append(img)
            tk.Label(hd, image=img, bg=T.CARD, bd=0).pack(side="left")
            ttk.Label(hd, text=label, style="Section.TLabel").pack(side="left", padx=(6, 0))
            tk.Frame(hd, bg=T.BORDER, height=1).pack(side="left", fill="x", expand=True,
                                                     padx=(10, 0))
            for theme_id in T.THEME_ORDER[mode]:
                title, note = T.THEME_INFO[theme_id]
                # the tile that is in use right now gets the tick
                in_use = theme_id == app.current_theme()
                tile = ThemeTile(col, T.THEMES[theme_id], title, note, in_use,
                                 lambda t=theme_id: self._theme_picked(t), fam, bg=T.CARD)
                tile.pack(fill="x", pady=(0, 5))

        # ---- right: projects folder, under the themes
        f = self._card(right, "folder", "Your files", pady=(12, 0))
        self.folder_lbl = self._folder_row(
            f, "Projects", "Your saved projects", app.canvases_dir(), change=self._change_folder)
        tk.Frame(f, bg=T.BORDER, height=1).pack(fill="x", pady=8)
        self.pdf_lbl = self._folder_row(
            f, "PDFs", "Sheets you export for printing", app._dir("export_dir"),
            change=self._change_pdf_folder)

        # ---- footer bar
        tk.Frame(self, bg=T.BORDER, height=1).pack(fill="x")
        foot = tk.Frame(self, bg=T.CARD)
        foot.pack(fill="x")
        inner = tk.Frame(foot, bg=T.CARD)
        inner.pack(fill="x", padx=30, pady=10)
        ttk.Button(inner, text="Return", style="Accent.TButton",
                   command=self.back).pack(side="right")
        ttk.Button(inner, text="Restore defaults", style="Soft.TButton",
                   command=self._restore).pack(side="left")

    def _replay(self):
        """Go back to the page below and let the mascot give the tour again."""
        self.back()
        self.app.replay_guide()

    def _mascot_picked(self, mid):
        """A mascot card was clicked: switch to it (the card hops to say hello). This window is
        updated and painted first; only then does the app rebuild its own screens, which takes a
        moment and would otherwise keep the old text on screen.
        """
        if mid != mascot.current:
            # wipe the old words first so the two never show together, paint, then write the new
            for lbl in (self._mascot_role, self._mascot_note, self._tour_note):
                if lbl is not None:
                    lbl.config(text="")
            self.update_idletasks()
            mascot.set_current(mid)
            self._logo = smooth.hero_logo(68, T._mix(T.BG, T.TEAL, 0.16), T.BG)
            self._logo_lbl.config(image=self._logo)
            for m, tile in self._mascot_tiles.items():
                tile.set_selected(m == mid)
            self._mascot_text()
            self.update_idletasks()                   # show it now
            # the app's own screens change a moment later, once all of this is on screen
            self.after(80, lambda: self.app.choose_mascot(mid))
        self._mascot_tiles[mid].hop()

    def _mascot_text(self):
        """Show the picked mascot's name and cute line, and its name in the tutorial card."""
        mid = mascot.current
        name, note = mascot.INFO[mid]
        if getattr(self, "_mascot_role", None) is not None:
            self._mascot_role.config(text=name)
            self._mascot_note.config(text=note)
        if getattr(self, "_tour_note", None) is not None:
            self._tour_note.config(text=f"Want a hand? {name} shows you around "
                                        "the start screen and the editor.")

    def _setting(self, parent, title, note, wrap=300, side=None):
        """A setting's name in bold with a muted explanation under it (inside a card)."""
        box = tk.Frame(parent, bg=T.CARD)
        box.pack(anchor="w", **({"side": side} if side else {}))
        tk.Label(box, text=title, bg=T.CARD, fg=T.TEXT,
                 font=(self.app.base_font[0], 10, "bold")).pack(anchor="w")
        ttk.Label(box, text=note, style="Muted.TLabel", justify="left",
                  wraplength=wrap).pack(anchor="w", pady=(2, 0))

    def _mode_changed(self):
        """Full screen / Windowed was picked (the app shows its own loading screen)."""
        self.app.set_fullscreen(self.v_mode_full())

    def v_mode_full(self):
        """True if the Window switch is on "Full screen"."""
        return self.app.v_window.get() == "fullscreen"

    def _theme_picked(self, theme_id):
        """A theme tile was clicked: use that theme (the app covers itself while it changes)."""
        if theme_id == self.app.current_theme():
            return
        self.app.choose_theme(theme_id, done=self._rebuild)

    def _rebuild(self):
        """Redraw this page in the new theme (unless it was closed meanwhile)."""
        if not self.winfo_exists():
            return
        self._build()
        self.lift()

    def _restore(self):
        """Ask first, then put every option back to its default."""
        if not messagebox.askyesno(
                "Restore defaults",
                "Put every option back to its default?\n\nThis resets the window mode, "
                "the theme and the projects folder. Your projects are not touched.",
                parent=self.app, yes="Restore", no="Keep my options"):
            return
        self.app.restore_defaults(done=self._rebuild)

    def _card(self, parent, icon, title, pady=(0, 10), grow=False):
        """A bordered card whose heading has a small line icon. Returns the inside frame."""
        outer = tk.Frame(parent, bg=T.BORDER)
        outer.pack(fill="both" if grow else "x", expand=grow, pady=pady)
        inner = tk.Frame(outer, bg=T.CARD, padx=18, pady=13)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        head = tk.Frame(inner, bg=T.CARD)
        head.pack(fill="x", pady=(0, 8))
        img = smooth.nav_icon(icon, T.TEAL, T.CARD, 20)
        self._mode_imgs.append(img)
        tk.Label(head, image=img, bg=T.CARD, bd=0).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=T.CARD, fg=T.TEXT,
                 font=(self.app.base_font[0], 11, "bold")).pack(side="left")
        return inner

    def _folder_row(self, parent, title, note, path, change):
        """A folder on one line: its name and note, the path in a field, then Open and Change
        buttons. Returns the label that shows the path.
        """
        fam = self.app.base_font[0]
        box = tk.Frame(parent, bg=T.CARD)
        box.pack(fill="x")
        names = tk.Frame(box, bg=T.CARD, width=200)
        names.pack(side="left")
        names.pack_propagate(False)
        names.configure(height=40)
        tk.Label(names, text=title, bg=T.CARD, fg=T.TEXT, font=(fam, 10, "bold")).pack(anchor="w")
        tk.Label(names, text=note, bg=T.CARD, fg=T.MUTED, font=(fam, 9)).pack(anchor="w")
        ttk.Button(box, text="Change…", style="Ghost.TButton",
                   command=change).pack(side="right", padx=(8, 0))
        ttk.Button(box, text="Open", style="Ghost.TButton",
                   command=lambda: reveal_folder(lbl._full)).pack(side="right", padx=(8, 0))
        edge = tk.Frame(box, bg=T.BORDER)
        edge.pack(side="left", fill="x", expand=True, padx=(0, 0))
        lbl = tk.Label(edge, bg=T.FIELD, fg=T.TEXT, font=(fam, 9), anchor="w",
                       padx=10, pady=8)
        lbl.pack(fill="x", padx=1, pady=1)
        self._set_path(lbl, path)
        return lbl

    @staticmethod
    def _set_path(lbl, path):
        """Show a folder path in its field, shortened in the middle if it is long."""
        lbl._full = path
        lbl.config(text=path if len(path) <= 60 else path[:24] + "…" + path[-34:])

    def _change_folder(self):
        """Pick another projects folder."""
        if self.app.choose_canvases_folder(parent=self.app):
            self._set_path(self.folder_lbl, self.app.canvases_dir())

    def _change_pdf_folder(self):
        """Pick another folder for exported PDFs."""
        if self.app.choose_pdf_folder(parent=self.app):
            self._set_path(self.pdf_lbl, self.app._dir("export_dir"))

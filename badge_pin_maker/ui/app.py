"""Ozzie's Pin Studio: the main window, where everything comes together.

How the app is used
  1. Pick a paper size and a pin size; the sheet is laid out automatically.
  2. Click a circle (or drop image files onto the sheet) to add images, then
     position / zoom / rotate each image under the pin shape.
  3. Export a PDF or print directly. Empty circles print blank.
  4. Projects are saved as .pinproj files in your projects folder, so you can
     reopen and edit them later.

Shortcuts:  Ctrl+N new   Ctrl+O browse   Ctrl+S save   Ctrl+Shift+S save as
            Ctrl+H back to menu   Ctrl+E export PDF   Ctrl+P print
            Ctrl+Z undo   Ctrl+Y redo
            Delete  clear the circle under the mouse
(On macOS use Cmd instead of Ctrl.)

How this file is organised
  BadgeApp is one class, written in sections: start-up and screens, building the editor,
  settings and status bar, undo, slots (clicks, popup, adding images), drawing the sheet,
  projects (save / load) and finally export / print. The maths lives in layout.py and
  imaging.py; the other windows live in their own files next to this one.
"""

import functools
import glob
import json
from concurrent.futures import ThreadPoolExecutor
import math
import os
import re
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from ..constants import (BADGE_GAP, EXPORT_DPI, IMG_EXTS, LOW_PPI, MOD, MOD_LABEL,
                         PAGE_MARGIN, PAPER_SIZES, CANVAS_EXT, cut_dims,
                         DEFAULT_PAPER, paper_from_saved, pin_from_saved, paper_short,
                         default_pin, sizes_for)
from .. import filters as filters_mod
from .. import ring as ring_mod
from ..imaging import Art, load_source, render_art
from ..shapes import DEFAULT_SHAPE, ICON_RATIO, ONE_SIZE, SHAPES, canvas_points, contains, mask
from ..layout import compute_layout, fill_order, first_free
from ..pdf_export import build_pdf_pages
from ..canvas_files import read_canvas_info
from ..settings import (RECOVERY_PATH, default_canvases_dir, default_pdf_dir, load_settings,
                        save_settings, tidy_candidates, tidy_legacy)
from ..system_actions import print_pdf, reveal_folder
from ..version import ART_CREDIT, version_text
from . import mascot, smooth, theme as T
from .crop_dialog import CropDialog
from .buttons import Btn
from .preview_dialog import PreviewDialog
from .preview_setup import PreviewSetup
from .dialogs import AboutDialog, messagebox, set_titlebar, set_window_icon
from .dnd import DND_FILES, RootBase
from .home_screen import HomeScreen
from .cover import FULLSCREEN_MESSAGES, WINDOWED_MESSAGES, ThemeCover
from .options_dialog import OptionsDialog
from .page_strip import PageStrip
from .screens import Screen
from .help_screen import HelpScreen
from .toast import Toasts
from .tour import EDITOR_STEPS, HOME_STEPS, Tour
from .size_guide import SizeGuide
from .widgets import (Dropdown, InfoButton, FlatSlider, IconButton, PillButton, RoundCard, StatTile, Toggle,
                      make_card, round_rect)


AUTOSAVE_MS = 10000     # unsaved work is copied to the recovery file this often
RECENT_MAX = 20         # how many recently opened projects are remembered


def not_while_busy(fn):
    """Ignore the call while a picture or project is still loading, so a second click can't
    start a second job in the middle of the first.
    """
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if self._busy:
            self.bell()
            return None
        return fn(self, *args, **kwargs)
    return wrapper


class BadgeApp(RootBase):
    """The main window. It owns the project state (image placements, undo history, settings)
    and switches between the start screen and the editor.
    """
    def __init__(self):
        """Load the saved settings, set up the theme and the variables, build both screens and
        show the start screen.
        """
        super().__init__()
        # ---- start-up: saved settings, window ----
        self.settings = load_settings()
        self._loading = True
        self.screen = "home"

        self.title("Ozzie's Pin Studio")
        mascot.set_current(self.settings.get("mascot", mascot.DEFAULT))
        set_window_icon(self, everywhere=True)
        geo = self.settings.get("size")
        if not (isinstance(geo, str) and re.fullmatch(r"\d{3,4}x\d{3,4}", geo)):
            geo = "1220x820"
        self.geometry(geo)
        self.minsize(1020, 720)
        s = self.settings
        # Full screen is the default. The windowed size is remembered separately so it can be
        # restored when leaving full screen.
        self._windowed_size = geo
        self._is_full = False
        self.v_window = tk.StringVar(
            value="windowed" if s.get("fullscreen") is False else "fullscreen")

        # ---- theme and fonts (the theme must be applied before the styles are set up) ----
        # One light and one dark theme are chosen; the dark-mode switch picks which is shown.
        # (Older settings files only said "light" or "dark", which gives the default themes.)
        self.light_theme = T.resolve(s.get("light_theme"), "light")
        self.dark_theme = T.resolve(s.get("dark_theme"), "dark")
        self.v_dark = tk.BooleanVar(value=(T.mode_of(s.get("theme")) == "dark"))
        T.apply_theme(self.current_theme())        # must come before setup_style
        self.base_font = T.setup_style(self)
        self.configure(bg=T.BG)          # the window itself: never the system's light grey
        self.editor = tk.Frame(self, bg=T.BG)

        # ---- the project in memory ----
        self.slots = {}          # slot index -> Art (of the open page)
        self.pages = []          # every page of the project; see _page_dict
        self.page_i = 0          # the open page
        self.layout = None
        self.geo = None          # (scale, ox, oy, params)
        self.hover = None
        self.selected = None
        self.select_mode = False       # ticking pins (to delete several at once)
        self.checked = set()           # the ticked slots
        self._clip = None              # the pin copied with Ctrl+C
        self.popup = None
        self.tour = None               # the guided tour that is running, if any
        self._morph = None             # the running theme change, if any
        self._mode_cover = None        # the loading screen of a full screen / windowed change
        self._cfg_t = 0.0              # when the window last changed size
        self.bind("<Configure>", self._note_resize, add="+")
        self._theme_again, self._theme_done = False, []
        self._image_cache = {}
        self._pil_cache = {}           # the same pictures as PIL images (for the fade-out)
        self._zoom, self._pan, self._fit = 1.0, (0.0, 0.0), 1.0   # sheet zoom and pan (pixels)
        self._space, self._space_job, self._panning = False, None, None
        self._hud_t0, self._hud_job = -1e9, None     # the zoom HUD's start time and timer
        self._pill_box = None          # where the "zoom %" pill sits, for clicks
        self._held, self._held_job = {}, None   # shortcuts whose keys are still down
        self._hide = set()             # circles whose picture is mid-glide (not drawn)
        self._anim_id, self._anim_refs, self._view_job = 0, [], None
        self._after = None
        self._status_after = None
        self._undo, self._redo = [], []
        self.canvas_path = None
        self.dirty = False
        self._busy = 0                 # > 0 while a background job is running
        self._press = None             # (circle, x, y) where the mouse went down on the sheet
        self._dragging = False         # a pin is being dragged
        self._drag_src = self._drop = self._grab = self._last_xy = self._ghost = None
        self._autosave_job = None
        self.toasts = Toasts(self)

        # ---- the settings boxes, restored from last time ----
        paper, old_dims = paper_from_saved(s.get("paper", DEFAULT_PAPER))
        if old_dims:                       # a paper that has left the list becomes "Custom"
            s["pw"], s["ph"] = f"{old_dims[0]:g}", f"{old_dims[1]:g}"
        shape = s.get("shape") if s.get("shape") in SHAPES else DEFAULT_SHAPE
        pin = pin_from_saved(s.get("pin", default_pin(shape)), shape)
        self.v_paper = tk.StringVar(value=paper)
        self.v_pw = tk.StringVar(value=str(s.get("pw", "210")))
        self.v_ph = tk.StringVar(value=str(s.get("ph", "297")))
        self.v_shape = tk.StringVar(value=shape)
        self.v_pin = tk.StringVar(value=pin)
        self.v_d = tk.StringVar(value=str(s.get("d", "32")))       # finished width (or diameter)
        self.v_h = tk.StringVar(value=str(s.get("h", s.get("d", "32"))))   # finished height
        self.v_guides = tk.BooleanVar(value=bool(s.get("guides", True)))

        # ---- build the screens and connect the events ----
        self.pages = [self._page_dict("Page 1")]
        self._build_ui()
        self.home = HomeScreen(self)
        self._bind_shortcuts()
        for v in (self.v_paper, self.v_pw, self.v_ph, self.v_shape, self.v_pin, self.v_d,
                  self.v_h, self.v_guides):
            v.trace_add("write", self._on_setting)
        self.v_paper.trace_add("write", lambda *_: self._paper_changed())
        self.v_shape.trace_add("write", lambda *_: self._shape_changed())
        self.v_pin.trace_add("write", lambda *_: self._pin_changed())
        self._paper_changed()
        self._shape_changed(keep=True)
        self._pin_changed()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._loading = False
        self.set_status()
        self._show("home")
        self.after_idle(lambda: set_titlebar(self))
        if self.v_window.get() == "fullscreen":
            self.set_fullscreen(True, save=False)
        self._autosave_job = self.after(AUTOSAVE_MS, self._autosave_tick)
        self.after(300, lambda: ThemeCover.warm(self))      # so the first cover can't flash
        self.after(600, self._offer_recovery)
        self.after(900, self._offer_tidy)

    # ---- shortcuts (no menu bar; the buttons cover everything) -------------
    def _bind_shortcuts(self):
        """Keyboard shortcuts. The Command key is used on macOS, Control elsewhere. Some work
        on the start screen too, the rest only in the editor.
        """
        def handler(fn, home_ok=False, repeat=False):
            """Wrap a shortcut. Holding the keys down makes the system repeat the key press;
            only the first press does anything (zooming is the exception: holding it zooms on).
            """
            def run(e):
                if not repeat and not self._fresh_press(fn.__name__, e):
                    return "break"
                if self._busy:
                    return "break"
                if getattr(self, "_screen", None) is not None:
                    return "break"            # a full page (Options, Preview...) is open
                if home_ok or self.screen == "editor":
                    fn()
                return "break"
            return run
        table = [("n", self.new_canvas, True), ("o", self.open_canvas, True),
                 ("s", self.save_canvas, False), ("Shift-S", self.save_canvas_as, False),
                 ("e", self.export_pdf, False), ("p", self.print_now, False),
                 ("z", self.undo, False), ("y", self.redo, False),
                 ("Shift-Z", self.redo, False), ("h", self.go_home, False),
                 ("c", self.copy_pin, False), ("v", self.paste_pin, False),
                 ("d", self.duplicate_pin, False), ("a", self.select_all_pins, False)]
        for key, fn, home_ok in table:
            self.bind(f"<{MOD}-{key}>", handler(fn, home_ok))
            if len(key) == 1:
                self.bind(f"<{MOD}-{key.upper()}>", handler(fn, home_ok))
        for keys, fn in ((("plus", "equal", "KP_Add"), lambda: self.zoom_by(1.25)),
                         (("minus", "KP_Subtract"), lambda: self.zoom_by(0.8)),
                         (("0", "KP_0"), self.reset_view)):
            for k in keys:
                self.bind(f"<{MOD}-{k}>", handler(fn, repeat=fn != self.reset_view))
        self.bind("<Delete>", lambda e: self._fresh_press("delete", e) and self.delete_selected(e))
        self.bind("<Escape>", self._on_escape)
        for key, fn in (("<Return>", self.edit_pin_key), ("<p>", self.preview_pin_key),
                        ("<F1>", self.open_help)):
            self.bind(key, lambda e, fn=fn: self._plain_key(fn))
        self.bind("<F11>", lambda e: self._fresh_press("fullscreen", e) and self.toggle_fullscreen())
        self.bind("<KeyRelease>", self._key_released, add="+")

    HELD_EXPIRY = 0.9      # seconds without a repeat before a key counts as pressed anew

    def _fresh_press(self, name, e):
        """True for the first press of a shortcut, False for the repeats that come while the
        keys are held down. Every repeat resets the clock; letting go (or 0.9 s without a
        repeat, in case the release went to another window) makes the next press count again.
        """
        now = time.time()
        held = self._held.get(name)
        if self._held_job is not None and held:        # a repeat: cancel the pending release
            self.after_cancel(self._held_job)
            self._held_job = None
        if held and now - held[1] < self.HELD_EXPIRY:
            self._held[name] = (held[0], now)
            return False
        self._held[name] = (str(e.keysym).lower(), now)
        return True

    def _key_released(self, e):
        """A key came up: if it belongs to a held shortcut, forget the shortcut shortly (the
        short wait skips the fake release / press pairs some systems send while repeating).
        """
        ks = str(e.keysym).lower()
        mods = ("control_l", "control_r", "meta_l", "meta_r", "super_l", "super_r", "command",
                "shift_l", "shift_r")
        if self._held and (ks in mods or any(ks == v[0] for v in self._held.values())):
            if self._held_job is not None:
                self.after_cancel(self._held_job)
            self._held_job = self.after(90, self._forget_held)

    def _forget_held(self):
        """No shortcut is being held any more."""
        self._held_job = None
        self._held.clear()

    def _on_escape(self, _e=None):
        """Esc cancels a drag, closes the click popup, or (with nothing open) leaves full
        screen.
        """
        if self._dragging:
            self._cancel_drag()
        elif self.select_mode:
            self.toggle_select_mode()
        elif self.popup is not None:
            self.close_popup()
        elif self._is_full:
            self.set_fullscreen(False)

    # ---- window mode / options ---------------------------------------------
    def set_fullscreen(self, full, save=True, cover=True):
        """Switch between full screen and a normal window (and remember the choice). While the
        window changes size a loading screen with a fitting message covers it.
        """
        full = bool(full)
        shield = None
        if (cover and full != self._is_full and not self._morph and not self._mode_cover
                and self.winfo_viewable() and self.state() != "iconic"):
            shield = self._mode_cover = ThemeCover(
                self, T.THEME_NAME, messages=FULLSCREEN_MESSAGES if full else WINDOWED_MESSAGES)
            self.after(60, lambda: self._set_fullscreen(full, save, shield))
            return
        self._set_fullscreen(full, save, None)

    def _set_fullscreen(self, full, save, shield):
        """The real switch (see set_fullscreen); ``shield`` is the loading screen, if any."""
        if full and not self._is_full and self.winfo_ismapped():
            self._windowed_size = f"{self.winfo_width()}x{self.winfo_height()}"
        was_full, self._is_full = self._is_full, full
        self.attributes("-fullscreen", full)
        if was_full and not full:
            # give the window manager a moment, then bring back the old window size
            self.after(120, lambda: self.geometry(self._windowed_size))
        self.v_window.set("fullscreen" if full else "windowed")
        if save:
            self.settings["fullscreen"] = full
            save_settings(self.settings)
        self._titlebar_dark = None               # Windows drops the title bar colour on the way
        self.after_idle(lambda: set_titlebar(self))
        if not full:
            # the frame comes back in the system colours: repaint it while the cover is still up
            for ms in (0, 60, 200, 450, 700):
                self.after(ms, lambda: set_titlebar(self, force=True))
        if shield:
            shield.lift()
            self._settled(lambda: shield.close(self._mode_cover_done), quiet=0.14)

    def _note_resize(self, e):
        """Remember when the window last changed size (see _settled)."""
        if e.widget is self:
            self._cfg_t = time.monotonic()

    def _settled(self, then, quiet=0.12, limit=2.0):
        """Call ``then`` once the window has stopped changing size and nothing is waiting to be
        redrawn (or after ``limit`` seconds whatever happens). Used to take a loading screen
        away only when what is underneath is really ready.
        """
        started = time.monotonic()
        self._cfg_t = max(self._cfg_t, started)

        def check():
            now = time.monotonic()
            calm = now - self._cfg_t >= quiet and self._after is None \
                and self._view_job is None
            if calm or now - started >= limit:
                self._ready_view()
                then()
            else:
                self.after(25, check)
        self.after(25, check)

    def _ready_view(self):
        """Make sure the screen that shows is drawn at its final size, right now."""
        try:
            self.update_idletasks()
            if self.screen == "editor" and self.cv.winfo_width() > 1:
                self.redraw()
            self.update_idletasks()
        except tk.TclError:
            pass

    def _mode_cover_done(self):
        """The loading screen for a window-mode change is gone."""
        self._mode_cover = None

    def toggle_fullscreen(self):
        """F11: flip between full screen and windowed."""
        self.set_fullscreen(not self._is_full)

    @not_while_busy
    def open_options(self):
        """Show the Options page (display mode, themes, projects folder) over whatever is open.
        Its Return button goes back to the start screen or the project.
        """
        self.close_popup()
        Screen.open(self, OptionsDialog)

    def open_size_guide(self):
        """Ozzie's pop-up sheet about finished pin sizes and the paper circles."""
        self.close_popup()
        self.wait_window(SizeGuide(self, self.v_shape.get(), self.v_pin.get()))

    def open_about(self):
        """The About box: the version (and build date) and who drew Ozzie."""
        self.close_popup()
        self.wait_window(AboutDialog(self, "Ozzie's Pin Studio", version_text(),
                                     f"Art by {ART_CREDIT}"))

    def choose_canvases_folder(self, parent=None):
        """Let the user pick a different projects folder. Returns True if one was chosen."""
        d = filedialog.askdirectory(title="Choose projects folder",
                                    initialdir=self.canvases_dir(), parent=parent or self)
        if not d:
            return False
        self.set_canvases_dir(d)
        if self.screen == "home":
            self.home.refresh()
        self.toasts.show("folder", name=os.path.basename(d.rstrip("/\\")) or d)
        return True

    def choose_pdf_folder(self, parent=None):
        """Let the user pick a different folder for exported PDFs. True if one was chosen."""
        d = filedialog.askdirectory(title="Choose PDFs folder", initialdir=self._dir("export_dir"),
                                    parent=parent or self)
        if not d:
            return False
        self.settings["export_dir"] = d
        save_settings(self.settings)
        self.toasts.show("folder", name=os.path.basename(d.rstrip("/\\")) or d)
        return True

    # ---- screens / theme / projects folder ---------------------------------
    def _show(self, name):
        """Switch between the "home" and "editor" screens."""
        if self.tour:
            self.tour.close(mark=False)          # a tour belongs to one screen
        self.screen = name
        self.home.pack_forget()
        self.editor.pack_forget()
        if name == "home":
            self.title("Ozzie's Pin Studio")
            self.home.new_tagline()
            self.home.refresh()
            self.home.pack(fill="both", expand=True)
        else:
            self._update_title()
            self.editor.pack(fill="both", expand=True)
            self.schedule_redraw()
            self.set_status()
        self.toasts.raise_all()
        self.maybe_tour(name)

    # ---- the guided tour ---------------------------------------------------
    def tour_seen(self, name):
        """True if the tour for this screen ("home" or "editor") has been shown before."""
        return name in self.settings.get("tour_seen", [])

    def tour_finished(self, name, never=False):
        """Remember that a tour was seen; ``never`` also switches tips off for good."""
        seen = [n for n in self.settings.get("tour_seen", []) if isinstance(n, str)]
        if name not in seen:
            seen.append(name)
        self.settings["tour_seen"] = seen
        if never:
            self.settings["tour_on"] = False
        save_settings(self.settings)

    def tour_on(self):
        """True unless the person asked not to see tips any more."""
        return bool(self.settings.get("tour_on", True))

    def start_tour(self, name=None):
        """Run the tour for a screen now, whatever the settings say."""
        name = name or self.screen
        if self.tour:
            self.tour.close(mark=False)
        self.close_popup()
        self.update_idletasks()
        self.tour = Tour(self, name, HOME_STEPS if name == "home" else EDITOR_STEPS)

    def maybe_tour(self, name):
        """After a screen appears for the first time, offer its tour (a moment later, when the
        screen has settled).
        """
        if os.environ.get("OZZIE_NO_TOUR") or not self.tour_on() or self.tour_seen(name):
            return
        self.after(700, lambda: self._tour_due(name))

    def _tour_due(self, name, tries=6):
        """Start the tour if nothing else is in the way (a question box, say). If something
        is, look again in a moment.
        """
        try:
            if self.screen != name or self.tour or not self.tour_on() or self.tour_seen(name):
                return
            if self.grab_current() is not None or self._busy or self.popup:
                if tries > 0:
                    self.after(1500, lambda: self._tour_due(name, tries - 1))
                return
        except tk.TclError:
            return
        self.start_tour(name)

    def replay_guide(self):
        """Options > "Watch the tutorial again": tips on, every tour unseen, and the tour for the
        screen you are on starts (the other one comes when you get there).
        """
        self.settings["tour_on"] = True
        self.settings["tour_seen"] = []
        save_settings(self.settings)
        self.after(250, lambda: self._tour_due(self.screen))

    @not_while_busy
    def go_home(self):
        """Back to the start screen (asking first if there are unsaved changes)."""
        if self.screen == "home" or not self._confirm_discard():
            return
        self.close_popup()
        self._reset_pages()
        self.canvas_path = None
        self.dirty = False
        self._clear_recovery()
        self._show("home")

    def current_theme(self):
        """The id of the theme in use: the chosen dark theme in dark mode, else the light one.
        """
        return self.dark_theme if self.v_dark.get() else self.light_theme

    def choose_theme(self, theme_id, done=None):
        """A theme was picked in the Options window. It becomes the light or the dark theme
        (depending on what kind it is) and is shown straight away. ``done`` is called once
        the change is complete.
        """
        mode = T.THEMES[theme_id]["MODE"]
        if mode == "dark":
            self.dark_theme = theme_id
        else:
            self.light_theme = theme_id
        self.v_dark.set(mode == "dark")
        self._apply_theme(done)

    def _apply_theme(self, done=None):
        """Change to the current theme: remember it, cover the window with a loading screen, then
        apply the theme and rebuild the screens underneath. A change that is asked for
        while another is still running runs right after it. ``done`` is called at the end.
        """
        if done:
            self._theme_done.append(done)
        if self._morph:
            self._theme_again = True
            return
        name = self.current_theme()
        self.settings.update(theme=name, light_theme=self.light_theme,
                             dark_theme=self.dark_theme)
        save_settings(self.settings)
        old = T.THEME_NAME
        instant = (old == name or os.environ.get("OZZIE_NO_MORPH") or self.state() == "iconic"
                   or not self.winfo_viewable())
        if instant:
            self._theme_switch(name)
        else:
            self._morph = ThemeCover(self, name)
            self.after(60, lambda: self._theme_switch(name))

    def _theme_switch(self, name):
        """The cover is up (or the change is instant): use the exact theme."""
        T.apply_theme(name)
        self.base_font = T.setup_style(self)
        self.configure(bg=T.BG)          # the window itself: never the system's light grey
        self.after_idle(self._theme_rebuilt)     # not inside the click that started it

    def _theme_rebuilt(self):
        """Rebuild the screens in the new colours, tell whoever asked, and run a change that
        was asked for in the meantime.
        """
        self._rebuild_ui()
        callbacks, self._theme_done = self._theme_done, []
        for callback in callbacks:
            callback()
        cover = self._morph
        if cover:
            cover.lift()
            self._settled(lambda: cover.close(self._theme_finished), quiet=0.05)
        else:
            self._theme_finished()

    def _theme_finished(self):
        """The new theme is on screen. Run a change that was asked for in the meantime."""
        self._morph = None
        if self._theme_again:
            self._theme_again = False
            if T.THEME_NAME != self.current_theme():
                self._apply_theme()

    def choose_mascot(self, mid):
        """Ozzie, Mr Ozzie or Ms Ozzie was picked: remember it and show it as the logo, in the
        notes and as the window icon.
        """
        mascot.set_current(mid)
        self.settings["mascot"] = mascot.current
        save_settings(self.settings)
        self.toasts.reset()                      # the notes hold the old picture
        set_window_icon(self, everywhere=True)
        self.after_idle(self._rebuild_ui)

    def restore_defaults(self, done=None):
        """Put every option back to its default: full screen, the Oat Milk theme (with the
        default dark theme for dark mode) and the standard projects folder.
        """
        self.light_theme, self.dark_theme = T.DEFAULT_LIGHT, T.DEFAULT_DARK
        self.v_dark.set(False)
        for key in ("canvases_dir", "projects_dir", "export_dir", "sort", "animations", "mascot"):
            self.settings.pop(key, None)             # ("animations" is an old setting)
        mascot.set_current(mascot.DEFAULT)
        set_window_icon(self, everywhere=True)
        self.set_fullscreen(True, cover=False)
        self._apply_theme(done)
        self.after_idle(lambda: self.toasts.show("defaults"))

    def _rebuild_ui(self):
        """Throw the old widgets away and build them again, so every widget picks up the new
        colours.
        """
        showing = self.screen
        self.close_popup()
        self.toasts.reset()                      # the old notes have the old colours
        old_home, old_editor = self.home, self.editor
        # Build the new screens underneath the old ones and let them lay out and draw there, so
        # the swap is one step: nothing blank, resized or half-drawn is ever seen.
        self.editor = tk.Frame(self, bg=T.BG)
        self._build_ui()
        self._paper_changed()
        self._pin_changed()
        self.home = HomeScreen(self)
        new = self.editor if showing == "editor" else self.home
        if self.winfo_viewable():
            new.place(x=0, y=0, relwidth=1, relheight=1)
            new.lower()
            self.update_idletasks()
            if showing == "editor":
                self.redraw()
            else:
                self.home.refresh()
                self.update_idletasks()
            new.place_forget()
        old_home.destroy()
        old_editor.destroy()
        self._show(showing)
        scr = getattr(self, "_screen", None)
        if scr is not None and scr.winfo_exists():
            scr.lift()                           # an open page (Options) stays on top
        set_titlebar(self)
        if self._morph:
            self._morph.lift()
        self.toasts.raise_all()

    def canvases_dir(self):
        """The folder projects are kept in. It is created if needed, with the home folder as a
        fallback.
        """
        d = (self.settings.get("canvases_dir") or self.settings.get("projects_dir")
             or default_canvases_dir())
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            d = os.path.expanduser("~")
        return d

    def set_canvases_dir(self, d):
        """Remember a new projects folder."""
        self.settings["canvases_dir"] = d
        save_settings(self.settings)

    def scan_canvases(self):
        """Every project in the projects folder, newest first."""
        pattern = os.path.join(glob.escape(self.canvases_dir()), "*" + CANVAS_EXT)
        items = [i for i in map(read_canvas_info, glob.glob(pattern)) if i]
        return sorted(items, key=lambda i: i["mtime"], reverse=True)

    def _unique_canvas_path(self, name):
        """A file path for a new project called ``name`` that doesn't overwrite another one
        ("My pins 2", ...). Characters Windows doesn't allow in file names are removed.
        """
        stem = re.sub(r'[\\/:*?"<>|]+', "", name).strip().rstrip(".") or "Untitled"
        base = self.canvases_dir()
        path, n = os.path.join(base, stem + CANVAS_EXT), 2
        while os.path.exists(path):
            path = os.path.join(base, f"{stem} {n}{CANVAS_EXT}")
            n += 1
        return path

    def _suggest_name(self, base="My pins"):
        """'My pins', or 'My pins 2', 'My pins 3'... when that name is already taken."""
        n, name = 2, base
        while os.path.exists(os.path.join(self.canvases_dir(), name + CANVAS_EXT)):
            name = f"{base} {n}"
            n += 1
        return name

    @not_while_busy
    def open_path(self, path):
        """Open a project chosen from the list on the start screen."""
        if self._load_from(path):
            self._show("editor")
            self._opened(path)

    # ---- UI --------------------------------------------------------------
    def _build_ui(self):
        """Build the editor: settings cards on the left, stat tiles and the sheet preview on
        the right, status bar along the bottom.
        """
        host = self.editor
        # status bar first so it claims the bottom edge
        status = tk.Frame(host, bg=T.CARD)
        status.pack(side="bottom", fill="x")
        tk.Frame(host, bg=T.BORDER, height=1).pack(side="bottom", fill="x")
        self.status_lbl = tk.Label(status, bg=T.CARD, fg=T.MUTED, anchor="w", padx=14, pady=6,
                                   font=(self.base_font[0], 9))
        self.status_lbl.pack(side="left")
        self.export_bar = ttk.Progressbar(status, length=160, mode="determinate",
                                          style="Teal.Horizontal.TProgressbar")

        left = ttk.Frame(host, padding=(18, 16, 8, 16))
        left.pack(side="left", fill="y")
        right = ttk.Frame(host, padding=(8, 16, 18, 16))
        right.pack(side="left", fill="both", expand=True)

        head = ttk.Frame(left)
        head.pack(fill="x", pady=(0, 10))
        column = tk.Frame(head, bg=T.BG)
        column.pack(side="left")
        namebox = tk.Frame(column, bg=T.BG, cursor="hand2")
        namebox.pack(anchor="w")
        self.proj_name = tk.Label(namebox, bg=T.BG, fg=T.PETROL, font=("Georgia", 15, "bold"),
                                  cursor="hand2")
        self.proj_name.pack(side="left")
        self._pencil = smooth.nav_icon("pencil", T.MUTED, T.BG, 18)
        pen = tk.Label(namebox, image=self._pencil, bg=T.BG, bd=0, cursor="hand2")
        pen.pack(side="left", padx=(6, 0))
        # a quiet line under the name: is everything saved?
        saved = tk.Frame(column, bg=T.BG, cursor="hand2")
        saved.pack(anchor="w", pady=(1, 0))
        self.save_dot = tk.Canvas(saved, width=10, height=10, bg=T.BG, highlightthickness=0)
        self.save_dot.pack(side="left", padx=(1, 6))
        self.save_lbl = tk.Label(saved, bg=T.BG, fg=T.MUTED, font=(self.base_font[0], 9),
                                 cursor="hand2")
        self.save_lbl.pack(side="left")
        for w in (saved, self.save_dot, self.save_lbl):
            w.bind("<Button-1>", lambda e: self.save_canvas())
        self._saved_job = None
        for w in (namebox, self.proj_name, pen):
            w.bind("<Button-1>", lambda e: self.rename_project())
            w.bind("<Enter>", lambda e: self._tip("Rename this project"))
            w.bind("<Leave>", lambda e: self._tip(None))
        self._sync_project_name()
        nav = self.nav_row = tk.Frame(left, bg=T.BG)
        nav.pack(fill="x", pady=(0, 14))
        self.btn_back = Btn(nav, "Menu", self.go_home, kind="soft", icon="back", bg=T.BG, height=34, width=64)
        self.btn_back.pack(side="left", expand=True, fill="x")
        Btn(nav, "Save", self.save_canvas, kind="soft", bg=T.BG, height=34, width=54).pack(
            side="left", expand=True, fill="x", padx=(6, 0))
        Btn(nav, "Options", self.open_options, kind="soft", bg=T.BG, height=34, width=62).pack(
            side="left", expand=True, fill="x", padx=(6, 0))
        Btn(nav, "Help", self.open_help, kind="soft", bg=T.BG, height=34, width=54).pack(
            side="left", expand=True, fill="x", padx=(6, 0))

        # three simple steps: choose the pin and paper, add pictures, then preview / print
        card = make_card(left, "1 · Your pins", desc="Pick the paper, the shape and the size.")
        self.card_pin = card.master
        dd = dict(outer=T.CARD, fill=T.FIELD, width=262, family=self.base_font[0], align="left")
        f = self.card_paper = tk.Frame(card, bg=T.CARD)
        f.pack(fill="x")
        Dropdown(f, self.v_paper, list(PAPER_SIZES), icon="page", **dd).pack(anchor="w")
        self.paper_custom = ttk.Frame(f, style="Card.TFrame")
        for lbl, var in (("W", self.v_pw), ("H", self.v_ph)):
            ttk.Label(self.paper_custom, text=lbl, style="Card.TLabel").pack(side="left")
            ttk.Entry(self.paper_custom, textvariable=var, width=6).pack(side="left", padx=4)
        ttk.Label(self.paper_custom, text="mm", style="Muted.TLabel").pack(side="left")

        # pages after the first share its paper, so there the menu is swapped for a note
        self.paper_lock = tk.Frame(card, bg=T.CARD)
        self.paper_lock_lbl = tk.Label(self.paper_lock, bg=T.CARD, fg=T.MUTED, anchor="w",
                                       justify="left", wraplength=262,
                                       font=(self.base_font[0], 9))
        self.paper_lock_lbl.pack(anchor="w", pady=(2, 0))
        tk.Label(self.paper_lock, text="Every page shares page 1's paper.", bg=T.CARD, fg=T.MUTED,
                 anchor="w", font=(self.base_font[0], 9)).pack(anchor="w")
        f = self.card_paper_after = tk.Frame(card, bg=T.CARD)
        f.pack(fill="x", pady=(8, 0))
        InfoButton(card, self.open_size_guide, tip="Ozzie's size guide", on_tip=self._tip).place(
            relx=1.0, x=0, y=-4, anchor="ne")
        Dropdown(f, self.v_shape, SHAPES, icon="shapes", option_icon=self._shape_icon, **dd).pack(
            anchor="w")
        self.size_dd = Dropdown(f, self.v_pin, list(sizes_for(self.v_shape.get())), icon="badge",
                                option_icon=self._size_icon, **dd)
        self.size_dd.pack(anchor="w", pady=(8, 0))
        self.pin_custom = ttk.Frame(f, style="Card.TFrame")
        self.lbl_d = ttk.Label(self.pin_custom, text="Diameter", style="Card.TLabel")
        self.lbl_d.pack(side="left")
        ttk.Entry(self.pin_custom, textvariable=self.v_d, width=6).pack(side="left", padx=4)
        self.pin_h = ttk.Frame(self.pin_custom, style="Card.TFrame")
        ttk.Label(self.pin_h, text="×", style="Muted.TLabel").pack(side="left")
        ttk.Entry(self.pin_h, textvariable=self.v_h, width=6).pack(side="left", padx=4)
        ttk.Label(self.pin_custom, text="mm", style="Muted.TLabel").pack(side="right")
        self.pin_note = ttk.Label(f, style="Muted.TLabel", wraplength=262, justify="left")
        self.pin_note.pack(anchor="w", pady=(6, 0))

        f = make_card(left, "2 · Pictures",
                      desc="Click a circle on the sheet to add pictures" + (
                          " or drop files." if DND_FILES else "."))
        self.card_images = f.master
        r = tk.Frame(f, bg=T.CARD)
        r.pack(fill="x")
        self.btn_select = Btn(r, "Select pins", self.toggle_select_mode, kind="soft",
                              icon="check", bg=T.CARD, height=34)
        self.btn_select.pack(side="left", expand=True, fill="x")
        self.btn_clear_all = Btn(r, "Clear all", self.clear_all, kind="soft", bg=T.CARD, height=34)
        self.btn_clear_all.pack(side="left", expand=True, fill="x", padx=(6, 0))

        f = make_card(left, "3 · Preview & print")
        a = self.export_row = tk.Frame(f, bg=T.CARD)
        a.pack(fill="x")
        Btn(a, "Preview pins", self.preview_many, kind="soft", icon="eye", bg=T.CARD,
            height=36).pack(fill="x", pady=(0, 6))
        b2 = tk.Frame(a, bg=T.CARD)
        b2.pack(fill="x")
        Btn(b2, "Export PDF", self.export_pdf, kind="accent", bg=T.CARD, height=36).pack(
            side="left", expand=True, fill="x")
        Btn(b2, "Print", self.print_now, kind="accent", bg=T.CARD, height=36).pack(
            side="left", expand=True, fill="x", padx=(6, 0))

        # ---- right: stat tiles + sheet preview
        hdr = self.stat_row = ttk.Frame(right)
        hdr.pack(fill="x")
        for c in range(3):
            hdr.columnconfigure(c, weight=1, uniform="tiles")
        ff = self.base_font[0]
        self.t_sheet = StatTile(hdr, ff, "paper")
        self.t_pins = StatTile(hdr, ff, "pins")
        self.t_filled = StatTile(hdr, ff, "done", bar=True)
        for c, tile in enumerate((self.t_sheet, self.t_pins, self.t_filled)):
            tile.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 8, 0))

        self._build_sheet_bar(right)
        self._build_select_bar(right)
        # one dock under the sheet: the pages on the left, the view controls on the right
        dockcard = RoundCard(right)
        dockcard.PADX, dockcard.PADY = 10, 8
        dockcard.pack(side="bottom", fill="x", pady=(10, 0))
        dock = dockcard.inner
        self._build_zoom_bar(dock)
        self.strip = PageStrip(dock, self)
        self.strip.pack(side="left", fill="x", expand=True)
        self.cv = tk.Canvas(right, bg=T.BLUSH, highlightthickness=0)
        self.cv.pack(fill="both", expand=True, pady=(10, 0))
        self._sync_page_label()
        self.cv.bind("<Configure>", lambda e: self.schedule_redraw())
        self.cv.bind("<ButtonPress-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", self.on_release)
        self.cv.bind("<Motion>", self.on_motion)
        self.cv.bind("<Leave>", lambda e: self._set_hover(None))
        self.cv.bind("<Enter>", self._focus_canvas)
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Button-4>", lambda e: self.on_wheel(e, 1))      # wheel on Linux
        self.cv.bind("<Button-5>", lambda e: self.on_wheel(e, -1))
        self.cv.bind("<ButtonPress-2>", self._pan_start)               # middle button pans
        self.cv.bind("<B2-Motion>", self._pan_move)
        self.cv.bind("<ButtonRelease-2>", self._pan_end)
        self.cv.bind("<KeyPress-space>", self._space_down)
        self.cv.bind("<KeyRelease-space>", self._space_up)
        if DND_FILES:
            self.cv.drop_target_register(DND_FILES)
            self.cv.dnd_bind("<<Drop>>", self.on_drop)
            self.cv.dnd_bind("<<DropEnter>>", self._drop_glow)
            self.cv.dnd_bind("<<DropLeave>>", self._drop_unglow)
        self.strip.refresh()
        self._sync_paper_lock()

    # ---- status bar -----------------------------------------------------------
    def _idle_text(self):
        """The status bar's resting hint."""
        t = "Click a pin to add images"
        if DND_FILES:
            t += "  ·  or drop image files onto the sheet"
        return t

    def set_status(self, text=None, hold=4000):
        """Show a message in the status bar. After ``hold`` milliseconds it goes back to the
        hint (0 keeps the message).
        """
        if self._status_after:
            self.after_cancel(self._status_after)
            self._status_after = None
        self.status_lbl.config(text=text or self._idle_text())
        if text and hold:
            self._status_after = self.after(hold, self._clear_status)

    def _clear_status(self):
        """Go back to the resting hint."""
        self._status_after = None
        self.set_status()

    # ---- settings helpers ---------------------------------------------------
    @staticmethod
    def _fnum(text, default):
        """Like _num for a plain string."""
        try:
            return float(str(text).replace(",", "."))
        except ValueError:
            return default

    @staticmethod
    def _num(var, default):
        """Read a number from a text field. A comma counts as the decimal mark, and anything
        that isn't a number gives ``default``.
        """
        try:
            return float(str(var.get()).replace(",", "."))
        except (ValueError, tk.TclError):
            return default

    def _on_setting(self, *_):
        """A setting changed: redraw the sheet and mark the project as having unsaved changes.
        """
        self.schedule_redraw()
        if not self._loading:
            self._mark_dirty()

    def _paper_changed(self):
        """Show the width / height boxes only for "Custom..." paper. For a standard size, fill
        them in from the table.
        """
        dims = PAPER_SIZES.get(self.v_paper.get())
        if dims is None:
            self.paper_custom.pack(anchor="w", pady=(8, 0))
        else:
            self.paper_custom.pack_forget()
            self.v_pw.set(f"{dims[0]:g}")
            self.v_ph.set(f"{dims[1]:g}")

    @staticmethod
    def _shape_icon(shape, colour, bg):
        """The little picture of a shape, for the Shape menu."""
        w, h = ICON_RATIO[shape]
        return smooth.shape_icon(shape, w, h, 1.0, colour, bg)

    def _size_icon(self, option, colour, bg):
        """The little picture for one choice in the Size menu: the pin's shape and proportions,
        drawn smaller for a smaller pin. "Custom" gets a sliders icon.
        """
        shape = self.v_shape.get()
        table = sizes_for(shape)
        data = table.get(option)
        if data is None:
            return smooth.nav_icon("sliders", colour, bg, 20)
        sizes = [(v[0], v[0] if shape == "Round" else v[1]) for v in table.values() if v]
        fw, fh = sizes[list(k for k, v in table.items() if v).index(option)]
        biggest = max(max(a, b) for a, b in sizes)
        return smooth.shape_icon(shape, fw, fh, 0.55 + 0.45 * max(fw, fh) / biggest,
                                 colour, bg)

    def _shape_changed(self, keep=False):
        """A new shape was picked: offer that shape's sizes, and pick its usual one (unless
        ``keep``, when the current size is kept if the shape has it).
        """
        shape = self.v_shape.get()
        table = sizes_for(shape)
        self.size_dd.set_options(list(table))
        if keep and self.v_pin.get() in table:
            self._pin_changed()
        elif self.v_pin.get() in table and not self._loading_shape:
            self._pin_changed()
        else:
            self.v_pin.set(default_pin(shape))      # runs _pin_changed through the trace
            self._pin_changed()

    _loading_shape = False

    def _pin_changed(self):
        """Fill in the pin's size boxes for a standard size and show its note. A custom size
        shows the boxes (a diameter or side for the shapes with one size, else width x height).
        """
        shape = self.v_shape.get()
        data = sizes_for(shape).get(self.v_pin.get(), 0)
        one = shape in ONE_SIZE
        if data is None:
            self.lbl_d.config(text={"Round": "Diameter", "Square": "Side",
                                    "Triangle": "Side"}.get(shape, "Size"))
            if one:
                self.pin_h.pack_forget()
            else:
                self.pin_h.pack(side="left")
            self.pin_custom.pack(anchor="w", pady=(8, 0), fill="x")
            self.pin_note.config(text="Enter the finished size of your pin. The extra paper "
                                      "that wraps around the back is added for you.")
        elif data == 0:
            return
        else:
            self.pin_custom.pack_forget()
            fw = data[0]
            fh = data[1] if shape != "Round" else data[0]
            self.v_d.set(f"{fw:g}")
            self.v_h.set(f"{fh:g}")
            cw, ch = cut_dims(shape, fw, fh)
            if shape == "Round":
                self.pin_note.config(text=f"{data[1]} · prints as a {data[2]} mm circle")
            else:
                self.pin_note.config(text=f"{data[2]} · prints on {cw:g} × {ch:g} mm paper")

    def _params(self, page=None):
        """Paper width / height and the pin's sizes in mm, with sensible minimums so a typo
        can't break the layout. w x h is the paper shape that is printed and cut, fw x fh the
        finished pin, ins the edge between them that wraps around the back, and d the longest
        side of the paper shape. For the open page the boxes on the left are read; for another
        page (a dict from self.pages) its saved settings are. The paper is the project's.
        """
        if page is None:
            shape = self.v_shape.get()
            fw = max(1.0, self._num(self.v_d, 32))
            fh_raw = self._num(self.v_h, fw)
        else:
            shape = page["shape"]
            fw = max(1.0, self._fnum(page["d"], 32))
            fh_raw = self._fnum(page["h"], fw)
        if shape in ("Round", "Square"):
            fh = fw
        elif shape == "Triangle":
            fh = fw * 0.866
        else:
            fh = max(1.0, fh_raw)
        cw, ch = cut_dims(shape, fw, fh)
        return dict(pw=max(10.0, self._num(self.v_pw, 210)),
                    ph=max(10.0, self._num(self.v_ph, 297)),
                    shape=shape, w=cw, h=ch, fw=fw, fh=fh, fin=fw, d=max(cw, ch),
                    ins=(cw - fw) / 2)

    @staticmethod
    def _layout_for(p):
        """Where the pins go on the paper for the parameters ``p`` (see _params)."""
        return compute_layout(p["pw"], p["ph"], p["w"], PAGE_MARGIN, BADGE_GAP,
                              p["shape"], p["h"])

    def compute(self):
        """Work out the layout for the current settings. Returns the parameters that were used.
        """
        p = self._params()
        self.layout = self._layout_for(p)
        return p

    def _store_settings(self):
        """Save the current choices and the window size, so the next start looks the same.
        """
        self.settings.update(
            paper=self.v_paper.get(), pw=self.v_pw.get(), ph=self.v_ph.get(),
            shape=self.v_shape.get(), pin=self.v_pin.get(), d=self.v_d.get(), h=self.v_h.get(),
            guides=bool(self.v_guides.get()),
            fullscreen=self._is_full,
            size=(self._windowed_size if self._is_full
                  else f"{self.winfo_width()}x{self.winfo_height()}"))
        save_settings(self.settings)

    def _dir(self, key):
        """The folder last used for ``key`` ("image_dir" or "export_dir") if it still exists.
        Otherwise the PDFs folder (for exports) or the home folder.
        """
        d = self.settings.get(key)
        if d and os.path.isdir(d):
            return d
        if key == "export_dir":                  # PDFs go to their own tidy folder
            pdfs = default_pdf_dir()
            try:
                os.makedirs(pdfs, exist_ok=True)
                return pdfs
            except OSError:
                pass
        return os.path.expanduser("~")

    # ---- undo / dirty state -------------------------------------------------
    def _update_title(self):
        """Window title: the project name, with a * when there are unsaved changes."""
        if self.screen == "home":
            self.title("Ozzie's Pin Studio")
            return
        name = os.path.basename(self.canvas_path) if self.canvas_path else "Untitled"
        self.title(f"{name}{'*' if self.dirty else ''} — Ozzie's Pin Studio")
        self._sync_project_name()

    def _sync_project_name(self):
        """Show the open project's name above the settings (it can be clicked to rename)."""
        lbl = getattr(self, "proj_name", None)
        if lbl is None:
            return
        name = (os.path.splitext(os.path.basename(self.canvas_path))[0]
                if self.canvas_path else "Untitled")
        lbl.config(text=name if len(name) <= 17 else name[:16].rstrip() + "…")
        self._sync_saved_line()

    def _sync_saved_line(self, just_saved=False):
        """The line under the project name: "Saved just now", "All changes saved" or, in the
        warning colour, "Unsaved changes · click to save".
        """
        lbl = getattr(self, "save_lbl", None)
        if lbl is None:
            return
        if self._saved_job:
            self.after_cancel(self._saved_job)
            self._saved_job = None
        dot = self.save_dot
        dot.delete("all")
        if self.dirty:
            lbl.config(text="Unsaved changes · click to save", fg=T.WARN)
            dot.create_oval(1, 1, 9, 9, fill=T.WARN, outline="")
        else:
            lbl.config(text="Saved just now" if just_saved else "All changes saved", fg=T.MUTED)
            dot.create_oval(1, 1, 9, 9, fill=T.TEAL, outline="")
            if just_saved:
                self._saved_job = self.after(6000, self._sync_saved_line)

    def _mark_dirty(self):
        """Note that the project has unsaved changes."""
        if not self.dirty:
            self.dirty = True
            self._update_title()

    def _mark_clean(self, saved=False):
        """Note that the project is now saved (``saved``: the person just saved it)."""
        self.dirty = False
        self._clear_recovery()
        self._update_title()
        self._sync_saved_line(just_saved=saved)

    def _tip(self, text):
        """Show (or, given None, hide) a button's hint in the status bar."""
        if text:
            self.status_lbl.config(text=text)
        else:
            self.set_status()

    def _sync_undo_buttons(self):
        """Grey the undo / redo arrows out when there is nothing to undo or redo."""
        for btn, has in ((self.btn_undo, self._undo), (self.btn_redo, self._redo)):
            btn.state(["!disabled"] if has else ["disabled"])

    def _snapshot(self):
        """A copy of every image placement, for undo / redo."""
        return {i: a.copy() for i, a in self.slots.items()}

    def _push_undo(self):
        """Call this right before changing anything. It remembers the current state (up to 60
        steps) and marks the project as changed.
        """
        self._undo.append(self._snapshot())
        del self._undo[:-60]
        self._redo.clear()
        self._mark_dirty()
        self._sync_undo_buttons()

    @not_while_busy
    def undo(self):
        """Go back one step."""
        if not self._undo:
            self.set_status("Nothing to undo")
            return
        self.close_popup()
        self._redo.append(self._snapshot())
        self.slots = self._undo.pop()
        self._mark_dirty()
        self._sync_undo_buttons()
        self.schedule_redraw()
        self.set_status("Undone")

    @not_while_busy
    def redo(self):
        """Repeat a step that was undone."""
        if not self._redo:
            self.set_status("Nothing to redo")
            return
        self.close_popup()
        self._undo.append(self._snapshot())
        self.slots = self._redo.pop()
        self._mark_dirty()
        self._sync_undo_buttons()
        self.schedule_redraw()
        self.set_status("Redone")

    # ---- pages -------------------------------------------------------------
    # A project is a list of pages. The paper (size and orientation) belongs to the project;
    # every page has its own pin shape and size, its own pins and its own undo history. The
    # boxes on the left and self.slots always belong to the open page; _stash() copies them
    # back into self.pages before anything looks at the other pages.
    def _reset_pages(self):
        """Forget every page: one empty "Page 1" with the pin settings now in the boxes."""
        self.slots, self._undo, self._redo = {}, [], []
        self.pages = [self._page_dict("Page 1")]
        self.pages[0].update(slots=self.slots, undo=self._undo, redo=self._redo)
        self.page_i = 0
        self.checked = set()

    def _page_dict(self, name, slots=None):
        """A page with the pin settings that are in the boxes now."""
        return dict(name=name, shape=self.v_shape.get(), pin=self.v_pin.get(),
                    d=self.v_d.get(), h=self.v_h.get(), slots=dict(slots or {}),
                    undo=[], redo=[])

    def _stash(self):
        """Save the open page's state into its entry in self.pages."""
        if not self.pages:
            return
        self.pages[self.page_i].update(
            shape=self.v_shape.get(), pin=self.v_pin.get(), d=self.v_d.get(),
            h=self.v_h.get(), slots=self.slots, undo=self._undo, redo=self._redo)

    def _set_pin_boxes(self, shape, pin, d, h):
        """Put a page's pin shape and size into the boxes on the left (the caller has
        switched _loading on so this doesn't count as a change).
        """
        if shape not in SHAPES:
            shape = DEFAULT_SHAPE
        pin = pin_from_saved(pin, shape)
        self._loading_shape = True
        try:
            self.v_shape.set(shape)
            self.v_pin.set(pin)
        finally:
            self._loading_shape = False
        self._shape_changed(keep=True)
        if sizes_for(shape)[pin] is None:
            self.v_d.set(str(d))
            self.v_h.set(str(h))

    def _open_page(self, i):
        """Make page ``i`` the open one: its pin settings, pins and undo history."""
        pg = self.pages[i]
        self.close_popup()
        was, self._loading = self._loading, True
        try:
            self.page_i = i
            self._set_pin_boxes(pg["shape"], pg["pin"], pg["d"], pg["h"])
            self.slots, self._undo, self._redo = pg["slots"], pg["undo"], pg["redo"]
        finally:
            self._loading = was
        self.checked = set()
        self.selected = None
        self._zoom, self._pan = 1.0, (0.0, 0.0)
        self._sync_paper_lock()
        self.redraw()
        self.strip.refresh()

    def _sync_paper_lock(self):
        """The paper is chosen on page 1 and shared by all pages, so on the later pages the
        paper menu is replaced by a note.
        """
        if self.page_i == 0:
            self.paper_lock.pack_forget()
            self.card_paper.pack(fill="x", before=self.card_paper_after)
        else:
            self.card_paper.pack_forget()
            short = paper_short(self.v_paper.get())
            self.paper_lock_lbl.config(text=f"Paper: {short}")
            self.paper_lock.pack(fill="x", before=self.card_paper_after)

    @not_while_busy
    def goto_page(self, i):
        """Open page ``i``."""
        if i == self.page_i or not 0 <= i < len(self.pages):
            return
        self._stash()
        self._open_page(i)
        self.set_status(f"{self.pages[i]['name']}")

    @not_while_busy
    def add_page(self):
        """A new empty page after the open one, with the same pin shape and size (change them
        on that page if you like).
        """
        self._stash()
        names = {p["name"] for p in self.pages}
        n = len(self.pages) + 1
        while f"Page {n}" in names:
            n += 1
        self.pages.insert(self.page_i + 1, self._page_dict(f"Page {n}"))
        self._mark_dirty()
        self._open_page(self.page_i + 1)

    def duplicate_page(self, i):
        """A copy of page ``i`` (settings and pins) right after it."""
        self._stash()
        src = self.pages[i]
        cp = dict(src, name=self._copy_name(src["name"]),
                  slots={k: a.copy() for k, a in src["slots"].items()}, undo=[], redo=[])
        self.pages.insert(i + 1, cp)
        self._mark_dirty()
        self._open_page(i + 1)

    def _copy_name(self, name):
        """'Page 2 copy', 'Page 2 copy 2'... whichever isn't taken."""
        names = {p["name"] for p in self.pages}
        out, n = f"{name} copy", 2
        while out in names:
            out = f"{name} copy {n}"
            n += 1
        return out

    def delete_page(self, i):
        """Remove page ``i`` (asking first if it has pins). A project keeps at least one."""
        if len(self.pages) < 2:
            self.set_status("A project needs at least one page")
            return
        self._stash()
        pg = self.pages[i]
        if pg["slots"] and not messagebox.askyesno(
                "Delete this page?",
                f"“{pg['name']}” has {len(pg['slots'])} pin{'s' if len(pg['slots']) != 1 else ''}"
                " on it. They will go away with the page.",
                parent=self, yes="Delete page", no="Keep it"):
            return
        cur = self.pages[self.page_i]
        del self.pages[i]
        self._mark_dirty()
        self._open_page(min(i, len(self.pages) - 1) if cur is pg
                        else next(k for k, p in enumerate(self.pages) if p is cur))
        self.set_status(f"Deleted {pg['name']}")

    def rename_page(self, i):
        """Ask for a new name for page ``i``."""
        name = messagebox.askstring("Rename page", "What shall we call this page?",
                                    initialvalue=self.pages[i]["name"], parent=self)
        if name and name.strip() and name.strip() != self.pages[i]["name"]:
            self.pages[i]["name"] = name.strip()[:40]
            self._mark_dirty()
            self.strip.refresh()

    def move_page(self, i, step):
        """Move page ``i`` one place left (-1) or right (+1); it stays the open page if it was."""
        j = i + step
        if not 0 <= j < len(self.pages):
            return
        self._stash()
        cur = self.pages[self.page_i]
        self.pages[i], self.pages[j] = self.pages[j], self.pages[i]
        self.page_i = next(k for k, p in enumerate(self.pages) if p is cur)
        self._mark_dirty()
        self._sync_paper_lock()
        self.redraw()
        self.strip.refresh()

    def move_page_to(self, i, j):
        """Put page ``i`` at place ``j`` (as dragged on the strip). The open page stays open."""
        if i == j or not (0 <= i < len(self.pages) and 0 <= j < len(self.pages)):
            return
        self._stash()
        cur = self.pages[self.page_i]
        self.pages.insert(j, self.pages.pop(i))
        self.page_i = next(k for k, p in enumerate(self.pages) if p is cur)
        self._mark_dirty()
        self._sync_paper_lock()
        self.redraw()
        self.strip.refresh()

    def page_menu(self, i, e):
        """The little menu of a page card."""
        m = tk.Menu(self, tearoff=0, bg=T.CARD, fg=T.TEXT, activebackground=T.TEAL,
                    activeforeground=T.ON_PRIMARY, bd=0, relief="flat",
                    font=(self.base_font[0], 10))
        m.add_command(label="Rename", command=lambda: self.rename_page(i))
        m.add_command(label="Duplicate", command=lambda: self.duplicate_page(i))
        m.add_command(label="Remove", command=lambda: self.delete_page(i),
                      state="normal" if len(self.pages) > 1 else "disabled")
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def page_summary(self, i):
        """(layout, params, filled place numbers) of page ``i``, for its card in the strip."""
        if i == self.page_i:
            self._stash()
        pg = self.pages[i]
        p = self._params(pg)
        L = self._layout_for(p)
        n = len(L["points"])
        return L, p, {k for k in pg["slots"] if k < n}

    def page_detail(self, i, p, n, filled):
        """The small line on a page's card: its pin and how many places are filled."""
        pg = self.pages[i]
        if p["shape"] in ("Round", "Square", "Triangle") or abs(p["fw"] - p["fh"]) < 0.05:
            size = f"{p['fw']:g} mm"
        else:
            size = f"{p['fw']:g}×{p['fh']:g}"
        return f"{pg['shape']} {size} · {filled}/{n}"

    # ---- slots -------------------------------------------------------------
    def _n(self):
        """How many circles fit on the current sheet."""
        return len(self.layout["points"]) if self.layout else 0

    def _filled(self):
        """How many of those circles have an image."""
        n = self._n()
        return sum(1 for i in self.slots if i < n)

    def hit(self, x, y):
        """Which circle is under the point (x, y) in canvas pixels? None if there isn't one.
        """
        if not self.layout or not self.geo:
            return None
        s, ox, oy, p = self.geo
        mx, my = (x - ox) / s, (y - oy) / s
        for i, (cx, cy) in enumerate(self.layout["points"]):
            if contains(p["shape"], p["w"], p["h"], mx - cx, my - cy):
                return i
        return None

    # ---- press, drag and release on the sheet ---------------------------------
    DRAG_PX = 7           # the mouse has to move this far before a press becomes a drag

    def on_press(self, e):
        """The mouse went down on the sheet. Remember where; whether this is a click or the
        start of a drag is decided as the mouse moves.
        """
        self.cv.focus_set()
        if self._busy:
            return
        ctrl = e.state & 0x4 or (MOD == "Command" and e.state & 0x8)
        if self._space or (ctrl and self._zoom > 1.001):
            self._pan_start(e)                   # Space or Ctrl held: the mouse moves the sheet
            return
        if self._pill_box and self._pill_box[0] <= e.x <= self._pill_box[2] \
                and self._pill_box[1] <= e.y <= self._pill_box[3]:
            self.reset_view()                    # a click on the zoom pill fits the sheet
            return
        self.close_popup()
        self._press = (self.hit(e.x, e.y), e.x, e.y)
        self._dragging = False

    def on_drag(self, e):
        """Dragging a filled circle picks its pin up; it follows the mouse and the circle it
        would land on lights up.
        """
        if self._panning:
            self._pan_move(e)
            return
        if self._press is None:
            return
        src, x0, y0 = self._press
        if src is None or src not in self.slots or not self.geo or self.select_mode:
            return
        if not self._dragging:
            if abs(e.x - x0) < self.DRAG_PX and abs(e.y - y0) < self.DRAG_PX:
                return
            self._begin_drag(src, x0, y0)
        dx, dy = e.x - self._last_xy[0], e.y - self._last_xy[1]
        self._last_xy = (e.x, e.y)
        self.cv.move("drag", dx, dy)
        target = self.hit(e.x, e.y)
        self._set_drop(target if target != src else None)

    def on_release(self, e):
        """The mouse went up: finish a drag (swap / move the pin), or treat it as a click."""
        press, self._press = self._press, None
        if self._panning:
            self._pan_end(e)
        elif self._dragging:
            self._end_drag(e)
        elif press is not None and not self._busy:
            self.on_click(e)

    def _circle_box(self, idx):
        """Centre and diameter, in canvas pixels, of circle ``idx``."""
        s, ox, oy, p = self.geo
        cx, cy = self.layout["points"][idx]
        return ox + cx * s, oy + cy * s, p["w"] * s

    def _poly(self, x, y, w, grow=0):
        """The current pin's outline for a Tk canvas, centred on pixel (x, y) and ``w`` pixels
        wide (``grow`` pixels bigger all round).
        """
        p = self.geo[3]
        return canvas_points(p["shape"], p["w"], p["h"], x, y, w / p["w"], grow)

    def _pin_item(self, cv, x, y, w, grow=0, **kw):
        """Draw the current pin's outline on ``cv`` (a polygon; unfilled unless ``fill``)."""
        kw.setdefault("fill", "")
        return cv.create_polygon(self._poly(x, y, w, grow), **kw)

    def _begin_drag(self, src, x0, y0):
        """Pick the pin in circle ``src`` up: a ghost of it follows the mouse, and the circle
        it came from is shown shaded.
        """
        self._stop_anim()
        s, ox, oy, p = self.geo
        x, y, w = self._circle_box(src)
        self._dragging, self._drag_src, self._drop = True, src, None
        self._last_xy = self._drag_from = (x0, y0)
        self._set_hover(None)
        self.cv.config(cursor="fleur")
        try:
            self._pin_item(self.cv, x, y, w, fill=T.PAPER,
                                stipple="gray50", outline=T.SELECT_RING, width=2,
                                dash=(4, 3), tags="dragsrc")
        except tk.TclError:                     # a Tk without stipples: just the outline
            self._pin_item(self.cv, x, y, w,
                                outline=T.SELECT_RING, width=2, dash=(4, 3), tags="dragsrc")
        self._ghost = self._preview_image(self.slots[src], p, s)      # keep a reference
        self.cv.create_image(x, y, image=self._ghost, tags="drag")
        self._pin_item(self.cv, x, y, w,
                            outline=T.HOVER_RING, width=3, tags="drag")
        # The ghost starts on the circle and moves by how far the mouse has moved since the
        # press, so the pin stays under the spot where it was grabbed.

    def _set_drop(self, idx):
        """Light up the circle the dragged pin would land on (None = nowhere)."""
        if idx == self._drop:
            return
        self._drop = idx
        self.cv.delete("drop")
        if idx is None:
            return
        x, y, w = self._circle_box(idx)
        self._pin_item(self.cv, x, y, w, grow=3, outline=T.HOVER_RING, width=4, tags="drop",
                       dash=() if idx in self.slots else (6, 4))
        self.cv.tag_raise("drag")

    def _cancel_drag(self):
        """Drop whatever is being dragged back where it was."""
        self.cv.delete("drag", "dragsrc", "drop")
        self.cv.config(cursor="")
        self._dragging = False
        self._press = None
        self._drop = self._drag_src = self._ghost = None

    def _end_drag(self, e):
        """Let go of a dragged pin: onto an empty circle it moves there, onto a filled one the
        two swap, anywhere else it goes back. One undo step either way.
        """
        src, target = self._drag_src, self.hit(e.x, e.y)
        sx, sy = self._circle_box(src)[:2]
        held = (sx + self._last_xy[0] - self._drag_from[0],      # where the ghost is right now
                sy + self._last_xy[1] - self._drag_from[1])
        self._cancel_drag()
        if target is None or target == src or src not in self.slots:
            return
        self._push_undo()
        tx, ty = self._circle_box(target)[:2]
        moves = [(self.slots[src], held, (tx, ty))]
        if target in self.slots:
            moves.append((self.slots[target], (tx, ty), (sx, sy)))
            self.slots[src], self.slots[target] = self.slots[target], self.slots[src]
        else:
            self.slots[target] = self.slots.pop(src)
        self._glide(moves, {src, target} if len(moves) > 1 else {target})

    def on_click(self, e):
        """Click on an empty circle: add images. Click on a filled one: show the Clear / Modify
        box.
        """
        self.close_popup()
        idx = self.hit(e.x, e.y)
        if idx is None:
            return
        if self.select_mode:
            if idx in self.slots:
                self.checked ^= {idx}
                self._selection_changed()
            return
        if idx in self.slots:
            self.show_popup(idx)
        else:
            self.choose_images(idx)

    def delete_selected(self, event=None):
        """Delete key: clear the circle under the mouse (or the selected one), unless the user
        is typing in a text field.
        """
        try:
            if isinstance(self.focus_get(), (tk.Entry, ttk.Entry, ttk.Spinbox, ttk.Combobox)):
                return
        except (KeyError, tk.TclError):
            pass
        if getattr(self, "_screen", None) is not None:
            return
        if self.select_mode and self.checked:
            return self.delete_checked()
        idx = self.hover if self.hover in self.slots else self.selected
        if idx is not None and idx in self.slots:
            self.close_popup()
            self.clear_slot(idx)

    # ---- floating Clear / Modify buttons ------------------------------------
    def show_popup(self, idx):
        """Show the little Edit / Preview / Remove box next to circle ``idx``."""
        self.close_popup()
        self.selected = idx
        s, ox, oy, p = self.geo
        cx, cy = self.layout["points"][idx]
        x, y, w = ox + cx * s, oy + cy * s, p["w"] * s

        # highlight the selected circle
        self._pin_item(self.cv, x, y, w,
                            outline=T.SELECT_RING, width=3, tags="selected")

        # a floating pill: soft shadow, no hard outline, flat items; Remove sits apart in red
        frame = tk.Frame(self.cv, bg=T.CARD)
        items = (("Edit", self.modify_slot, "accent", "image", 82),
                 ("Preview", self.preview_slot, "tool", "eye", 100),
                 ("Duplicate", self.duplicate_slot, "tool", "plus", 112),
                 None,
                 ("Remove", self.clear_slot, "toolx", "minus", 98))
        for it in items:
            if it is None:
                tk.Frame(frame, bg=T.BORDER, width=1, height=22).pack(side="left", padx=(6, 6))
                continue
            label, fn, kind, icon, bw = it
            Btn(frame, label, lambda fn=fn: self._popup_action(fn, idx), kind=kind, icon=icon,
                bg=T.CARD, width=bw, height=34, pill=True).pack(
                side="left", padx=(0 if label == "Edit" else 2, 0))
        frame.update_idletasks()
        fw, fh = frame.winfo_reqwidth(), frame.winfo_reqheight()
        padx, pady = 8, 7
        pw, ph = fw + 2 * padx, fh + 2 * pady
        card, halo = smooth.floating_card(pw, ph, T.CARD, T._mix(T.CARD, T.TEXT, 0.12),
                                          radius=ph // 2)
        cw, ch = self.cv.winfo_width(), self.cv.winfo_height()
        px = min(max(x - pw / 2, 6), max(6, cw - pw - 6))
        py = y - w / 2 - ph - 10                   # above the circle...
        if py < 6:
            py = y + w / 2 + 10                    # ...or below if there's no room
        py = min(py, max(6, ch - ph - 6))
        self._popup_img = card
        self.popup = frame
        self.cv.create_image(px - halo, py - halo, anchor="nw", image=card, tags="popup")
        self.cv.create_window(px + padx, py + pady, anchor="nw", window=frame, tags="popup")

    def close_popup(self):
        """Remove the popup and the selection ring, if there are any."""
        if self.popup is not None:
            self.cv.delete("popup")
            self.popup.destroy()
            self.popup = None
        self.cv.delete("selected")
        self.selected = None

    def _popup_action(self, fn, idx):
        """Close the popup, then run the action that was chosen."""
        self.close_popup()
        fn(idx)

    # ---- adding images ------------------------------------------------------
    @not_while_busy
    def choose_images(self, start=None):
        """Open the file picker (several files allowed) and add what was chosen, starting at
        circle ``start``.
        """
        paths = filedialog.askopenfilenames(
            title="Choose images", initialdir=self._dir("image_dir"),
            filetypes=[("Images", " ".join(f"*{e}" for e in IMG_EXTS)), ("All files", "*.*")])
        if not paths:
            return
        paths = list(self.tk.splitlist(paths))
        self.settings["image_dir"] = os.path.dirname(paths[0])
        self.add_images(paths, start)

    def _drop_glow(self, event):
        """Files are being held over the sheet: outline it so it is clear they can be dropped."""
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        self.cv.delete("glow")
        self.cv.create_rectangle(4, 4, w - 4, h - 4, outline=T.TEAL, width=4, dash=(10, 6),
                                 tags="glow")
        return event.action

    def _drop_unglow(self, event):
        self.cv.delete("glow")
        return event.action

    def on_drop(self, event):
        """Image files were dropped onto the sheet: add them, starting at the circle they
        landed on.
        """
        self.cv.delete("glow")
        paths = list(self.tk.splitlist(event.data))
        x = event.x_root - self.cv.winfo_rootx()
        y = event.y_root - self.cv.winfo_rooty()
        self.close_popup()
        self.add_images(paths, self.hit(x, y))

    @not_while_busy
    def add_images(self, paths, start=None):
        """Crop each image in turn and place it on the next free circles."""
        paths = [p for p in paths if p.lower().endswith(IMG_EXTS)]
        if not paths:
            self.set_status("No image files found")
            return
        p = self._params()
        n = self._n()
        free_now = n - sum(1 for k in self.slots if k < n)
        if free_now <= 0:
            messagebox.showinfo(
                "The sheet is full!",
                "Every spot is taken, I looked everywhere!\n\nClear a pin, or pick a "
                "different paper or pin size.")
            return
        if len(paths) > free_now:
            if not messagebox.askokcancel(
                    "Squeak! Too many images",
                    f"You picked {len(paths)} images but only {free_now} spot"
                    f"{' is' if free_now == 1 else 's are'} free.\n\n"
                    f"Is it okay if I only add the first {free_now}?",
                    ok="Okay, add them", cancel="Go back"):
                return
            paths = paths[:free_now]
        pushed = False
        placed = 0
        total = len(paths)
        # Crop the images one at a time. The first goes on the circle that was clicked, the
        # following ones on the next free circles in reading order.
        for j, path in enumerate(paths, 1):
            occupied = {k for k in self.slots if k < n}
            free = n - len(occupied)
            if free <= 0:
                left = total - j + 1
                messagebox.showinfo(
                    "The sheet is full!",
                    f"Oh no, the sheet got full! {left} image"
                    f"{'s' if left != 1 else ''} didn't fit.")
                break
            try:
                source = self._run_busy(lambda path=path: load_source(path), "loading_image")
            except Exception as ex:  # noqa: BLE001
                messagebox.showerror(
                    "Hmm, I can't read that",
                    f"I couldn't open this picture:\n{os.path.basename(path)}\n\n{ex}")
                continue
            title = f"Crop image {j} of {total}" if total > 1 else "Crop image"
            dlg = CropDialog(self, source, p, max_copies=free, title=title, batch=(j, total))
            self.wait_window(dlg)
            if dlg.stop:
                break
            if dlg.result is None:
                continue
            zoom, cx, cy, angle, copies, flip, ring, filt = dlg.result
            if start is not None and start not in occupied:
                s, start = start, None
            else:
                s = first_free(n, occupied)
            # One undo step for the whole batch, no matter how many images were added.
            if not pushed:
                self._push_undo()
                pushed = True
            for i in fill_order(n, occupied, s, copies):
                self.slots[i] = Art(source, zoom, cx, cy, angle, flip, ring, filt)
            placed += copies
            self.redraw()
        if placed:
            self.set_status(f"Added {placed} pin{'s' if placed != 1 else ''}")
            self.toasts.show("added", n=placed, s="s" if placed != 1 else "")

    @not_while_busy
    def modify_slot(self, idx):
        """Re-open the crop window for an image that is already on the sheet."""
        art = self.slots.get(idx)
        if art is None:
            return
        p = self._params()
        dlg = CropDialog(self, art.source, p, max_copies=0, art=art, title="Edit pin")
        self.wait_window(dlg)
        if dlg.result is not None:
            self._push_undo()
            art.zoom, art.cx, art.cy, art.angle = dlg.result[:4]
            art.flip = dlg.result[5]
            art.ring = dlg.result[6]
            art.filter = dlg.result[7]
            self.schedule_redraw()

    def _preview_pool(self):
        """Every pin on the sheet that could go in a preview: ([(label, Art)], [slot indexes])."""
        n = self._n()
        idxs = sorted(i for i in self.slots if i < n)
        return [(f"Pin {i + 1}", self.slots[i]) for i in idxs], idxs

    def preview_slot(self, idx):
        """Show one pin (and, if wanted, more of them) in a realistic scene."""
        pool, idxs = self._preview_pool()
        if idx in idxs:
            Screen.open(self, PreviewDialog, pool, [idxs.index(idx)], self._params(), single=True)

    def preview_many(self):
        """Show every pin on the sheet (up to ten) as one bundle."""
        pool, idxs = self._preview_pool()
        if not pool:
            messagebox.showinfo("Preview pins", "Add at least one image to a pin first.", parent=self)
            return
        Screen.open(self, PreviewSetup, pool, self._params())

    def _preview_title(self):
        return ""

    # ---- copy, duplicate, paste -------------------------------------------
    def _typing(self):
        """True while the person is typing in a text field (letters then belong to the field)."""
        try:
            return isinstance(self.focus_get(), (tk.Entry, ttk.Entry, ttk.Spinbox, ttk.Combobox))
        except (KeyError, tk.TclError):
            return False

    def _plain_key(self, fn):
        """A key with no Ctrl: only in the editor, with no page open and not while typing."""
        if (self.screen != "editor" or self._busy or self._typing()
                or getattr(self, "_screen", None) is not None):
            return None
        fn()
        return "break"

    def _pin_target(self):
        """The pin the keys act on: the one under the mouse, else the selected one."""
        idx = self.hover if self.hover in self.slots else self.selected
        return idx if idx in self.slots else None

    def _first_free(self, prefer=None):
        """An empty circle on the sheet: ``prefer`` if it is empty, else the first one."""
        n = self._n()
        if prefer is not None and prefer < n and prefer not in self.slots:
            return prefer
        return next((i for i in range(n) if i not in self.slots), None)

    def edit_pin_key(self):
        """Enter: crop / edit the pin under the mouse."""
        idx = self._pin_target()
        if idx is not None:
            self.close_popup()
            self.modify_slot(idx)

    def preview_pin_key(self):
        """P: preview the pin under the mouse."""
        idx = self._pin_target()
        if idx is not None:
            self.close_popup()
            self.preview_slot(idx)

    def copy_pin(self):
        """Ctrl+C / Copy: remember the ticked pins (or the pin under the mouse); Ctrl+V /
        Paste puts them into empty circles.
        """
        if self.select_mode and self.checked:
            idxs = sorted(i for i in self.checked if i in self.slots)
        else:
            t = self._pin_target()
            idxs = [] if t is None else [t]
        if not idxs:
            return
        self._clip = [self.slots[i].copy() for i in idxs]
        k = len(idxs)
        self.toasts.show(f"{k} pin{'s' if k != 1 else ''} copied",
                         body=f"Paste {'them' if k != 1 else 'it'} into empty spots with "
                              f"{MOD_LABEL}+V or the Paste button.")
        if self.select_mode:
            self._update_sel_ui()

    def paste_pin(self):
        """Ctrl+V / Paste: fill the empty circles, in order, with the copied pins."""
        if not self._clip:
            return
        free = [i for i in range(self._n()) if i not in self.slots]
        if len(self._clip) == 1 and self.hover in free:
            free = [self.hover]                     # one pin goes where the mouse is
        if not free:
            self.toasts.show("No empty spot", body="Every circle on this sheet is taken.")
            return
        put = list(zip(free, self._clip))
        self.close_popup()
        self._push_undo()
        for i, art in put:
            self.slots[i] = art.copy()
        self.schedule_redraw()
        k, total = len(put), len(self._clip)
        body = "Undo takes them back." if k == total else (
            f"Only {k} of {total} fit: the sheet is full.")
        self.toasts.show(f"{k} pin{'s' if k != 1 else ''} pasted", body=body,
                         action=("Undo", self.undo))

    def duplicate_pin(self):
        """Ctrl+D: copy the pin under the mouse into the next empty circle."""
        idx = self._pin_target()
        if idx is not None:
            self.duplicate_slot(idx)

    def duplicate_slot(self, idx):
        """Copy the pin in circle ``idx`` into the first empty circle."""
        if idx in self.slots:
            self._add_copy(self.slots[idx].copy(), None)

    def _add_copy(self, art, prefer):
        spot = self._first_free(prefer)
        if spot is None:
            self.toasts.show("No empty spot", body="Every circle on this sheet is taken.")
            return
        self.close_popup()
        self._push_undo()
        self.slots[spot] = art.copy()
        self.schedule_redraw()
        self.toasts.show(f"Pin copied to spot {spot + 1}", body="Undo takes it back.",
                         action=("Undo", self.undo))

    # ---- ticking several pins to delete them -----------------------------
    def toggle_select_mode(self):
        """Select pins on / off. While on, a click ticks a pin instead of opening its box."""
        self.select_mode = not self.select_mode
        self.checked.clear()

        self.close_popup()
        self.btn_select.text = "Done" if self.select_mode else "Select pins"
        self.btn_select.kind = "accent" if self.select_mode else "soft"
        self.btn_select._paint()
        if self.select_mode:
            self.sel_bar.pack(fill="x", pady=(10, 0), after=self.stat_row)
        else:
            self.sel_bar.pack_forget()
        self._selection_changed()

    def select_all_pins(self):
        """Ctrl+A / All: tick every pin on the sheet."""
        if not self.select_mode:
            self.toggle_select_mode()
        n = self._n()
        self.checked = {i for i in self.slots if i < n}
        self._selection_changed()

    def select_none_pins(self):
        """None: un-tick every pin."""
        self.checked.clear()
        self._selection_changed()

    def _update_sel_ui(self):
        """Counts on the selection panel: how many are ticked, what Copy / Paste / Delete do."""
        k, c = len(self.checked), len(self._clip or ())
        self.sel_lbl.config(text=f"{k} selected" if k else "Click pins to select them")
        for btn, text, on in ((self.btn_copy_sel, f"Copy ({k})" if k else "Copy", k > 0),
                              (self.btn_paste_sel, f"Paste ({c})" if c else "Paste", c > 0),
                              (self.btn_del_sel, f"Delete ({k})" if k else "Delete", k > 0)):
            btn.text = text
            btn.configure(state="normal" if on else "disabled")

    def _selection_changed(self):
        self._update_sel_ui()
        self.schedule_redraw()

    def delete_checked(self):
        """Remove every ticked pin in one undoable step."""
        gone_idx = sorted(i for i in self.checked if i in self.slots)
        if not gone_idx:
            self.bell()
            return
        self._push_undo()
        gone = [(self.slots.pop(i), self._circle_box(i)[:2]) for i in gone_idx] if self.geo else []
        for i in gone_idx:
            self.slots.pop(i, None)
        self.checked.clear()
        self._selection_changed()
        self._redraw_then_fade(gone)
        k = len(gone_idx)
        self.toasts.show(f"{k} pin{'s' if k != 1 else ''} removed", body="Undo brings them back.",
                         action=("Undo", self.undo))

    def open_help(self):
        """Help / F1: the list of keyboard shortcuts."""
        self.close_popup()
        Screen.open(self, HelpScreen)

    def clear_slot(self, idx):
        """Remove the image from one circle (can be undone)."""
        if idx in self.slots:
            self._push_undo()
            gone = [(self.slots.pop(idx), self._circle_box(idx)[:2])] if self.geo else []
            self._redraw_then_fade(gone)
            self.toasts.show("cleared_one", action=("Undo", self.undo))

    @not_while_busy
    def clear_all(self):
        """Remove every image (can be undone)."""
        if self._filled():
            self.close_popup()
            self._push_undo()
            n = self._n()
            gone = [(a, self._circle_box(i)[:2]) for i, a in self.slots.items()
                    if i < n] if self.geo else []
            self.slots.clear()
            self._redraw_then_fade(gone)
            self.set_status(f"Cleared all images — {MOD_LABEL}+Z to undo")
            self.toasts.show("cleared_all", action=("Undo", self.undo))

    # ---- drawing -----------------------------------------------------------
    def schedule_redraw(self):
        """Redraw soon, not right now. Several quick changes in a row (like dragging a slider)
        then cause just one redraw.
        """
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(50, self.redraw)

    def _preview_image(self, art, p, s):
        """The preview picture for one pin, cut to the pin's shape. Cached, because making it is the slow part of
        drawing the sheet.
        """
        key = self._preview_key(art, p, s)
        ph = self._image_cache.get(key)
        if ph is None:
            if len(self._image_cache) > 400:
                self._image_cache.clear()
                self._pil_cache.clear()
            im = render_art(art, p["w"], s, small=True, h_mm=p["h"],
                            face=(p["shape"], p["fw"], p["fh"])).convert("RGBA")
            im.putalpha(mask(p["shape"], im.size[0], im.size[1]))
            ph = ImageTk.PhotoImage(im)
            self._image_cache[key] = ph
            self._pil_cache[key] = im
        return ph

    @staticmethod
    def _preview_key(art, p, s):
        """What a cached preview picture is filed under."""
        return (art.key(), p["shape"], round(p["w"], 2), round(p["h"], 2),
                round(p["fw"], 2), round(p["fh"], 2), round(s, 3))

    def redraw(self):
        """Draw the whole sheet preview: paper, empty circles, images, guides, crop ticks and
        low-resolution warnings.
        """
        if self._after:
            self.after_cancel(self._after)
        self._after = None
        self.close_popup()
        p = self.compute()
        L = self.layout
        W, H = L["page_w"], L["page_h"]
        if self.select_mode:                     # undo / redo / removal may have emptied ticked spots
            self.checked = {i for i in self.checked if i in self.slots and i < len(L["points"])}
            self._update_sel_ui()
        cv = self.cv
        cv.delete("all")
        self.hover = None
        cw, ch = max(cv.winfo_width(), 50), max(cv.winfo_height(), 50)
        # Scale the sheet to fit the window (keeping its shape, with a 20 px margin all
        # round). s = screen pixels per mm; (ox, oy) = where the paper's corner lands.
        fit = self._fit = min((cw - 40) / W, (ch - 40) / H)
        self._zoom = max(1.0, min(self._zoom, self._max_zoom(p["d"])))
        s = fit * self._zoom
        self._pan = self._clamp_pan(*self._pan, W * s, H * s, cw, ch)
        ox, oy = (cw - W * s) / 2 + self._pan[0], (ch - H * s) / 2 + self._pan[1]
        self.geo = (s, ox, oy, p)

        # A soft three-layer shadow behind the paper.
        for off, col in ((6, T.SHADOW_A), (4, T.SHADOW), (2, T.SHADOW_C)):
            cv.create_rectangle(ox + off, oy + off, ox + W * s + off, oy + H * s + off,
                                fill=col, outline="")
        cv.create_rectangle(ox, oy, ox + W * s, oy + H * s, fill=T.PAPER, outline=T.PAPER_EDGE)

        w, hh = p["w"] * s, p["h"] * s
        face = p["fw"] < p["w"] - 0.01 and p["fh"] < p["h"] - 0.01
        tick, off = min(2.0, BADGE_GAP * 0.6) * s, 0.4 * s
        guides = self.v_guides.get()
        low = 0
        for i, (cx, cy) in enumerate(L["points"]):
            x, y = ox + cx * s, oy + cy * s
            art = self.slots.get(i)
            if art is not None and self._ppi(art, p) < LOW_PPI:
                low += 1
            # Circles scrolled out of view are not drawn at all (zoomed in, that is most).
            if x + w / 2 + 30 < 0 or x - w / 2 - 30 > cw or y + hh / 2 + 30 < 0 \
                    or y - hh / 2 - 30 > ch:
                continue
            if i in self._hide:                  # its picture is gliding in: just the rim
                self._pin_item(cv, x, y, w, outline=T.PIN_EDGE)
                continue
            # An empty circle: a dashed outline with a plus sign in the middle.
            if art is None:
                self._pin_item(cv, x, y, w,
                               outline=T.EMPTY_LINE, dash=(4, 4), fill=T.EMPTY_FILL)
                a = min(w, hh) * 0.10
                cv.create_line(x - a, y, x + a, y, fill=T.EMPTY_PLUS, width=2, capstyle="round")
                cv.create_line(x, y - a, x, y + a, fill=T.EMPTY_PLUS, width=2, capstyle="round")
                continue
            # A filled circle: the image, its outline, the safe-area ring, then four crop
            # ticks.
            cv.create_image(x, y, image=self._preview_image(art, p, s))
            self._pin_item(cv, x, y, w, outline=T.PIN_EDGE)
            if guides and face:
                gp = canvas_points(p["shape"], p["fw"], p["fh"], x, y, s)
                # a dark line with white dashes over it: it shows on light and dark pictures alike
                cv.create_polygon(gp, outline="#1d1d22", width=4, fill="")
                cv.create_polygon(gp, outline="white", width=2, dash=(8, 6), fill="")
            for (x1, y1, x2, y2) in ((x, y - hh / 2 - off, x, y - hh / 2 - off - tick),
                                      (x, y + hh / 2 + off, x, y + hh / 2 + off + tick),
                                      (x - w / 2 - off, y, x - w / 2 - off - tick, y),
                                      (x + w / 2 + off, y, x + w / 2 + off + tick, y)):
                cv.create_line(x1, y1, x2, y2, fill=T.TICK)
            if self.select_mode:
                on = i in self.checked
                if on:
                    self._pin_item(cv, x, y, w, outline=T.TEAL, width=4)
                r = max(8, min(w, hh) * 0.11)
                bx, by = x - w * 0.34, y - hh * 0.34
                cv.create_oval(bx - r, by - r, bx + r, by + r, width=2,
                               fill=T.TEAL if on else "white", outline=T.TEAL if on else T.TEXT)
                if on:
                    cv.create_line(bx - r * .45, by, bx - r * .1, by + r * .4, bx + r * .5, by - r * .4,
                                   fill="white", width=max(2, int(r * .22)), capstyle="round",
                                   joinstyle="round")
            # A small orange "!" in the corner of images that would print soft.
            if self._ppi(art, p) < LOW_PPI:
                r = max(6, min(w, hh) * 0.09)
                bx, by = x + w * 0.34, y - hh * 0.34
                cv.create_oval(bx - r, by - r, bx + r, by + r, fill=T.WARN, outline="white")
                cv.create_text(bx, by, text="!", fill="white",
                               font=(self.base_font[0], max(7, int(r * 1.2)), "bold"))

        self._draw_zoom_pill(cw, ch)
        self._draw_hud()
        self._sync_zoom_bar()
        self._sync_undo_buttons()
        n, filled = self._n(), self._filled()
        self._draw_page_label(p, n, filled)
        self._update_stats(L, n, filled, low)
        if n == 0:
            cv.create_text(cw / 2, ch / 2, fill=T.ERR,
                           text="Pin doesn't fit on this paper — choose a smaller size.")

    # ---- zoom and pan -------------------------------------------------------
    @staticmethod
    def _ppi(art, p):
        """The print resolution of ``art`` on the pin described by ``p``."""
        return art.ppi(p["w"], p["w"] / p["h"])

    def _max_zoom(self, d):
        """How far the sheet may be zoomed: a pin at most about 700 px wide, never over 8x."""
        return max(1.0, min(8.0, 700 / max(d * self._fit, 1e-6)))

    @staticmethod
    def _clamp_pan(px, py, pw, ph, cw, ch):
        """Keep the sheet in reach: it can slide until its edge is 20 px from the window's
        edge, and sits centred when it is smaller than the window.
        """
        lx, ly = max(0.0, (pw - cw) / 2 + 20), max(0.0, (ph - ch) / 2 + 20)
        return max(-lx, min(lx, px)), max(-ly, min(ly, py))

    def _redraw_soon(self):
        """Redraw as soon as the mouse events queued so far are handled (several wheel clicks
        then cost one redraw).
        """
        if self._view_job is None:
            self._view_job = self.after_idle(self._view_redraw)

    def _view_redraw(self):
        """Run the redraw asked for by _redraw_soon."""
        self._view_job = None
        if self.screen == "editor":
            self.redraw()

    def _zoom_to(self, z, x=None, y=None):
        """Zoom to ``z`` (1 = the whole sheet), keeping the spot at (x, y) under the mouse."""
        if not self.geo or not self.layout:
            return
        s0, ox0, oy0, p = self.geo
        cw, ch = max(self.cv.winfo_width(), 50), max(self.cv.winfo_height(), 50)
        x = cw / 2 if x is None else x
        y = ch / 2 if y is None else y
        z = max(1.0, min(z, self._max_zoom(p["d"])))
        if abs(z - self._zoom) < 1e-3:
            return
        W, H = self.layout["page_w"], self.layout["page_h"]
        mx, my = (x - ox0) / s0, (y - oy0) / s0                 # that spot, in millimetres
        s1 = self._fit * z
        px = x - mx * s1 - (cw - W * s1) / 2
        py = y - my * s1 - (ch - H * s1) / 2
        self._zoom = z
        self._pan = self._clamp_pan(px, py, W * s1, H * s1, cw, ch)
        self._hud_show()
        self._redraw_soon()

    def zoom_by(self, factor):
        """Ctrl +  /  Ctrl -  : zoom around the middle of the window."""
        self._zoom_to(self._zoom * factor)

    def reset_view(self):
        """Ctrl 0, or a click on the zoom pill: the whole sheet in view again."""
        if self._zoom != 1.0 or self._pan != (0.0, 0.0):
            self._zoom, self._pan = 1.0, (0.0, 0.0)
            self._hud_show()
            self._redraw_soon()

    def on_wheel(self, e, direction=None):
        """Ctrl + wheel zooms at the mouse. Zoomed in, the wheel alone slides the sheet up and
        down, and Shift + wheel slides it sideways.
        """
        if self._busy or self._dragging or not self.geo:
            return "break"
        if direction is None:
            direction = 1 if e.delta > 0 else -1
        if e.state & 0x4 or (MOD == "Command" and e.state & 0x8):
            self._zoom_to(self._zoom * (1.2 if direction > 0 else 1 / 1.2), e.x, e.y)
        elif self._zoom > 1.001:
            step = 70 * direction
            px, py = self._pan
            self._pan = (px + step, py) if e.state & 0x1 else (px, py + step)
            self._redraw_soon()           # redraw() puts the pan back in range if need be
        return "break"

    def _focus_canvas(self, _e=None):
        """So the Space bar reaches the sheet (unless the person is typing somewhere)."""
        try:
            if not isinstance(self.focus_get(), (tk.Entry, ttk.Entry, ttk.Spinbox,
                                                 ttk.Combobox)):
                self.cv.focus_set()
        except KeyError:
            pass

    def _space_down(self, _e=None):
        """Space held: the next drag on the sheet moves the sheet."""
        if self._space_job is not None:           # key auto-repeat sends release + press
            self.after_cancel(self._space_job)
            self._space_job = None
        if not self._space and not self._dragging:
            self._space = True
            self._set_hover(None)
            self.cv.config(cursor="fleur")
        return "break"

    def _space_up(self, _e=None):
        """Space let go (after a pause, so auto-repeat doesn't count)."""
        self._space_job = self.after(40, self._space_end)
        return "break"

    def _space_end(self):
        """Space really is up."""
        self._space_job, self._space = None, False
        if not self._panning:
            self.cv.config(cursor="")

    def _pan_start(self, e):
        """Grab the sheet."""
        self._panning = (e.x, e.y) + self._pan
        self.close_popup()
        self.cv.config(cursor="fleur")

    def _pan_move(self, e):
        """Slide the sheet with the mouse."""
        if not self._panning:
            return
        x0, y0, px, py = self._panning
        self._pan = (px + e.x - x0, py + e.y - y0)
        self._redraw_soon()

    def _pan_end(self, _e=None):
        """Let go of the sheet."""
        self._panning = None
        self.cv.config(cursor="fleur" if self._space else "")

    def _draw_zoom_pill(self, cw, ch):
        """A small pill in the corner while zoomed in: the zoom, and a click fits the sheet."""
        self._pill_box = None
        if self._zoom <= 1.001:
            return
        t = self.cv.create_text(
            24, ch - 22, anchor="sw", fill=T.TEXT, font=(self.base_font[0], 9), tags="pill",
            text="Ctrl + drag to move   ·   click here to fit")
        x1, y1, x2, y2 = self.cv.bbox(t)
        box = (x1 - 12, y1 - 6, x2 + 12, y2 + 6)
        r = self.cv.create_rectangle(*box, fill=T.CARD, outline=T.BORDER, tags="pill")
        self.cv.tag_lower(r, t)
        self._pill_box = box

    # ---- zoom bar and zoom HUD ------------------------------------------------
    HUD_HOLD, HUD_FADE = 0.75, 0.35          # seconds the zoom HUD stays, then fades

    def _build_select_bar(self, parent):
        """The bar above the sheet while ticking pins: a count, All / None, then Copy, Paste,
        Delete and Done. Hidden until Select pins is pressed.
        """
        edge = self.sel_bar = tk.Frame(parent, bg=T.BORDER)
        bar = tk.Frame(edge, bg=T.CARD)
        bar.pack(fill="x", padx=1, pady=1)
        row = tk.Frame(bar, bg=T.CARD)
        row.pack(fill="x", padx=10, pady=8)
        self.sel_lbl = tk.Label(row, bg=T.CARD, fg=T.TEXT, font=(self.base_font[0], 10, "bold"))
        self.sel_lbl.pack(side="left", padx=(4, 10))
        Btn(row, "All", self.select_all_pins, kind="tool", bg=T.CARD, height=32, width=46,
            pill=True).pack(side="left")
        Btn(row, "None", self.select_none_pins, kind="tool", bg=T.CARD, height=32, width=56,
            pill=True).pack(side="left", padx=(2, 0))
        Btn(row, "Done", self.toggle_select_mode, kind="accent", icon="check", bg=T.CARD,
            height=32, width=84, pill=True).pack(side="right")
        self.btn_del_sel = Btn(row, "Delete", self.delete_checked, kind="toolx", icon="minus",
                               bg=T.CARD, height=32, width=104, pill=True)
        self.btn_del_sel.pack(side="right", padx=(0, 6))
        tk.Frame(row, bg=T.BORDER, width=1, height=20).pack(side="right", padx=8)
        self.btn_paste_sel = Btn(row, "Paste", self.paste_pin, kind="tool", icon="image",
                                 bg=T.CARD, height=32, width=96, pill=True)
        self.btn_paste_sel.pack(side="right")
        self.btn_copy_sel = Btn(row, "Copy", self.copy_pin, kind="tool", icon="plus", bg=T.CARD,
                                height=32, width=88, pill=True)
        self.btn_copy_sel.pack(side="right", padx=(0, 2))

    def _build_sheet_bar(self, parent):
        """A slim row above the sheet: which page is open on the left, undo and redo on the
        right (where the eye already is when working on the sheet).
        """
        fam = self.base_font[0]
        bar = tk.Frame(parent, bg=T.BG)
        bar.pack(fill="x", pady=(10, 0))
        self.page_lbl = tk.Label(bar, bg=T.BG, fg=T.TEXT, font=(fam, 11, "bold"))
        self.page_lbl.pack(side="left")
        self.page_sub = tk.Label(bar, bg=T.BG, fg=T.MUTED, font=(fam, 10))
        self.page_sub.pack(side="left", padx=(10, 0))
        # Undo and Redo sit in the middle above the sheet, as labelled pills
        mid = tk.Frame(bar, bg=T.BG)
        mid.place(relx=0.5, rely=0.5, anchor="center")
        self.btn_undo = PillButton(mid, "undo", self.undo, f"Undo  ({MOD_LABEL}+Z)",
                                   on_tip=self._tip)
        self.btn_undo.pack(side="left")
        self.btn_redo = PillButton(mid, "redo", self.redo, f"Redo  ({MOD_LABEL}+Y)",
                                   on_tip=self._tip)
        self.btn_redo.pack(side="left", padx=(8, 0))
        bar.configure(height=PillButton.H + 2)
        bar.pack_propagate(False)

    def _sync_page_label(self, p=None, n=None, filled=None):
        """Write the open page's name and pin above the sheet."""
        lbl = getattr(self, "page_lbl", None)
        if lbl is None or not self.pages:
            return
        p = p or self._params()
        n = len(self._layout_for(p)["points"]) if n is None else n
        filled = len([k for k in self.slots if k < n]) if filled is None else filled
        lbl.config(text=self.pages[self.page_i]["name"])
        self.page_sub.config(text=self.page_detail(self.page_i, p, n, filled))

    def _build_zoom_bar(self, parent):
        """The strip under the sheet: a hint on the left; on the right  -  [slider] +  100%  Fit.
        The slider works on a log scale, so every step feels the same size.
        """
        bar = self.zoom_row = tk.Frame(parent, bg=T.CARD)
        bar.pack(side="right")
        tk.Frame(parent, bg=T.BORDER, width=1, height=34).pack(side="right", padx=(10, 14))
        fam = self.base_font[0]
        Toggle(bar, self.v_guides, bg=T.CARD).pack(side="left")
        tk.Label(bar, text="Safe area", bg=T.CARD, fg=T.TEXT, font=(fam, 10)).pack(
            side="left", padx=(6, 22))

        def step_btn(text, cmd):
            lbl = tk.Label(bar, text=text, bg=T.CARD, fg=T.TEAL, cursor="hand2", width=2,
                           font=(fam, 14, "bold"))
            lbl.bind("<Button-1>", lambda e: cmd())
            lbl.bind("<Enter>", lambda e: lbl.config(fg=T.PETROL))
            lbl.bind("<Leave>", lambda e: lbl.config(fg=T.TEAL))
            return lbl

        Btn(bar, "Fit", self.reset_view, kind="soft", bg=T.CARD, height=32, width=52,
            pill=True).pack(side="right")
        self.zoom_lbl = tk.Label(bar, text="100%", bg=T.CARD, fg=T.TEXT, width=6, anchor="e",
                                 font=(fam, 10, "bold"))
        self.zoom_lbl.pack(side="right", padx=(0, 8))
        step_btn("+", lambda: self.zoom_by(1.25)).pack(side="right")
        self.zoom_var = tk.DoubleVar(value=0.0)
        self._zoom_sync = False
        self.zoom_slider = FlatSlider(bar, self.zoom_var, 0.0, 1.0, snaps=(0.0,), snap_tol=0.05,
                                      bg=T.CARD)
        self.zoom_slider.config(width=200)
        self.zoom_slider.pack(side="right")
        step_btn("\u2212", lambda: self.zoom_by(0.8)).pack(side="right")
        self.zoom_var.trace_add("write", lambda *_: self._zoom_slid())

    def _zoom_slid(self):
        """The person moved the zoom slider: zoom around the middle of the sheet view."""
        if self._zoom_sync or self.screen != "editor":
            return
        try:
            self._zoom_to(2.0 ** self.zoom_var.get())
        except tk.TclError:
            pass

    def _sync_zoom_bar(self):
        """Show the current zoom on the slider and its percentage; the slider's far end is the
        most this pin size may be zoomed.
        """
        if not self.geo:
            return
        hi = max(0.05, math.log2(self._max_zoom(self.geo[3]["d"])))
        self._zoom_sync = True
        try:
            self.zoom_slider.hi = hi
            self.zoom_var.set(math.log2(max(self._zoom, 1.0)))
            self.zoom_slider._draw()
            self.zoom_lbl.config(text=f"{round(self._zoom * 100)}%")
        finally:
            self._zoom_sync = False

    def _hud_show(self):
        """Pop the zoom HUD up (or keep it up a little longer)."""
        self._hud_t0 = time.monotonic()
        if self._hud_job is None:
            self._hud_tick()

    def _hud_tick(self):
        """Redraw the HUD, fading it, until it has gone."""
        self._hud_job = None
        if self.screen != "editor":
            return
        if self._draw_hud():
            self._hud_job = self.after(30, self._hud_tick)

    def _draw_page_label(self, p, n, filled):
        """Refresh the page label above the sheet and, while the page is empty, show a pill on
        the sheet saying how to start.
        """
        cv = self.cv
        cv.delete("pagelbl")
        self._sync_page_label(p, n, filled)
        if n == 0:
            return
        cw, ch = max(cv.winfo_width(), 50), max(cv.winfo_height(), 50)
        fam = self.base_font[0]

        def pill(x, y, text, anchor, weight="normal", fg=T.TEXT):
            t = cv.create_text(x, y, text=text, anchor=anchor, fill=fg, tags="pagelbl",
                               font=(fam, 10, weight))
            x0, y0, x1, y1 = cv.bbox(t)
            box = round_rect(cv, x0 - 12, y0 - 6, x1 + 12, y1 + 6, 12, tags="pagelbl",
                             fill=T.CARD, outline=T.BORDER)
            cv.tag_lower(box, t)

        if filled == 0 and not self.select_mode:
            hint = "Click a circle to add a picture"
            if DND_FILES:
                hint += "  ·  or drop image files here"
            pill(cw / 2, ch - 26, hint, "center", fg=T.MUTED)

    def _draw_hud(self):
        """A rounded zoom readout at the top of the sheet view that fades after a moment.
        Returns True while it is still showing.
        """
        cv = self.cv
        cv.delete("hud")
        age = time.monotonic() - self._hud_t0
        if age >= self.HUD_HOLD + self.HUD_FADE:
            return False
        f = max(0.0, (age - self.HUD_HOLD) / self.HUD_FADE)
        f = f * f * (3 - 2 * f)
        bg = cv.cget("bg")
        cx = max(cv.winfo_width(), 50) / 2
        t = cv.create_text(cx, 34, text=f"{round(self._zoom * 100)}%", tags="hud",
                           fill=T._mix(T.TEXT, bg, f), font=("Georgia", 15, "bold"))
        x0, y0, x1, y1 = cv.bbox(t)
        box = round_rect(cv, x0 - 16, y0 - 7, x1 + 16, y1 + 7, 13, tags="hud",
                         fill=T._mix(T.CARD, bg, f), outline=T._mix(T.BORDER, bg, f))
        cv.tag_lower(box, t)
        return True

    # ---- quiet animations ---------------------------------------------------
    def _stop_anim(self):
        """End any glide or fade at once (the sheet is redrawn in its final state)."""
        self._anim_id += 1
        self.cv.delete("anim", "fade")
        if self._hide:
            self._hide = set()
            self._anim_refs = []
            self.redraw()

    def _glide(self, moves, hidden):
        """Pins glide to their new circles. ``moves`` is [(art, (x, y) from, (x, y) to)] in
        canvas pixels; the circles in ``hidden`` are drawn bare until the glide ends.
        """
        if not self.geo:
            self.schedule_redraw()
            return
        self._anim_id += 1
        token = self._anim_id
        self._hide = set(hidden)
        self.redraw()
        s, ox, oy, p = self.geo
        w = p["w"] * s
        items = []
        for art, a, b in moves:
            ph = self._preview_image(art, p, s)
            pic = self.cv.create_image(a[0], a[1], image=ph, tags="anim")
            ring = self._pin_item(self.cv, a[0], a[1], w, outline=T.PIN_EDGE, tags="anim")
            items.append((pic, ring, a, b, ph))
        self._anim_refs = [i[4] for i in items]
        steps = 10

        def frame(k):
            if token != self._anim_id:
                return                          # a newer animation took over
            e = 1 - (1 - k / steps) ** 3        # eases out: quick start, soft landing
            for pic, ring, a, b, _ph in items:
                x, y = a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e
                self.cv.coords(pic, x, y)
                self.cv.coords(ring, *self._poly(x, y, w))
            if k < steps:
                self.after(15, frame, k + 1)
            else:
                self._hide = set()
                self._anim_refs = []
                self.redraw()

        frame(1)

    def _redraw_then_fade(self, gone):
        """Redraw now, with the pins in ``gone`` [(art, (x, y))] already removed, then let
        copies of them fade away on top.
        """
        if not gone or not self.geo:
            self.schedule_redraw()
            return
        self.redraw()
        s, ox, oy, p = self.geo
        cw, ch = self.cv.winfo_width(), self.cv.winfo_height()
        w, hh = p["w"] * s, p["h"] * s
        bases = []
        for art, (x, y) in gone[:60]:
            if x + w / 2 < 0 or x - w / 2 > cw or y + hh / 2 < 0 or y - hh / 2 > ch:
                continue
            self._preview_image(art, p, s)
            im = self._pil_cache.get(self._preview_key(art, p, s))
            if im is not None:
                bases.append((im, self.cv.create_image(x, y, tags="fade")))
        if not bases:
            return
        self._anim_id += 1
        token = self._anim_id
        steps = 6
        refs = []

        def frame(k):
            if token != self._anim_id:
                self.cv.delete("fade")
                return
            refs.clear()
            f = 1 - k / steps
            for im, item in bases:
                a = im.getchannel("A").point(lambda v, f=f: int(v * f))
                frame_im = im.copy()
                frame_im.putalpha(a)
                f2 = 1 - 0.14 * k / steps
                ph = ImageTk.PhotoImage(frame_im.resize(
                    (max(2, int(im.size[0] * f2)), max(2, int(im.size[1] * f2))), Image.BILINEAR))
                refs.append(ph)
                self.cv.itemconfig(item, image=ph)
            if k < steps:
                self.after(22, frame, k + 1)
            else:
                self.cv.delete("fade")

        frame(1)

    def _update_stats(self, L, n, filled, low):
        """Refresh the three tiles above the preview."""
        W, H = L["page_w"], L["page_h"]
        short = paper_short(self.v_paper.get())
        self.t_sheet.set(short, f"{W:g} × {H:g} mm" + (" · Landscape" if L["orientation"] ==
                                                          "landscape" else ""))
        self.t_pins.set(str(n), f"pin{'s' if n != 1 else ''} per sheet")
        pct = round(100 * filled / n) if n else 0
        self.t_filled.set(f"{filled:02d}", f"{pct}% completed" + (f" · {low} low-res" if low
                                                                  else ""),
                          total=n, progress=filled / n if n else 0, warn=bool(low))

    def on_motion(self, e):
        """Highlight the circle under the mouse."""
        self._set_hover(self.hit(e.x, e.y))

    def _set_hover(self, idx):
        """Move the hover ring and the status hint to circle ``idx`` (None = no circle). Does
        nothing if it hasn't changed.
        """
        if idx == self.hover:
            return
        self.hover = idx
        self.cv.delete("hover")
        self.cv.config(cursor="hand2" if idx is not None else "")
        if idx is None or not self.geo:
            if self._status_after is None:
                self.set_status()
            return
        self.status_lbl.config(
            text="Click to modify or clear  ·  drag to move or swap" if idx in self.slots
            else "Click to add images")
        s, ox, oy, p = self.geo
        cx, cy = self.layout["points"][idx]
        x, y, w = ox + cx * s, oy + cy * s, p["w"] * s
        self._pin_item(self.cv, x, y, w,
                            outline=T.HOVER_RING, width=3, tags="hover")

    # ---- slow jobs without freezing the window --------------------------------
    def _run_busy(self, fn, event=None, delay=0.35, prog=None, on_tick=None, **fmt):
        """Run ``fn()`` in a background thread and return what it returns (or raise what it
        raised). The window keeps redrawing meanwhile, buttons are ignored (see
        not_while_busy), and if the job takes longer than ``delay`` seconds a busy note
        (``event`` in toast.MESSAGES) appears. ``prog`` is an optional {"done", "total"}
        dict the job updates; it drives the note's progress bar. ``on_tick`` is called
        about a hundred times a second while waiting.
        """
        box = {}

        def work():
            try:
                box["value"] = fn()
            except BaseException as ex:  # noqa: BLE001
                box["error"] = ex

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        note, started = None, time.monotonic()
        self._busy += 1
        self.config(cursor="watch")
        try:
            while thread.is_alive():
                if note is None and event and time.monotonic() - started >= delay:
                    note = self.toasts.busy(event, **fmt)
                if prog:
                    if note is not None:
                        note.set_progress(prog.get("done", 0), prog.get("total", 0))
                if on_tick:
                    on_tick()
                try:
                    self.update()
                except tk.TclError:          # the window was closed while we waited
                    break
                time.sleep(0.01)
        finally:
            self._busy -= 1
            if note is not None:
                note.close()
            try:
                self.config(cursor="")
            except tk.TclError:
                pass
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def rename_project(self, path=None):
        """Give a project a new name (the open one, or ``path`` from the start screen). The
        file is renamed in its folder; the images are not touched. Returns True if renamed.
        """
        path = path or self.canvas_path
        if not path or not os.path.isfile(path):
            return False
        old = os.path.splitext(os.path.basename(path))[0]
        name = messagebox.askstring("Rename project", "What shall we call this project?",
                                    initialvalue=old, parent=self)
        stem = re.sub(r'[\\/:*?"<>|]+', "", name or "").strip().rstrip(".")
        if not stem or stem == old:
            return False
        new = os.path.join(os.path.dirname(path), stem + CANVAS_EXT)
        if os.path.exists(new) and os.path.normcase(new) != os.path.normcase(path):
            messagebox.showwarning("That name is taken",
                                   f"There is already a project called “{stem}”. "
                                   "Please pick another name.", parent=self)
            return False
        try:
            os.replace(path, new)
        except OSError as ex:
            messagebox.showerror("Oh no!", f"I couldn't rename it:\n{ex}")
            return False
        key = os.path.normcase(os.path.abspath(path))
        self.settings["recent"] = [new if os.path.normcase(os.path.abspath(r)) == key else r
                                   for r in self.recent_paths()]
        save_settings(self.settings)
        if self.canvas_path and os.path.normcase(os.path.abspath(self.canvas_path)) == key:
            self.canvas_path = new
            self._update_title()
        if self.screen == "home":
            self.home.refresh()
        self.set_status(f"Renamed to {stem}")
        return True

    # ---- recent projects ---------------------------------------------------------
    def recent_paths(self):
        """Projects opened or saved lately, most recent first."""
        return [p for p in self.settings.get("recent", []) if isinstance(p, str)]

    def _remember_recent(self, path):
        """Put ``path`` at the front of the recent list."""
        path = os.path.abspath(path)
        key = os.path.normcase(path)
        recent = [path] + [p for p in self.recent_paths() if os.path.normcase(p) != key]
        self.settings["recent"] = recent[:RECENT_MAX]
        save_settings(self.settings)

    def forget_recent(self, path):
        """Take a project out of the recent list (it was deleted)."""
        key = os.path.normcase(os.path.abspath(path))
        self.settings["recent"] = [p for p in self.recent_paths()
                                   if os.path.normcase(p) != key]
        save_settings(self.settings)

    # ---- autosave and crash recovery -----------------------------------------------
    def _autosave(self):
        """Copy the unsaved work to the recovery file. Returns True if something was
        written. It never touches the real project file, the title or the "unsaved" mark.
        """
        if not (self.dirty and self.slots):
            return False
        data = self._canvas_data(os.path.dirname(RECOVERY_PATH))
        data["recovery"] = {"canvas_path": self.canvas_path, "time": time.time()}
        tmp = RECOVERY_PATH + ".tmp"
        try:
            os.makedirs(os.path.dirname(RECOVERY_PATH), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, RECOVERY_PATH)
        except OSError:
            return False
        return True

    def _autosave_tick(self):
        """Every few seconds: save unsaved work to the recovery file (quietly)."""
        self._autosave_job = self.after(AUTOSAVE_MS, self._autosave_tick)
        if self._busy:
            return
        try:
            self._autosave()
        except Exception:  # noqa: BLE001 - autosave must never get in the way
            pass

    def _clear_recovery(self):
        """Delete the recovery file: everything is saved, or was thrown away on purpose."""
        for path in (RECOVERY_PATH, RECOVERY_PATH + ".tmp"):
            try:
                os.remove(path)
            except OSError:
                pass

    def _offer_recovery(self):
        """At start-up: if the last session ended without saving (the recovery file is still
        there), offer to bring that work back.
        """
        if not os.path.isfile(RECOVERY_PATH):
            return
        try:
            with open(RECOVERY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            original = (data.get("recovery") or {}).get("canvas_path")
            has_work = bool(data.get("slots"))
        except (OSError, ValueError, AttributeError):
            has_work, original = False, None
        if not has_work:
            self._clear_recovery()
            return
        name = os.path.splitext(os.path.basename(original))[0] if original else "your project"
        if not messagebox.askyesno(
                "Welcome back!",
                f"Oh dear, the app closed before “{name}” was saved.\n\n"
                "Shall I bring your work back?",
                parent=self, yes="Bring it back", no="Start fresh"):
            self._clear_recovery()
            return
        self._restore_recovery(original)

    def _offer_tidy(self):
        """At start-up: if projects are still in the old folder, offer to move them into the
        tidy folder in Documents (once; asking again is up to Options).
        """
        if (os.environ.get("OZZIE_NO_TOUR") or self.settings.get("canvases_dir")
                or self.settings.get("projects_dir") or self.settings.get("tidy_asked")):
            return
        names = tidy_candidates()
        if not names or self.grab_current() is not None:
            return
        self.settings["tidy_asked"] = True
        save_settings(self.settings)
        n = len(names)
        if not messagebox.askyesno(
                "A tidier home",
                f"Your {n} project{'s' if n != 1 else ''} live in an old folder. Shall I move "
                f"{'them' if n != 1 else 'it'} to Documents/Ozzie's Pin Studio, with exported "
                "PDFs in their own folder?\n\nNothing is deleted, and your pictures stay "
                "where they are.", parent=self, yes="Tidy up!", no="Not now"):
            return
        tidy_legacy(self.settings)
        save_settings(self.settings)
        if self.screen == "home":
            self.home.refresh()
        self.toasts.show("folder", name=os.path.basename(self.canvases_dir()) or "Projects")

    def _restore_recovery(self, original):
        """Load the recovered work. It counts as unsaved changes to the project it came from
        (or to a new project, if it was never saved).
        """
        if not self._load_from(RECOVERY_PATH):
            self._clear_recovery()
            return
        if original and os.path.isdir(os.path.dirname(os.path.abspath(original))):
            self.canvas_path = original
        else:
            self.canvas_path = None
        self._mark_dirty()
        self._autosave()                  # the recovery file was cleared while loading
        self._show("editor")
        self.toasts.show("recovered")

    # ---- projects ----------------------------------------------------------
    def _confirm_discard(self):
        """True when it is fine to replace/close the current sheet."""
        if not (self.dirty and self.slots):
            return True
        ans = messagebox.askyesnocancel(
            "Wait a second!",
            "Psst... you have unsaved changes.\n\nShall I save this project first?",
            yes="Save it", no="Don't save", cancel="Stay here")
        if ans is None:
            return False
        if ans:
            return self.save_canvas()
        return True

    @not_while_busy
    def new_canvas(self):
        """Ask for a name, create an empty project file with it and open the editor."""
        if not self._confirm_discard():
            return
        name = messagebox.askstring("New project", "Yay, a new project! What shall we call it?",
                                    initialvalue=self._suggest_name(), parent=self)
        if not name or not name.strip():
            return
        self.close_popup()
        self._reset_pages()
        self._sync_paper_lock()
        self.strip.refresh()
        self._zoom, self._pan = 1.0, (0.0, 0.0)
        self.canvas_path = None
        path = self._unique_canvas_path(name)
        if self._save_to(path, quiet=True):
            self._show("editor")
            self.set_status("New project")
            self.toasts.show("created", name=os.path.splitext(os.path.basename(path))[0])

    @not_while_busy
    def save_canvas(self):
        """Save. If the project has no file yet, ask for a name first."""
        if not self.canvas_path:
            return self.save_canvas_as()
        return self._save_to(self.canvas_path)

    @not_while_busy
    def save_canvas_as(self):
        """Save under a name chosen in a file dialog."""
        initial = (os.path.basename(self.canvas_path) if self.canvas_path
                   else "pins" + CANVAS_EXT)
        path = filedialog.asksaveasfilename(
            defaultextension=CANVAS_EXT, filetypes=[("Pin project", f"*{CANVAS_EXT}")],
            initialdir=self.canvases_dir(), initialfile=initial, title="Save project")
        if not path:
            return False
        return self._save_to(path)

    def _canvas_data(self, base):
        """The project as a dict ready to be written as JSON: the settings, the list of image
        files and where each pin's image sits. ``base`` is the folder the file will be in
        (image paths are also stored relative to it).
        """
        self._stash()
        images, index = [], {}
        # List each distinct image once, across every page; the slots below refer to an image
        # by its number in this list.
        for pg in self.pages:
            for a in pg["slots"].values():
                sp = a.source.path
                if sp not in index:
                    try:
                        rel = os.path.relpath(sp, base)
                    except ValueError:
                        rel = ""
                    index[sp] = len(images)
                    images.append({"path": sp, "rel": rel})

        def slot_data(slots):
            return [{"slot": i, "photo": index[a.source.path], "zoom": a.zoom,
                     "cx": a.cx, "cy": a.cy, "angle": a.angle, "flip": bool(a.flip),
                     **({"ring": ring_mod.to_saved(a.ring, base)} if a.ring else {}),
                     **({"filter": filters_mod.to_saved(a.filter)} if a.filter else {})}
                    for i, a in sorted(slots.items())]

        data = {
            "app": "badge-pin-maker", "version": 2,
            "paper": self.v_paper.get(), "paper_w": self.v_pw.get(), "paper_h": self.v_ph.get(),
            "guides": bool(self.v_guides.get()),
            "photos": images,  # key name kept so older saves still open
            "pages": [{"name": pg["name"], "shape": pg["shape"], "pin": pg["pin"],
                       "diameter": pg["d"], "height": pg["h"], "slots": slot_data(pg["slots"])}
                      for pg in self.pages],
        }
        return data

    def _save_to(self, path, quiet=False):
        """Write the project to ``path``. The images themselves are not copied, only their
        locations. The file is written next to the real one first and then swapped in, so a
        crash in the middle can't leave a half-written project. Returns True on success.
        ``quiet`` skips the "Saved!" note.
        """
        data = self._canvas_data(os.path.dirname(os.path.abspath(path)))
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, path)
        except OSError as ex:
            messagebox.showerror("Oh no!", f"I couldn't save your project:\n{ex}")
            return False
        self.canvas_path = path
        self._mark_clean(saved=True)
        self._remember_recent(path)
        self.set_status(f"Saved {os.path.basename(path)}")
        if not quiet:
            self.toasts.show("saved", name=os.path.splitext(os.path.basename(path))[0])
        return True

    @not_while_busy
    def open_canvas(self):
        """Browse for a project file anywhere on disk."""
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="Open project", initialdir=self.canvases_dir(),
            filetypes=[("Pin project", f"*{CANVAS_EXT}"), ("All files", "*.*")])
        if path and self._load_from(path):
            self._show("editor")
            self._opened(path)

    def _opened(self, path):
        """A project was opened by the person: remember it as recent and say hello."""
        self._remember_recent(path)
        self.toasts.show("opened", name=os.path.splitext(os.path.basename(path))[0])

    def _load_from(self, path):
        """Read a project file and rebuild the sheet from it. Each image is looked for at its
        saved path, then relative to the project file, then next to it. Images that can't be
        found leave their circles empty and are reported to the user. Returns True on
        success.
        """
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or data.get("app") != "badge-pin-maker":
                raise ValueError("This is not an Ozzie's Pin Studio project.")
        except (OSError, ValueError) as ex:
            messagebox.showerror("Oh no!", f"I couldn't open that project:\n{ex}")
            return False
        base = os.path.dirname(os.path.abspath(path))

        photos = data.get("photos", [])
        prog = {"done": 0, "total": len(photos)}

        def open_one(ph):
            """Open one picture: at its saved path, else next to the project. None if not found."""
            orig = ph.get("path") or ""
            rel = ph.get("rel") or ""
            for cand in (orig, os.path.join(base, rel) if rel else "",
                         os.path.join(base, os.path.basename(orig)) if orig else ""):
                if cand and os.path.isfile(cand):
                    try:
                        return load_source(cand)
                    except Exception:  # noqa: BLE001
                        pass
            return None

        def load_all():
            """Runs in a background thread: open every picture the project uses, several at a
            time (decoding a photo mostly happens outside Python's lock, so they overlap).
            """
            def work(ph):
                src = open_one(ph)
                prog["done"] += 1
                return src
            if len(photos) > 1:
                with ThreadPoolExecutor(max_workers=min(4, len(photos))) as pool:
                    sources = list(pool.map(work, photos))
            else:
                sources = [work(ph) for ph in photos]
            missing = [os.path.basename(ph.get("path") or "") or "?"
                       for ph, src in zip(photos, sources) if src is None]
            return sources, missing

        sources, missing = self._run_busy(
            load_all, "opening_canvas", prog=prog,
            name=os.path.splitext(os.path.basename(path))[0])

        def read_slots(raw):
            """The saved pins of one page, as {place: Art}."""
            out = {}
            for sl in raw:
                try:
                    src = sources[int(sl["photo"])]
                    if src is None:
                        continue
                    out[int(sl["slot"])] = Art(
                        src, float(sl.get("zoom", 1.0)), float(sl.get("cx", 0.5)),
                        float(sl.get("cy", 0.5)), float(sl.get("angle", 0.0)),
                        bool(sl.get("flip", False)), ring_mod.from_saved(sl.get("ring"), base),
                        filters_mod.from_saved(sl.get("filter")))
                except (KeyError, ValueError, TypeError, IndexError, AttributeError):
                    continue
            return out

        # Version 1 files are one sheet: the pin settings sit at the top. Version 2 files
        # have a list of pages, each with its own.
        raw_pages = [pg for pg in data.get("pages", []) if isinstance(pg, dict)]
        if not raw_pages:
            raw_pages = [data]
        pages = []
        for n, rp in enumerate(raw_pages):
            shape = rp.get("shape") if rp.get("shape") in SHAPES else DEFAULT_SHAPE
            pages.append(dict(
                name=str(rp.get("name") or f"Page {n + 1}")[:40], shape=shape,
                pin=pin_from_saved(rp.get("pin"), shape),
                d=str(rp.get("diameter", "32")),
                h=str(rp.get("height", rp.get("diameter", "32"))),
                slots=read_slots(rp.get("slots", [])), undo=[], redo=[]))

        # Setting the boxes below would count as "changes", so switch that tracking off
        # while loading.
        self._loading = True
        self.close_popup()
        paper, old_dims = paper_from_saved(data.get("paper"))
        self.v_paper.set(paper)
        if old_dims:
            self.v_pw.set(f"{old_dims[0]:g}")
            self.v_ph.set(f"{old_dims[1]:g}")
        elif PAPER_SIZES[paper] is None:
            self.v_pw.set(str(data.get("paper_w", "210")))
            self.v_ph.set(str(data.get("paper_h", "297")))
        self.v_guides.set(bool(data.get("guides", True)))
        self.pages = pages
        self.canvas_path = path
        self._loading = False
        self._open_page(0)
        self._mark_clean()
        self.redraw()
        self.set_status(f"Opened {os.path.basename(path)}")
        if missing:
            messagebox.showwarning(
                "Where did they go?",
                "I looked everywhere but couldn't find these images, so their spots "
                "are empty:\n\n"
                + "\n".join(missing[:10]) + ("\n…" if len(missing) > 10 else ""))
        return True

    @not_while_busy
    def on_close(self):
        """The window's close button and the Exit button: offer to save, remember the settings,
        then quit.
        """
        if not self._confirm_discard():
            return
        self._clear_recovery()               # a normal exit: nothing to recover
        self._store_settings()
        self.destroy()

    # ---- output ------------------------------------------------------------
    def _prepare_export(self):
        """Check that there is something to export and warn about low-resolution images.
        Returns one entry per page that has pins (its layout, pin and pins), or None if there
        is nothing to print or the user backed out. Empty pages are left out of the PDF.
        """
        self._stash()
        jobs, low = [], 0
        for pg in self.pages:
            p = self._params(pg)
            L = self._layout_for(p)
            n = len(L["points"])
            active = {i: a for i, a in pg["slots"].items() if i < n}
            if not active:
                continue
            low += sum(1 for a in active.values() if self._ppi(a, p) < LOW_PPI)
            jobs.append(dict(layout=L, pin=p, slots=active, name=pg["name"]))
        if not jobs:
            messagebox.showwarning("Nothing to print yet",
                                   "Your pages are empty! Add at least one image first.")
            return None
        if low and not messagebox.askyesno(
                "These look a bit fuzzy",
                f"{low} pin{'s use' if low != 1 else ' uses'} an image that will print below "
                f"{LOW_PPI} dpi and may look soft.\n\nDo you want to continue anyway?",
                yes="Continue", no="Go back"):
            return None
        return jobs

    def _write_pdf(self, path, jobs):
        """Build the PDF (one page for each of ``jobs``) in a background thread, so the window
        stays alive, while showing a busy note and the status bar's progress bar. Returns True
        on success.
        """
        self.set_status("Building PDF…", hold=0)
        self.export_bar.config(value=0)
        self.export_bar.pack(side="right", padx=(0, 8))
        prog = {"done": 0, "total": sum(len(j["slots"]) for j in jobs)}
        guides = self.v_guides.get()

        def tick():
            self.export_bar.config(maximum=max(prog["total"], 1), value=prog["done"])

        try:
            self._run_busy(
                lambda: build_pdf_pages(path, jobs, guides=guides, dpi=EXPORT_DPI,
                                        progress=lambda d, t: prog.update(done=d, total=t)),
                "exporting", delay=0.0, prog=prog, on_tick=tick)
            return True
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror("Oh no!", f"Something went wrong while making the PDF:\n{ex}")
            return False
        finally:
            self.export_bar.pack_forget()
            self.set_status()

    @not_while_busy
    def export_pdf(self):
        """Ask where to save, then export the sheet as a PDF."""
        prep = self._prepare_export()
        if not prep:
            return
        stem = os.path.splitext(os.path.basename(self.canvas_path))[0] if self.canvas_path else "pins"
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
            initialdir=self._dir("export_dir"), initialfile=f"{stem}.pdf",
            title="Export PDF")
        if not path:
            return
        self.settings["export_dir"] = os.path.dirname(path)
        if self._write_pdf(path, prep):
            self.set_status(f"Exported {os.path.basename(path)}")
            folder = os.path.dirname(os.path.abspath(path))
            self.toasts.show("exported", name=os.path.basename(path),
                             action=("Show in folder", lambda: reveal_folder(folder)))

    @not_while_busy
    def print_now(self):
        """Build a temporary PDF and send it to the printer."""
        prep = self._prepare_export()
        if not prep:
            return
        tmp = os.path.join(tempfile.gettempdir(), "pin_sheet.pdf")
        if not self._write_pdf(tmp, prep):
            return
        try:
            print_pdf(tmp)
            self.set_status("Print job started")
            self.toasts.show("printing")
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror("Oh no!", f"I couldn't start the print job:\n{ex}")


def main():
    """Open the app window and run until it is closed."""
    BadgeApp().mainloop()

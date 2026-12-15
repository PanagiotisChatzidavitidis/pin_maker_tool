"""Ozzie's Pin Studio for Android (and for trying it out on a computer).

Screens: Home (your projects), Editor (the sheet, pages, paper and pin), Crop (move and zoom a
picture, filters, rings) and Preview (see the sheets, make the PDF, share it).
"""

import json
import os
import threading
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.image import Image as KImage
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import NoTransition, Screen, ScreenManager, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.slider import Slider
from kivy.uix.widget import Widget

from badge_pin_maker import filters as filters_mod
from badge_pin_maker import ring as ring_mod
from badge_pin_maker.canvas_files import read_canvas_info
from badge_pin_maker.constants import (CANVAS_EXT, CUSTOM_PAPER, CUSTOM_PIN, IMG_EXTS,
                                       PAPER_SIZES, paper_short, pin_short)
from badge_pin_maker.imaging import Art, load_source
from badge_pin_maker.layout import fill_order
from badge_pin_maker.paths import asset_path
from badge_pin_maker.project import Project, fnum, unique_path
from badge_pin_maker.shapes import SHAPES

from . import platform_io as pio
from .cropview import MAX_ZOOM, MIN_ZOOM, CropView, to_texture
from .sheetimg import render_sheet, slot_at
from .theme import colours, rgba, theme_list
from .widgets import Card, Fill, Pill, Sheet, ask_text, label, message, title

Builder.load_file(os.path.join(os.path.dirname(__file__), "pin_widgets.kv"))

TOUR = [
    ("Hi, I'm Ozzie!", "I'll help you lay out pin pictures on a sheet of paper, ready to "
     "print. Let me show you around. It takes a minute."),
    ("Start a project", "Tap New project on the home screen. A project is your whole batch, "
     "and it saves itself as you go."),
    ("Pick paper and pin", "Under the sheet you'll find the paper, the pin shape and the pin "
     "size. Tap one and choose. Every page shares the same paper."),
    ("Add your pictures", "Tap a circle to pick photos from your gallery. Pick lots at once "
     "and I'll tuck them into the free circles."),
    ("Make it fit", "Drag a picture to move it and pinch to zoom. The tabs below have "
     "filters and rings. Tap Done when it looks yummy."),
    ("More pages", "The strip under the sheet holds your pages. Tap + for a new one. Tap the "
     "open page again to rename, duplicate or remove it."),
    ("Print it", "Tap Preview and PDF to see every sheet, make the PDF and send it to your "
     "printer or a friend with the share button."),
    ("You did it!", "You can change my colours on the home screen with Themes, and play this "
     "tour again any time. Happy pin-making!"),
]


class Tap(ButtonBehavior, Card):
    """A card you can tap."""


class OzzieApp(App):
    title = "Ozzie's Pin Studio"

    @property
    def user_data_dir(self):
        """Where projects and settings live. OZZIE_DATA_DIR overrides it (used by --fresh)."""
        d = os.environ.get("OZZIE_DATA_DIR")
        if d:
            os.makedirs(d, exist_ok=True)
            return d
        return App.user_data_dir.fget(self)

    # ---- start -------------------------------------------------------------------
    def build(self):
        self.settings = self._read_settings()
        self.set_theme(self.settings.get("theme", "oat_milk"), rebuild=False)
        self.project = None
        self.sm = ScreenManager(transition=SlideTransition(duration=.18))
        Window.bind(on_keyboard=self._key)
        self.build_screens("home")
        Clock.schedule_once(self._first_run, .6)
        return self.sm

    def _first_run(self, *_):
        if not self.settings.get("tour_done"):
            self.tour()

    def _key(self, _w, key, *_):
        if key == 27:                            # the phone's back button
            cur = self.sm.current
            if cur == "home":
                return False
            {"editor": self.go_home, "crop": self.crop_cancel, "preview": self.back_editor
             }.get(cur, self.go_home)()
            return True
        return False

    # ---- settings and colours ----------------------------------------------------
    def _settings_path(self):
        return os.path.join(self.user_data_dir, "settings.json")

    def _read_settings(self):
        try:
            with open(self._settings_path(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _write_settings(self):
        try:
            with open(self._settings_path(), "w", encoding="utf-8") as f:
                json.dump(self.settings, f)
        except OSError:
            pass

    def set_theme(self, tid, rebuild=True):
        self.theme_id = tid
        self.colours = colours(tid)
        self.is_dark = self.colours["MODE"] == "dark"
        self.settings["theme"] = tid
        self._write_settings()
        Window.clearcolor = rgba(self.colours["BG"])
        if rebuild:
            self.build_screens(self.sm.current)

    def c(self, name, a=1.0):
        return rgba(self.colours[name], a)

    # ---- screens -----------------------------------------------------------------
    def build_screens(self, show):
        self.sm.clear_widgets()
        for name in ("home", "editor", "crop", "preview"):
            s = Screen(name=name)
            self.sm.add_widget(s)
        self.sm.transition = NoTransition()
        if show in ("crop", "preview") or (show == "editor" and not self.project):
            show = "home"
        self.sm.current = show
        self.sm.transition = SlideTransition(duration=.18)
        self.build_home()
        if self.project:
            self.build_editor()

    def _root(self, name, padding=0):
        scr = self.sm.get_screen(name)
        scr.clear_widgets()
        root = Fill(orientation="vertical", bg=self.c("BG"), padding=padding)
        scr.add_widget(root)
        return root

    def _bar(self, left_text, left_cb, heading, right=None):
        bar = BoxLayout(size_hint_y=None, height=dp(64), padding=[dp(12), dp(10)],
                        spacing=dp(8))
        back = Pill(left_text, "soft", size_hint_x=None, width=dp(84))
        back.bind(on_release=lambda *_: left_cb())
        bar.add_widget(back)
        bar.add_widget(heading)
        if right is not None:
            bar.add_widget(right)
        return bar

    # ---- home --------------------------------------------------------------------
    def build_home(self):
        root = self._root("home", [dp(16), dp(20), dp(16), dp(14)])
        root.spacing = dp(12)
        head = BoxLayout(size_hint_y=None, height=dp(72), spacing=dp(12))
        try:
            head.add_widget(KImage(source=asset_path("Ozzie.png"), size_hint_x=None,
                                   width=dp(64), fit_mode="contain"))
        except Exception:  # noqa: BLE001
            pass
        col = BoxLayout(orientation="vertical")
        col.add_widget(title("Ozzie's Pin Studio"))
        sub = label("Pin sheets, made cosy", 14, "MUTED", halign="left")
        sub.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        col.add_widget(sub)
        head.add_widget(col)
        root.add_widget(head)
        new = Pill("New project", "primary", height=dp(54), font_size=sp(17))
        new.bind(on_release=lambda *_: self.new_project())
        root.add_widget(new)

        scroll = ScrollView(bar_width=0)
        lst = BoxLayout(orientation="vertical", spacing=dp(10), size_hint_y=None)
        lst.bind(minimum_height=lst.setter("height"))
        files = sorted((os.path.join(pio.projects_dir(self), f)
                        for f in os.listdir(pio.projects_dir(self)) if f.endswith(CANVAS_EXT)),
                       key=os.path.getmtime, reverse=True)
        if not files:
            hint = label("No projects yet.\nTap New project to begin!", 16, "MUTED",
                         halign="center", size_hint_y=None, height=dp(120))
            lst.add_widget(hint)
        for path in files:
            info = read_canvas_info(path)
            if not info:
                continue
            card = Tap(bg=self.c("CARD"), radius=dp(20), size_hint_y=None, height=dp(84),
                       padding=[dp(16), dp(10)], orientation="vertical")
            card.add_widget(label(info["name"], 17, "TEXT", True, halign="left",
                                  shorten=True, shorten_from="right"))
            card.children[0].bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
            pages = f" · {info['pages']} pages" if info["pages"] > 1 else ""
            line = label(f"{info['pin']} · {info['paper']} · {info['pins']} pins{pages}", 13,
                         "MUTED", halign="left", shorten=True, shorten_from="right")
            line.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
            card.add_widget(line)
            card.bind(on_release=lambda _w, p=path: self.open_project(p))
            lst.add_widget(self._with_menu(card, path))
        scroll.add_widget(lst)
        root.add_widget(scroll)

        foot = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        for text, cb in (("Themes", self.pick_theme), ("Open a file", self.open_file),
                         ("Tour", self.tour)):
            b = Pill(text, "soft")
            b.bind(on_release=lambda *_, f=cb: f())
            foot.add_widget(b)
        root.add_widget(foot)

    def _with_menu(self, card, path):
        """The project card with a small menu button laid over its right edge."""
        wrap = BoxLayout(size_hint_y=None, height=dp(84))
        wrap.add_widget(card)
        dots = Pill("...", "ghost", size_hint=(None, None), size=(dp(52), dp(44)))
        dots.bind(on_release=lambda *_: self.project_menu(path))
        wrap.add_widget(dots)
        return wrap

    def project_menu(self, path):
        name = os.path.splitext(os.path.basename(path))[0]
        sh = Sheet(name)
        sh.option("Rename", callback=lambda: ask_text(
            "Rename project", name, lambda t: self._rename_file(path, t), "Rename"))
        sh.option("Delete", callback=lambda: self._delete_file(path))
        sh.open_sized(2)

    def _rename_file(self, path, text):
        new = unique_path(os.path.dirname(path), text)
        try:
            os.replace(path, new)
        except OSError:
            return
        if self.project and self.project.path == path:
            self.project.path = new
            self.project.name = os.path.splitext(os.path.basename(new))[0]
        self.build_home()

    def _delete_file(self, path):
        name = os.path.splitext(os.path.basename(path))[0]
        sh = Sheet(f"Delete {name}?")
        sh.option("Yes, delete it", callback=lambda: (os.remove(path), self.build_home()))
        sh.option("Keep it")
        sh.open_sized(2)

    def new_project(self):
        ask_text("Name your project", "My pins", self._create, "Create")

    def _create(self, text):
        path = unique_path(pio.projects_dir(self), text)
        self.project = Project(os.path.splitext(os.path.basename(path))[0], path)
        self.project.save()
        self.page_i = 0
        self.build_editor()
        self.sm.transition.direction = "left"
        self.sm.current = "editor"

    def open_project(self, path):
        try:
            self.project = Project.load(path)
        except ValueError as ex:
            return message("Oh no!", f"I couldn't open that project:\n{ex}")
        self.page_i = 0
        self.build_editor()
        self.sm.transition.direction = "left"
        self.sm.current = "editor"
        if self.project.missing:
            message("Where did they go?", "I couldn't find these pictures, so their circles "
                    "are empty:\n" + "\n".join(self.project.missing[:6]))

    def open_file(self):
        def got(paths):
            for p in paths:
                if p.lower().endswith(CANVAS_EXT):
                    import shutil
                    dst = unique_path(pio.projects_dir(self), os.path.splitext(
                        os.path.basename(p))[0])
                    shutil.copy(p, dst)
                    self.open_project(dst)
                    return
            message("Hmm", f"That doesn't look like a {CANVAS_EXT} project.")
        self._choose(got, multiple=False, any_file=True)

    def go_home(self):
        self.save_now()
        self.build_home()
        self.sm.transition.direction = "right"
        self.sm.current = "home"

    # ---- themes ------------------------------------------------------------------
    def pick_theme(self):
        sh = Sheet("Pick your cosy")
        for tid, ttl, note, mode in theme_list():
            sh.option(ttl, note, on=tid == self.theme_id,
                      callback=lambda t=tid: self.set_theme(t))
        sh.open_sized(7)

    # ---- tour --------------------------------------------------------------------
    def tour(self, step=0):
        v = ModalView(size_hint=(.92, None), height=dp(330), auto_dismiss=False,
                      background="", background_color=(0, 0, 0, .5),
                      overlay_color=(0, 0, 0, .5))
        box = Card(orientation="vertical", bg=self.c("CARD"), radius=dp(26),
                   padding=dp(18), spacing=dp(8))
        head, text = TOUR[step]
        top = BoxLayout(size_hint_y=None, height=dp(88), spacing=dp(12))
        try:
            top.add_widget(KImage(source=asset_path("Ozzie.png"), size_hint_x=None,
                                  width=dp(84), fit_mode="contain"))
        except Exception:  # noqa: BLE001
            pass
        top.add_widget(title(head))
        box.add_widget(top)
        body = label(text, 16, "MUTED", halign="left", valign="top")
        body.bind(size=lambda w, s: setattr(w, "text_size", (s[0], s[1])))
        box.add_widget(body)
        box.add_widget(label(f"{step + 1} / {len(TOUR)}", 13, "TEAL", size_hint_y=None,
                             height=dp(20)))
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        last = step == len(TOUR) - 1
        skip = Pill("Skip" if not last else "Close", "soft")
        nxt = Pill("Next" if not last else "Let's go!", "primary")
        row.add_widget(skip)
        row.add_widget(nxt)
        box.add_widget(row)
        v.add_widget(box)

        def finish(*_):
            v.dismiss()
            self.settings["tour_done"] = True
            self._write_settings()
        skip.bind(on_release=finish)
        nxt.bind(on_release=lambda *_: (v.dismiss(), self.tour(step + 1)) if not last
                 else finish())
        v.open()

    # ---- editor ------------------------------------------------------------------
    @property
    def page(self):
        return self.project.pages[self.page_i]

    def build_editor(self):
        pr = self.project
        root = self._root("editor")
        self.name_lbl = title(pr.name, shorten=True, shorten_from="right")
        self.status_lbl = label("", 12, "MUTED", size_hint_x=None, width=dp(80))
        tap_name = Tap(bg=[0, 0, 0, 0], padding=0)
        tap_name.add_widget(self.name_lbl)
        tap_name.bind(on_release=lambda *_: ask_text(
            "Rename project", pr.name, self.rename_project, "Rename"))
        root.add_widget(self._bar("Back", self.go_home, tap_name, self.status_lbl))

        self.page_lbl = label("", 13, "MUTED", size_hint_y=None, height=dp(24))
        root.add_widget(self.page_lbl)
        self.sheet_img = KImage(fit_mode="contain")
        self.sheet_img.bind(on_touch_up=self._sheet_tap)
        wrap = BoxLayout(padding=[dp(14), 0])
        wrap.add_widget(self.sheet_img)
        root.add_widget(wrap)

        self.pills = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8),
                               padding=[dp(14), dp(4)])
        root.add_widget(self.pills)

        strip_sc = ScrollView(size_hint_y=None, height=dp(68), bar_width=0, do_scroll_y=False)
        self.strip = BoxLayout(size_hint_x=None, spacing=dp(8), padding=[dp(14), dp(8)])
        self.strip.bind(minimum_width=self.strip.setter("width"))
        strip_sc.add_widget(self.strip)
        root.add_widget(strip_sc)

        prev = Pill("Preview and PDF", "primary", height=dp(54), font_size=sp(17))
        prev.bind(on_release=lambda *_: self.open_preview())
        holder = BoxLayout(size_hint_y=None, height=dp(74), padding=[dp(14), dp(8), dp(14),
                                                                      dp(12)])
        holder.add_widget(prev)
        root.add_widget(holder)
        self.refresh()

    def refresh(self):
        pr, pg = self.project, self.page
        img, self.info = render_sheet(pr, pg, 900, self.colours)
        self.sheet_img.texture = to_texture(img)
        filled, n = pr.counts(pg)
        self.page_lbl.text = f"{pg['name']}  ·  {filled} of {n} pins"
        self._fill_pills()
        self._fill_strip()

    def _fill_pills(self):
        pr, pg = self.project, self.page
        self.pills.clear_widgets()
        paper = Pill(f"Paper {pr.paper.split(' – ')[0]}", "soft", font_size=sp(13))
        paper.bind(on_release=lambda *_: self.pick_paper())
        shape = Pill(pg["shape"], "soft", font_size=sp(13))
        shape.bind(on_release=lambda *_: self.pick_shape())
        p = pr.params(pg)
        size_txt = pin_short(pg["pin"], pg["d"], pg["shape"], pg["h"]).split(" · ")[-1]
        size = Pill(size_txt, "soft", font_size=sp(13))
        size.bind(on_release=lambda *_: self.pick_size())
        for b in (paper, shape, size):
            self.pills.add_widget(b)

    def _fill_strip(self):
        self.strip.clear_widgets()
        for i, pg in enumerate(self.project.pages):
            filled, n = self.project.counts(pg)
            b = Pill(f"{pg['name']}\n[size={int(sp(11))}]{filled}/{n}[/size]", "on" if i == self.page_i
                     else "soft", markup=True, halign="center", size_hint=(None, None),
                     size=(dp(104), dp(50)), font_size=sp(13), round=False)
            b.bind(on_release=lambda _w, k=i: self.page_tap(k))
            self.strip.add_widget(b)
        add = Pill("+ New", "primary", size_hint=(None, None), size=(dp(84), dp(50)),
                   round=False)
        add.bind(on_release=lambda *_: self.add_page())
        self.strip.add_widget(add)

    def rename_project(self, text):
        pr = self.project
        new = unique_path(os.path.dirname(pr.path), text) if text != pr.name else pr.path
        if new != pr.path:
            self.save_now()
            try:
                os.replace(pr.path, new)
            except OSError:
                return
            pr.path = new
            pr.name = os.path.splitext(os.path.basename(new))[0]
        self.name_lbl.text = pr.name

    # ---- pages -------------------------------------------------------------------
    def page_tap(self, i):
        if i != self.page_i:
            self.page_i = i
            return self.refresh()
        pg = self.page
        sh = Sheet(pg["name"])
        sh.option("Rename", callback=lambda: ask_text(
            "Rename page", pg["name"], self._rename_page, "Rename"))
        sh.option("Duplicate", callback=self.duplicate_page)
        sh.option("Remove", callback=self.remove_page)
        sh.open_sized(3)

    def _rename_page(self, text):
        self.page["name"] = text[:40]
        self.changed()

    def add_page(self):
        self.page_i = self.project.add_page(self.page_i)
        self.changed()

    def duplicate_page(self):
        self.page_i = self.project.duplicate_page(self.page_i)
        self.changed()

    def remove_page(self):
        if len(self.project.pages) <= 1:
            return message("Hold on", "A project needs at least one page.")
        self.page_i = self.project.remove_page(self.page_i)
        self.changed()

    # ---- paper and pins ----------------------------------------------------------
    def pick_paper(self):
        if self.page_i != 0:
            return message("Paper", f"Every page shares page 1's paper:\n"
                           f"{self.project.paper}")
        sh = Sheet("Paper")
        for name in PAPER_SIZES:
            sh.option(name, on=name == self.project.paper,
                      callback=lambda n=name: self._set_paper(n))
        sh.open_sized(len(PAPER_SIZES))

    def _set_paper(self, name):
        self.project.paper = name
        if name == CUSTOM_PAPER:
            return ask_text("Paper size in mm (width x height)",
                            f"{self.project.paper_w}x{self.project.paper_h}",
                            self._custom_paper, "Use it")
        self.changed()

    def _custom_paper(self, text):
        nums = [fnum(t, 0) for t in text.lower().replace("×", "x").split("x")]
        if len(nums) == 2 and all(n >= 20 for n in nums):
            self.project.paper_w, self.project.paper_h = f"{nums[0]:g}", f"{nums[1]:g}"
        self.changed()

    def pick_shape(self):
        sh = Sheet("Pin shape")
        for s in SHAPES:
            sh.option(s, on=s == self.page["shape"], callback=lambda s=s: self._set_shape(s))
        sh.open_sized(6)

    def _set_shape(self, s):
        self.project.set_shape(self.page, s)
        self.changed()

    def pick_size(self):
        pg = self.page
        sh = Sheet("Pin size")
        for name, cap in self.project.pin_options(pg["shape"]):
            sh.option(name, cap, on=name == pg["pin"],
                      callback=lambda n=name: self._set_pin(n))
        sh.open_sized(6)

    def _set_pin(self, name):
        pg = self.page
        pg["pin"] = name
        if name == CUSTOM_PIN:
            one = pg["shape"] in ("Round", "Square", "Triangle")
            return ask_text("Pin size in mm" + ("" if one else " (width x height)"),
                            pg["d"] if one else f"{pg['d']}x{pg['h']}", self._custom_pin,
                            "Use it")
        self.changed()

    def _custom_pin(self, text):
        pg = self.page
        nums = [fnum(t, 0) for t in text.lower().replace("×", "x").split("x")]
        if nums and nums[0] >= 5:
            pg["d"] = f"{nums[0]:g}"
            pg["h"] = f"{nums[1]:g}" if len(nums) > 1 and nums[1] >= 5 else pg["d"]
        self.changed()

    # ---- saving ------------------------------------------------------------------
    def changed(self):
        self.refresh()
        self.status_lbl.text = "Saving..."
        Clock.unschedule(self._autosave)
        Clock.schedule_once(self._autosave, .8)

    def _autosave(self, *_):
        self.save_now()
        if self.sm.current == "editor":
            self.status_lbl.text = "Saved"

    def save_now(self):
        Clock.unschedule(self._autosave)
        if self.project and self.project.path:
            try:
                self.project.save()
            except OSError as ex:
                message("Oh no!", f"I couldn't save your project:\n{ex}")

    # ---- pictures ----------------------------------------------------------------
    def _sheet_tap(self, img, touch):
        if not img.collide_point(*touch.pos) or touch.is_mouse_scrolling:
            return False
        if abs(touch.dx) + abs(touch.dy) > dp(12) or touch.time_end - touch.time_start > .6:
            return False
        iw, ih = img.norm_image_size
        ox, oy = img.center_x - iw / 2, img.center_y - ih / 2
        fx, fy = (touch.x - ox) / iw, 1 - (touch.y - oy) / ih
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return False
        lay = self.info["layout"]
        slot = slot_at(self.info, fx * lay["page_w"], fy * lay["page_h"])
        if slot is None:
            return False
        if slot in self.page["slots"]:
            self.open_crop(slot)
        else:
            self.add_pictures(slot)
        return True

    def add_pictures(self, slot):
        self._choose(lambda paths: self._got_pictures(slot, paths))

    def _choose(self, callback, multiple=True, any_file=False):
        """Pick files: the phone's own picker on Android, a simple chooser elsewhere."""
        if pio.pick_images(lambda paths: Clock.schedule_once(lambda *_: callback(paths)),
                           multiple, "*/*" if any_file else "image/*"):
            return
        v = ModalView(size_hint=(.96, .9), background="", background_color=(0, 0, 0, .5),
                      overlay_color=(0, 0, 0, .5))
        box = Card(orientation="vertical", bg=self.c("CARD"), radius=dp(20), padding=dp(10),
                   spacing=dp(8))
        fc = FileChooserListView(path=os.path.expanduser("~"), multiselect=multiple,
                                 filters=["*" + CANVAS_EXT] if any_file else
                                 ["*" + e for e in IMG_EXTS])
        box.add_widget(fc)
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        cancel, ok = Pill("Cancel", "soft"), Pill("Add", "primary")
        row.add_widget(cancel)
        row.add_widget(ok)
        box.add_widget(row)
        v.add_widget(box)
        cancel.bind(on_release=lambda *_: v.dismiss())
        ok.bind(on_release=lambda *_: (v.dismiss(), callback(list(fc.selection))))
        v.open()

    def _got_pictures(self, slot, paths):
        if not paths:
            return
        pg = self.page
        n = len(self.info["layout"]["points"])
        spots = fill_order(n, pg["slots"], slot, len(paths))
        first = None
        for spot, src in zip(spots, paths):
            try:
                path = pio.import_picture(self, src)
                pg["slots"][spot] = Art(load_source(path))
                first = spot if first is None else first
            except Exception as ex:  # noqa: BLE001
                message("Hmm", f"I couldn't open that picture:\n{ex}")
        if len(paths) > len(spots):
            message("Full sheet", "There weren't enough free circles for every picture. "
                    "Add a page for the rest!")
        self.changed()
        if first is not None and len(spots) == 1:
            self.open_crop(first)

    # ---- crop --------------------------------------------------------------------
    def open_crop(self, slot):
        self.crop_slot = slot
        self.crop_art = self.page["slots"][slot].copy()
        self.crop_tab = "fit"
        self.build_crop()
        self.sm.transition.direction = "left"
        self.sm.current = "crop"

    def build_crop(self):
        art, pg = self.crop_art, self.page
        p = self.project.params(pg)
        root = self._root("crop")
        done = Pill("Done", "primary", size_hint_x=None, width=dp(84))
        done.bind(on_release=lambda *_: self.crop_done())
        root.add_widget(self._bar("Cancel", self.crop_cancel, title("Crop"), done))
        bg = tuple(int(self.colours["BG"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        self.cropview = CropView(art, p, bg)
        root.add_widget(self.cropview)

        tabs = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8),
                         padding=[dp(14), dp(2)])
        for key, text in (("fit", "Fit"), ("filter", "Filter"), ("ring", "Ring")):
            b = Pill(text, "on" if key == self.crop_tab else "soft")
            b.bind(on_release=lambda _w, k=key: self._crop_tab(k))
            tabs.add_widget(b)
        root.add_widget(tabs)
        self.crop_panel = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(122),
                                    padding=[dp(14), dp(6), dp(14), dp(12)], spacing=dp(8))
        root.add_widget(self.crop_panel)
        self._fill_panel(p)

    def _crop_tab(self, key):
        self.crop_tab = key
        self.build_crop()

    def _slider(self, lo, hi, value, cb, text):
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        row.add_widget(label(text, 13, "MUTED", size_hint_x=None, width=dp(70)))
        s = Slider(min=lo, max=hi, value=value, cursor_size=(dp(30), dp(30)),
                   cursor_image=self._knob(), cursor_disabled_image=self._knob(),
                   value_track=True, value_track_color=self.c("TEAL"))
        s.bind(value=lambda _w, v: cb(v))
        row.add_widget(s)
        return row

    def _knob(self):
        """A round slider handle in the theme's main colour (made once per theme)."""
        from PIL import Image, ImageDraw
        path = os.path.join(self.user_data_dir, f"knob_{self.theme_id}.png")
        if not os.path.exists(path):
            im = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.ellipse((4, 4, 92, 92), fill=self.colours["TEAL"])
            d.ellipse((30, 30, 66, 66), fill=self.colours["ON_PRIMARY"])
            im.resize((96, 96)).save(path)
        return path

    def _chips(self, items, current, cb):
        sc = ScrollView(size_hint_y=None, height=dp(46), bar_width=0, do_scroll_y=False)
        row = BoxLayout(size_hint_x=None, spacing=dp(8))
        row.bind(minimum_width=row.setter("width"))
        for ident, text in items:
            b = Pill(text, "on" if ident == current else "soft", size_hint=(None, None),
                     size=(dp(max(70, 11 * len(text) + 28)), dp(42)))
            b.bind(on_release=lambda _w, i=ident: cb(i))
            row.add_widget(b)
        sc.add_widget(row)
        return sc

    def _fill_panel(self, p):
        art, panel = self.crop_art, self.crop_panel
        if self.crop_tab == "fit":
            panel.add_widget(self._slider(MIN_ZOOM, MAX_ZOOM, art.zoom, self._set_zoom, "Zoom"))
            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            for text, cb in (("Turn left", lambda: self._turn(-90)),
                             ("Turn right", lambda: self._turn(90)),
                             ("Flip", self._flip), ("Remove", self.crop_remove)):
                b = Pill(text, "soft", font_size=sp(13))
                b.bind(on_release=lambda *_, f=cb: f())
                row.add_widget(b)
            panel.add_widget(row)
        elif self.crop_tab == "filter":
            f = filters_mod.as_filter(art.filter)
            recs = [(n, "• " + filters_mod.NAMES[n])
                    for n, _a in filters_mod.recommend(art.source.small)]
            items = [("none", "None")] + recs + [(n, l) for n, l in
                                                 ((n, filters_mod.NAMES[n])
                                                  for n in filters_mod.FUNCS)
                                                 if n not in dict(recs)]
            panel.add_widget(self._chips(items, f.name if f else "none", self._set_filter))
            panel.add_widget(self._slider(0.05, 1.0, f.amount if f else 0.8,
                                          self._filter_amount, "Amount"))
        else:
            r = ring_mod.as_ring(art.ring)
            recs = ring_mod.recommend(art.source.small, p["fw"], p["fh"])
            self._ring_recs = dict(recs)
            items = [("none", "None")] + [(n, n) for n, _r in recs]
            current = "none"
            if r:
                current = next((n for n, rr in recs if ring_mod.key(rr) == ring_mod.key(r)),
                               "mine")
            panel.add_widget(self._chips(items, current, self._set_ring))
            lo, hi = ring_mod.limits(p["fw"], p["fh"], r.style if r else None)
            panel.add_widget(self._slider(lo, hi, r.mm if r else lo, self._ring_mm, "Width"))

    def _set_zoom(self, v):
        self.crop_art.zoom = v
        self.cropview.redraw()

    def _turn(self, deg):
        self.crop_art.angle = (self.crop_art.angle + deg) % 360
        self.cropview.redraw()

    def _flip(self):
        self.crop_art.flip = not self.crop_art.flip
        self.cropview.redraw()

    def _set_filter(self, name):
        self.crop_art.filter = None if name == "none" else (
            name, filters_mod.DEFAULTS[name])
        self.cropview.redraw()
        self.build_crop()

    def _filter_amount(self, v):
        f = filters_mod.as_filter(self.crop_art.filter)
        if f:
            self.crop_art.filter = (f.name, v, f.ring)
            self.cropview.redraw()

    def _set_ring(self, name):
        self.crop_art.ring = None if name == "none" else self._ring_recs.get(name)
        self.cropview.redraw()
        self.build_crop()

    def _ring_mm(self, v):
        r = ring_mod.as_ring(self.crop_art.ring)
        if r:
            self.crop_art.ring = r._replace(mm=v)
            self.cropview.redraw()

    def crop_done(self):
        self.page["slots"][self.crop_slot] = self.crop_art
        self._leave_crop()

    def crop_cancel(self):
        self._leave_crop(save=False)

    def crop_remove(self):
        self.page["slots"].pop(self.crop_slot, None)
        self._leave_crop()

    def _leave_crop(self, save=True):
        self.sm.transition.direction = "right"
        self.sm.current = "editor"
        if save:
            self.changed()

    # ---- preview and PDF ---------------------------------------------------------
    def open_preview(self):
        self.save_now()
        root = self._root("preview")
        self.pdf_btn = Pill("Make the PDF", "primary", size_hint_x=None, width=dp(140))
        self.pdf_path = None
        self.pdf_btn.bind(on_release=lambda *_: self.pdf_action())
        root.add_widget(self._bar("Back", self.back_editor, title("Preview"), self.pdf_btn))
        self.pdf_note = label("", 14, "MUTED", size_hint_y=None, height=dp(40),
                              halign="center")
        self.pdf_note.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        root.add_widget(self.pdf_note)
        sc = ScrollView(bar_width=0)
        col = BoxLayout(orientation="vertical", spacing=dp(14), size_hint_y=None,
                        padding=[dp(14), dp(4)])
        col.bind(minimum_height=col.setter("height"))
        shown = 0
        for pg in self.project.pages:
            if not pg["slots"]:
                continue
            img, _info = render_sheet(self.project, pg, 800, self.colours)
            w = Window.width - dp(28)
            ki = KImage(texture=to_texture(img), size_hint_y=None, height=w * img.size[1]
                        / img.size[0], fit_mode="fill")
            col.add_widget(label(pg["name"], 14, "MUTED", size_hint_y=None, height=dp(24)))
            col.add_widget(ki)
            shown += 1
        if not shown:
            col.add_widget(label("Nothing to print yet.\nAdd some pictures first!", 16,
                                 "MUTED", size_hint_y=None, height=dp(120),
                                 halign="center"))
            self.pdf_btn.disabled = True
        sc.add_widget(col)
        root.add_widget(sc)
        self.sm.transition.direction = "left"
        self.sm.current = "preview"

    def back_editor(self):
        self.sm.transition.direction = "right"
        self.sm.current = "editor"

    def pdf_action(self):
        if self.pdf_path:
            message("Share", pio.share_pdf(self.pdf_path))
        else:
            self.make_pdf()

    def make_pdf(self):
        self.pdf_btn.disabled = True
        self.pdf_note.text = "Printing your pins... 0%"
        pr = self.project
        out = os.path.join(self.user_data_dir, "pdf")
        os.makedirs(out, exist_ok=True)
        path = os.path.join(out, pr.name + ".pdf")

        def progress(done, total):
            Clock.schedule_once(lambda *_: setattr(
                self.pdf_note, "text", f"Printing your pins... {int(100 * done / total)}%"))

        def work():
            try:
                n = pr.export_pdf(path, dpi=300, progress=progress)
                Clock.schedule_once(lambda *_: self._pdf_done(path, n))
            except Exception as ex:  # noqa: BLE001
                Clock.schedule_once(lambda *_: self._pdf_done(None, 0, str(ex)))

        threading.Thread(target=work, daemon=True).start()

    def _pdf_done(self, path, pages, error=""):
        self.pdf_btn.disabled = False
        if not path:
            self.pdf_note.text = f"Oh no! {error}"
            return
        self.pdf_note.text = f"Ready! {pages} sheet{'s' if pages != 1 else ''}."
        self.pdf_btn.text = "Share PDF"
        self.pdf_path = path


def run():
    OzzieApp().run()

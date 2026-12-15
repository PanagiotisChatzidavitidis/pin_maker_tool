"""Small touch-friendly building blocks: pills, cards, a bottom sheet, text prompts."""

from kivy.app import App
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ColorProperty, ListProperty, NumericProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput


def C(name, a=1.0):
    return App.get_running_app().c(name, a)


class Pill(ButtonBehavior, Label):
    """A rounded touch button. kind: "primary", "soft" or "ghost"."""
    bg = ColorProperty([1, 1, 1, 1])
    line = ColorProperty([0, 0, 0, 0])
    round = BooleanProperty(True)
    bg_now = ColorProperty([1, 1, 1, 1])
    line_now = ColorProperty([0, 0, 0, 0])

    def __init__(self, text="", kind="soft", round=True, **kw):
        kw.setdefault("font_size", sp(15))
        kw.setdefault("bold", True)
        super().__init__(text=text, **kw)
        self.round = round
        self.kind = kind
        self.restyle()
        self.bind(state=lambda *_: self._press())

    def restyle(self, kind=None):
        self.kind = kind or self.kind
        if self.kind == "primary":
            self.bg, self.color, self.line = C("TEAL"), C("ON_PRIMARY"), [0, 0, 0, 0]
        elif self.kind == "ghost":
            self.bg, self.color, self.line = [0, 0, 0, 0], C("TEXT"), [0, 0, 0, 0]
        elif self.kind == "on":
            self.bg, self.color, self.line = C("TEAL", .16), C("TEAL_DARK" if not
                                                               App.get_running_app().is_dark
                                                               else "TEAL"), C("TEAL")
        else:
            self.bg, self.color, self.line = C("SAND"), C("TEXT"), C("BORDER")
        self.bg_now, self.line_now = self.bg, self.line

    def _press(self):
        if self.state == "down":
            r, g, b, a = self.bg
            self.bg_now = [r * .9, g * .9, b * .9, max(a, .25)]
        else:
            self.bg_now = self.bg


class Card(BoxLayout):
    bg = ColorProperty([1, 1, 1, 1])
    radius = NumericProperty(dp(18))


class Fill(BoxLayout):
    bg = ColorProperty([1, 1, 1, 1])


def label(text, size=15, colour="TEXT", bold=False, **kw):
    lb = Label(text=text, font_size=sp(size), color=C(colour), bold=bold, **kw)
    return lb


def title(text, **kw):
    kw.setdefault("halign", "left")
    lb = label(text, 22, "TEXT", True, **kw)
    lb.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
    return lb


class Sheet(ModalView):
    """A panel that slides up from the bottom of the screen."""

    def __init__(self, heading, **kw):
        super().__init__(size_hint=(1, None), auto_dismiss=True, background="",
                         background_color=(0, 0, 0, .45), overlay_color=(0, 0, 0, .45),
                         pos_hint={"bottom": 1}, **kw)
        self.box = Card(orientation="vertical", bg=C("CARD"), radius=dp(26),
                        padding=[dp(16), dp(14), dp(16), dp(16)], spacing=dp(8),
                        size_hint=(1, 1))
        self.box.add_widget(label(heading, 18, "TEXT", True, size_hint_y=None, height=dp(34)))
        self.add_widget(self.box)
        self.rows = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        self.rows.bind(minimum_height=self.rows.setter("height"))
        self.scroll = ScrollView(bar_width=0)
        self.scroll.add_widget(self.rows)
        self.box.add_widget(self.scroll)

    def option(self, text, sub="", on=False, callback=None):
        """One tappable row; ``callback()`` runs and the sheet closes."""
        row = Pill(text if not sub else f"{text}\n[size={int(sp(12))}]{sub}[/size]",
                   kind="on" if on else "soft", round=False, markup=True,
                   halign="center", height=dp(60 if sub else 48))
        row.bind(on_release=lambda *_: (self.dismiss(), callback and callback()))
        self.rows.add_widget(row)

    def open_sized(self, rows=None):
        n = rows or len(self.rows.children)
        want = dp(34 + 58 * n + 50)
        self.height = min(want, __import__("kivy.core.window", fromlist=["Window"]).Window.height * .8)
        self.open()


def ask_text(heading, value, ok, button="Save"):
    """A small box asking for a line of text. ``ok(text)`` is called with it."""
    v = ModalView(size_hint=(.9, None), height=dp(190), background="",
                  background_color=(0, 0, 0, .45), overlay_color=(0, 0, 0, .45))
    box = Card(orientation="vertical", bg=C("CARD"), radius=dp(24), padding=dp(16),
               spacing=dp(10))
    box.add_widget(label(heading, 18, "TEXT", True, size_hint_y=None, height=dp(30)))
    ti = TextInput(text=value, multiline=False, font_size=sp(17), size_hint_y=None,
                   height=dp(46), padding=[dp(12), dp(12)], background_normal="",
                   background_active="", background_color=C("FIELD"), foreground_color=C("TEXT"),
                   cursor_color=C("TEAL"), write_tab=False)
    box.add_widget(ti)
    row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(46))
    cancel = Pill("Cancel", "soft")
    go = Pill(button, "primary")
    row.add_widget(cancel)
    row.add_widget(go)
    box.add_widget(row)
    v.add_widget(box)
    cancel.bind(on_release=lambda *_: v.dismiss())

    def done(*_):
        text = ti.text.strip()
        v.dismiss()
        if text:
            ok(text)
    go.bind(on_release=done)
    ti.bind(on_text_validate=done)
    v.open()
    ti.focus = True
    ti.select_all()
    return v


def message(heading, text, button="OK"):
    v = ModalView(size_hint=(.9, None), height=dp(220), background="",
                  background_color=(0, 0, 0, .45), overlay_color=(0, 0, 0, .45))
    box = Card(orientation="vertical", bg=C("CARD"), radius=dp(24), padding=dp(16),
               spacing=dp(10))
    box.add_widget(label(heading, 18, "TEXT", True, size_hint_y=None, height=dp(30)))
    body = label(text, 15, "MUTED", halign="center", valign="middle")
    body.bind(size=lambda w, s: setattr(w, "text_size", (s[0], s[1])))
    box.add_widget(body)
    ok = Pill(button, "primary")
    ok.bind(on_release=lambda *_: v.dismiss())
    box.add_widget(ok)
    v.add_widget(box)
    v.open()
    return v

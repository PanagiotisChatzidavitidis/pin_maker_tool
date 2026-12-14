"""A pin project as plain data: pages, pins, pictures and the .pinproj file they live in.

No windows are involved, so the phone app uses this directly (the desktop app keeps its own
copy of the same rules inside its window code). It reads and writes the very same version 2
files, and also opens the older one-sheet version 1 files.
"""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

from . import filters as filters_mod
from . import ring as ring_mod
from .constants import (BADGE_GAP, CANVAS_EXT, CUSTOM_PIN, DEFAULT_PAPER, PAGE_MARGIN,
                        PAPER_SIZES, cut_dims, default_pin, paper_from_saved, pin_from_saved,
                        sizes_for)
from .imaging import Art, load_source, render_art
from .layout import compute_layout
from .shapes import DEFAULT_SHAPE, SHAPES, mask, outline


def new_page(name, shape=DEFAULT_SHAPE, pin=None, d="32", h="32"):
    """An empty page with its own pin settings."""
    return dict(name=name, shape=shape, pin=pin or default_pin(shape), d=str(d), h=str(h),
                slots={})


def fnum(text, default):
    """A float from text; a comma counts as the decimal mark, junk gives ``default``."""
    try:
        return float(str(text).replace(",", "."))
    except ValueError:
        return default


class Project:
    """Paper (shared by every page) plus a list of pages, each with its own pin."""

    def __init__(self, name="My pins", path=None):
        self.name = name
        self.path = path
        self.paper = DEFAULT_PAPER
        self.paper_w, self.paper_h = "210", "297"       # used by the custom paper
        self.guides = True
        self.pages = [new_page("Page 1")]
        self.missing = []

    # ---- the numbers -------------------------------------------------------------
    def paper_mm(self):
        dims = PAPER_SIZES.get(self.paper)
        if dims is None:
            return (max(10.0, fnum(self.paper_w, 210)), max(10.0, fnum(self.paper_h, 297)))
        return dims

    def params(self, page):
        """Paper and pin sizes in mm for ``page``: the same rules as the desktop app."""
        shape = page["shape"]
        table = sizes_for(shape).get(page["pin"])
        if table is not None and shape == "Round":
            fw = float(table[0])
            fh = fw
        elif table is not None:
            fw, fh = float(table[0]), float(table[1])
        else:
            fw = max(1.0, fnum(page["d"], 32))
            fh_raw = fnum(page["h"], fw)
            fh = fw if shape in ("Round", "Square") else (
                fw * 0.866 if shape == "Triangle" else max(1.0, fh_raw))
        cw, ch = cut_dims(shape, fw, fh)
        pw, ph = self.paper_mm()
        return dict(pw=pw, ph=ph, shape=shape, w=cw, h=ch, fw=fw, fh=fh, fin=fw,
                    d=max(cw, ch), ins=(cw - fw) / 2)

    def layout(self, page):
        p = self.params(page)
        return compute_layout(p["pw"], p["ph"], p["w"], PAGE_MARGIN, BADGE_GAP, p["shape"],
                              p["h"])

    def pin_options(self, shape):
        """[(name, caption)] of the pin sizes offered for a shape."""
        out = []
        for name, data in sizes_for(shape).items():
            cap = "Type your own size" if data is None else (
                data[1] if shape == "Round" else data[2])
            out.append((name, cap))
        return out

    # ---- pages -------------------------------------------------------------------
    def add_page(self, after):
        """A new empty page after page ``after`` with the same pin settings."""
        src = self.pages[after]
        pg = new_page(f"Page {len(self.pages) + 1}", src["shape"], src["pin"], src["d"],
                      src["h"])
        self.pages.insert(after + 1, pg)
        return after + 1

    def duplicate_page(self, i):
        src = self.pages[i]
        pg = dict(src, name=f"{src['name']} copy"[:40],
                  slots={k: a.copy() for k, a in src["slots"].items()})
        self.pages.insert(i + 1, pg)
        return i + 1

    def remove_page(self, i):
        """Remove page ``i`` (the last page can't be removed). Returns the page to show."""
        if len(self.pages) <= 1:
            return 0
        del self.pages[i]
        return min(i, len(self.pages) - 1)

    def set_shape(self, page, shape):
        """Change the shape of a page; the pictures stay, the pin size resets for the shape."""
        page["shape"] = shape
        page["pin"] = default_pin(shape)
        if page["pin"] == CUSTOM_PIN:
            page["d"] = page["h"] = "32"

    # ---- pictures ----------------------------------------------------------------
    def counts(self, page):
        n = len(self.layout(page)["points"])
        return sum(1 for k in page["slots"] if k < n), n

    # ---- saving ------------------------------------------------------------------
    def to_data(self, base):
        images, index = [], {}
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
            return [{"slot": i, "photo": index[a.source.path], "zoom": a.zoom, "cx": a.cx,
                     "cy": a.cy, "angle": a.angle, "flip": bool(a.flip),
                     **({"ring": ring_mod.to_saved(a.ring, base)} if a.ring else {}),
                     **({"filter": filters_mod.to_saved(a.filter)} if a.filter else {})}
                    for i, a in sorted(slots.items())]

        return {"app": "badge-pin-maker", "version": 2, "paper": self.paper,
                "paper_w": self.paper_w, "paper_h": self.paper_h, "guides": bool(self.guides),
                "photos": images,
                "pages": [{"name": pg["name"], "shape": pg["shape"], "pin": pg["pin"],
                           "diameter": pg["d"], "height": pg["h"],
                           "slots": slot_data(pg["slots"])} for pg in self.pages]}

    def save(self, path=None):
        """Write the file (to a temp name first, then swapped in). Returns the path."""
        path = path or self.path
        data = self.to_data(os.path.dirname(os.path.abspath(path)))
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        return path

    @classmethod
    def load(cls, path):
        """Read a .pinproj. Pictures that can't be found leave empty circles; their names are
        in ``project.missing``. Raises ValueError for a file that isn't a project.
        """
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as ex:
            raise ValueError(str(ex))
        if not isinstance(data, dict) or data.get("app") != "badge-pin-maker":
            raise ValueError("This is not an Ozzie's Pin Studio project.")
        base = os.path.dirname(os.path.abspath(path))
        photos = data.get("photos", [])

        def open_one(ph):
            orig, rel = ph.get("path") or "", ph.get("rel") or ""
            for cand in (orig, os.path.join(base, rel) if rel else "",
                         os.path.join(base, os.path.basename(orig)) if orig else ""):
                if cand and os.path.isfile(cand):
                    try:
                        return load_source(cand)
                    except Exception:  # noqa: BLE001
                        pass
            return None

        if len(photos) > 1:
            with ThreadPoolExecutor(max_workers=min(4, len(photos))) as pool:
                sources = list(pool.map(open_one, photos))
        else:
            sources = [open_one(p) for p in photos]
        pr = cls(os.path.splitext(os.path.basename(path))[0], path)
        pr.missing = [os.path.basename(ph.get("path") or "") or "?"
                      for ph, s in zip(photos, sources) if s is None]
        pr.paper, dims = paper_from_saved(data.get("paper"))
        if dims:
            pr.paper_w, pr.paper_h = f"{dims[0]:g}", f"{dims[1]:g}"
        else:
            pr.paper_w = str(data.get("paper_w", "210"))
            pr.paper_h = str(data.get("paper_h", "297"))
        pr.guides = bool(data.get("guides", True))

        def read_slots(raw):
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

        raw_pages = [p for p in data.get("pages", []) if isinstance(p, dict)] or [data]
        pr.pages = []
        for n, rp in enumerate(raw_pages):
            shape = rp.get("shape") if rp.get("shape") in SHAPES else DEFAULT_SHAPE
            pr.pages.append(dict(
                name=str(rp.get("name") or f"Page {n + 1}")[:40], shape=shape,
                pin=pin_from_saved(rp.get("pin"), shape), d=str(rp.get("diameter", "32")),
                h=str(rp.get("height", rp.get("diameter", "32"))),
                slots=read_slots(rp.get("slots", []))))
        return pr

    # ---- printing ----------------------------------------------------------------
    def export_pdf(self, path, dpi=300, progress=None):
        """Write every page that has pictures to a PDF. Returns the number of PDF pages."""
        jobs = []
        for pg in self.pages:
            p = self.params(pg)
            lay = self.layout(pg)
            slots = {k: a for k, a in pg["slots"].items() if k < len(lay["points"])}
            if slots:
                jobs.append(dict(layout=lay, slots=slots, pin={
                    k: p[k] for k in ("shape", "w", "h", "fw", "fh")}))
        if not jobs:
            return 0
        try:
            from .pdf_export import build_pdf_pages
        except ImportError:                   # no reportlab (the phone build leaves it out)
            _raster_pdf(path, jobs, self.guides, dpi, progress)
        else:
            build_pdf_pages(path, jobs, self.guides, dpi, progress)
        return len(jobs)


def safe_name(text):
    """A file-name-safe version of a project name."""
    text = re.sub(r'[\\/:*?"<>|]+', " ", str(text)).strip(" .")
    return text[:60] or "My pins"


def unique_path(folder, name):
    """folder/name.pinproj, or name 2, name 3... if that exists."""
    name = safe_name(name)
    path = os.path.join(folder, name + CANVAS_EXT)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{name} {n}{CANVAS_EXT}")
        n += 1
    return path


def _raster_pdf(path, jobs, guides, dpi, progress):
    """The same sheets as build_pdf_pages, but drawn as pictures with Pillow only and saved as
    a PDF. Used where reportlab isn't installed. Cut lines and crop ticks are part of the
    picture, so the PDF is bigger and its lines aren't vector, but it prints the same.
    """
    from PIL import Image, ImageDraw
    k = dpi / 25.4
    total = sum(len(j["slots"]) for j in jobs)
    done = 0
    pages = []
    for job in jobs:
        lay, pin = job["layout"], job["pin"]
        img = Image.new("RGB", (round(lay["page_w"] * k), round(lay["page_h"] * k)), "white")
        dr = ImageDraw.Draw(img)
        cut = outline(pin["shape"], pin["w"], pin["h"])
        face = outline(pin["shape"], pin["fw"], pin["fh"])
        for idx, (cx, cy) in enumerate(lay["points"]):
            art = job["slots"].get(idx)
            if art is None:
                continue
            X, Y = cx * k, cy * k
            pic = render_art(art, pin["w"], k, h_mm=pin["h"],
                             face=(pin["shape"], pin["fw"], pin["fh"])).convert("RGB")
            m = mask(pin["shape"], pic.size[0], pic.size[1])
            img.paste(pic, (round(X - pic.size[0] / 2), round(Y - pic.size[1] / 2)), m)
            poly = [(X + x * k, Y + y * k) for x, y in cut]
            dr.line(poly + [poly[0]], fill=(140, 140, 140), width=max(1, round(k * 0.25)))
            if guides and pin["fw"] < pin["w"] and pin["fh"] < pin["h"]:
                fp = [(X + x * k, Y + y * k) for x, y in face]
                dr.line(fp + [fp[0]], fill=(190, 190, 190), width=max(1, round(k * 0.2)))
            rx, ry, t, o = pin["w"] / 2 * k, pin["h"] / 2 * k, 2 * k, 0.4 * k
            for a, b, c, d in ((X, Y - ry - o - t, X, Y - ry - o), (X, Y + ry + o, X, Y + ry + o + t),
                               (X - rx - o - t, Y, X - rx - o, Y), (X + rx + o, Y, X + rx + o + t, Y)):
                dr.line((a, b, c, d), fill=(50, 50, 50), width=max(1, round(k * 0.25)))
            done += 1
            if progress:
                progress(done, total)
        pages.append(img)
    pages[0].save(path, "PDF", resolution=dpi, save_all=True, append_images=pages[1:])

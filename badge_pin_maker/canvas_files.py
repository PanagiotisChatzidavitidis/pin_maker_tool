"""Peeking into saved project (.pinproj) files for the start screen's list.

This is deliberately cheap: it reads names, sizes and where the first image sits, but never
loads a full-size image, so listing many projects stays fast.
"""

import json
import os

from .shapes import SHAPES
from .constants import paper_from_saved, paper_short, pin_from_saved, pin_short


def _resolve_image(ph, base):
    """Find an image referenced by a canvas (absolute path, relative path, same folder)."""
    orig = ph.get("path") or ""
    rel = ph.get("rel") or ""
    for cand in (orig, os.path.join(base, rel) if rel else "",
                 os.path.join(base, os.path.basename(orig)) if orig else ""):
        if cand and os.path.isfile(cand):
            return cand
    return None


def read_canvas_info(path):
    """Cheap summary of a .pinproj for the list (no full-res image loading)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        mtime = os.path.getmtime(path)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("app") != "badge-pin-maker":
        return None
    paper = paper_short(paper_from_saved(str(data.get("paper", "")))[0])
    # version 2 files have a list of pages, older ones are a single sheet
    pages = [p for p in data.get("pages", []) if isinstance(p, dict)] or [data]
    first = pages[0]
    shape = first.get("shape") if first.get("shape") in SHAPES else "Round"
    pin = pin_short(pin_from_saved(str(first.get("pin", "")), shape), first.get("diameter"),
                    shape, first.get("height"))
    if len({(p.get("shape"), p.get("pin"), p.get("diameter"), p.get("height"))
            for p in pages}) > 1:
        pin = "Mixed pins"
    slots = [(n, s) for n, p in enumerate(pages) for s in p.get("slots", [])
             if isinstance(s, dict)]
    info = dict(path=path, name=os.path.splitext(os.path.basename(path))[0],
                mtime=mtime, paper=paper, pin=pin, pins=len(slots), pages=len(pages), art=None)
    base = os.path.dirname(os.path.abspath(path))
    images = data.get("photos", [])
    for _n, sl in sorted(slots, key=lambda t: (t[0], t[1].get("slot", 0))):
        try:
            image = _resolve_image(images[int(sl["photo"])], base)
            if image:
                info["art"] = (image, float(sl.get("zoom", 1.0)), float(sl.get("cx", 0.5)),
                               float(sl.get("cy", 0.5)), float(sl.get("angle", 0.0)))
                break
        except (KeyError, ValueError, TypeError, IndexError, AttributeError):
            continue
    return info

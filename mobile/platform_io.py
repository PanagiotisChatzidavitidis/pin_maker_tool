"""The few things that differ between a phone and a computer: where files live, picking
pictures and sharing the PDF. Everything else in the app is the same on both.
"""

import os
import shutil

from kivy.utils import platform


def is_android():
    return platform == "android"


def projects_dir(app):
    d = os.path.join(app.user_data_dir, "Projects")
    os.makedirs(d, exist_ok=True)
    return d


def pictures_dir(app):
    d = os.path.join(projects_dir(app), "pictures")
    os.makedirs(d, exist_ok=True)
    return d


def pick_images(callback, multiple=True, mime="image/*"):
    """Ask for pictures. ``callback(list_of_private_paths)`` is called with copies stored in
    the app's own folder (Android) or the chosen files (computer, see app.py).
    Returns False when the app has to show its own file chooser instead.
    """
    if not is_android():
        return False
    from androidstorage4kivy import Chooser, SharedStorage

    def got(shared_list):
        ss = SharedStorage()
        paths = [p for p in (ss.copy_from_shared(s) for s in shared_list or []) if p]
        callback(paths)

    pick_images._chooser = Chooser(got)           # keep it alive until it answers
    pick_images._chooser.choose_content(mime, multiple=multiple)
    return True


def share_pdf(path):
    """Open the phone's share sheet for the PDF. Returns a short message for the user."""
    if not is_android():
        return f"Saved on your computer:\n{path}"
    try:
        from androidstorage4kivy import SharedStorage, ShareSheet
        shared = SharedStorage().copy_to_shared(path)
        if shared:
            ShareSheet().share_file(shared)
            return "Pick where to send it."
    except Exception as ex:  # noqa: BLE001
        return f"I couldn't open the share sheet ({ex}). The PDF is at:\n{path}"
    return f"The PDF is at:\n{path}"


def import_picture(app, src):
    """Copy a picture into the app's pictures folder (so the project keeps working)."""
    base, ext = os.path.splitext(os.path.basename(src))
    dst = os.path.join(pictures_dir(app), base + ext)
    n = 2
    while os.path.exists(dst) and not _same(src, dst):
        dst = os.path.join(pictures_dir(app), f"{base} {n}{ext}")
        n += 1
    if not os.path.exists(dst):
        shutil.copy(src, dst)
    return dst


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False

#!/usr/bin/env python3
"""Make sure the shared core (everything the phone app uses) never needs tkinter.

    python scripts/check_core_headless.py
"""

import importlib
import os
import sys

sys.modules["tkinter"] = None            # any `import tkinter` now fails loudly
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CORE = ("constants", "shapes", "layout", "filters", "ring", "imaging", "palettes",
        "canvas_files", "project", "paths", "version")
bad = []
for name in CORE:
    try:
        importlib.import_module("badge_pin_maker." + name)
    except Exception as ex:  # noqa: BLE001
        bad.append(f"{name}: {ex}")
if bad:
    sys.exit("The shared core needs a window toolkit:\n  " + "\n  ".join(bad))
print("The shared core runs without tkinter:", ", ".join(CORE))

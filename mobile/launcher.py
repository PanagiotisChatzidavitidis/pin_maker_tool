"""Start the phone app. On a phone this just runs it. On a computer it opens a window the
shape of a phone, so you can try the touch screens without a phone.

    python run_phone.py                   a Pixel-sized phone (default)
    python run_phone.py --list            show the phones you can pick
    python run_phone.py --device small    a small old phone
    python run_phone.py --device tablet   a tablet
    python run_phone.py --landscape       turn it sideways
    python run_phone.py --fresh           start as a first-time user (tour, no projects)
    python run_phone.py --no-sim          a normal resizable window

Mouse: click = tap, drag = swipe, mouse wheel on the crop screen = zoom.
Right-click leaves a second finger (a red dot) for pinch: right-click, then drag with the
left button. Esc = the phone's Back button.
"""

import argparse
import os
import shutil
import sys
import tempfile

# name: (pixel width, pixel height, density = how many pixels per Android "dp", label)
DEVICES = {
    "pixel": (1080, 2400, 2.625, "Pixel 7 (default)"),
    "galaxy": (1080, 2340, 2.8125, "Samsung Galaxy S-series"),
    "compact": (1080, 1920, 2.625, "Older 16:9 phone"),
    "small": (720, 1280, 2.0, "Small budget phone"),
    "big": (1440, 3120, 3.5, "Large flagship phone"),
    "tablet": (1600, 2560, 2.0, "10 inch tablet"),
}


def _on_android():
    return "ANDROID_ARGUMENT" in os.environ or "ANDROID_STORAGE" in os.environ


def _screen_height():
    """The height of the computer's screen in pixels (0 if we can't tell)."""
    try:
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        h = root.winfo_screenheight()
        root.destroy()
        return h
    except Exception:  # noqa: BLE001
        return 0


def main(argv=None):
    # Kivy would try to read our options (--device ...) as its own and refuse them.
    os.environ["KIVY_NO_ARGS"] = "1"
    if _on_android():
        from mobile.app import run
        return run()

    ap = argparse.ArgumentParser(description="Ozzie's Pin Studio, phone version")
    ap.add_argument("--device", default="pixel", help="phone to pretend to be (see --list)")
    ap.add_argument("--list", action="store_true", help="show the phones and quit")
    ap.add_argument("--landscape", action="store_true", help="hold the phone sideways")
    ap.add_argument("--scale", type=float, default=0,
                    help="window size, 0.3 = small ... 1 = real pixels (default: fits screen)")
    ap.add_argument("--fresh", action="store_true",
                    help="use an empty temporary data folder (shows the first-run tour)")
    ap.add_argument("--no-sim", action="store_true", help="plain resizable window")
    ap.add_argument("--gl", choices=["default", "sdl2", "angle"], default="default",
                    help="try --gl angle if the window comes up black")
    args = ap.parse_args(argv)

    if args.list:
        for key, (w, h, d, label) in DEVICES.items():
            print(f"  {key:9s} {w} x {h}   {w / d:.0f} x {h / d:.0f} dp   {label}")
        return None
    if args.device not in DEVICES:
        sys.exit(f"Unknown phone '{args.device}'. Run with --list to see the choices.")

    if args.gl != "default":
        os.environ["KIVY_GL_BACKEND"] = "angle_sdl2" if args.gl == "angle" else "sdl2"

    if args.fresh:
        os.environ["OZZIE_DATA_DIR"] = tempfile.mkdtemp(prefix="ozzie-phone-")
        print("Fresh data folder:", os.environ["OZZIE_DATA_DIR"])

    if not args.no_sim:
        w, h, density, label = DEVICES[args.device]
        if args.landscape:
            w, h = h, w
        scale = args.scale
        if not scale:
            screen = _screen_height() or 1000
            scale = min(1.0, (screen * 0.86) / h)
        # The window is the phone's screen scaled down; the density is scaled the same way,
        # so every button is the same size in dp as it would be on the real phone.
        os.environ["KIVY_METRICS_DENSITY"] = f"{density * scale:.4f}"
        os.environ["KIVY_DPI"] = f"{160 * density * scale:.2f}"
        from kivy.config import Config
        Config.set("graphics", "width", str(round(w * scale)))
        Config.set("graphics", "height", str(round(h * scale)))
        Config.set("graphics", "resizable", "0")
        Config.set("graphics", "position", "auto")
        Config.set("input", "mouse", "mouse,multitouch_on_demand")
        print(f"Pretending to be: {label}, {w / density:.0f} x {h / density:.0f} dp "
              f"(window scaled to {scale:.0%}). Esc = Back.")

    from mobile.app import run
    return run()


if __name__ == "__main__":
    main()

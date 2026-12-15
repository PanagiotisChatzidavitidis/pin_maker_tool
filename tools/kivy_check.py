#!/usr/bin/env python3
"""Find out why the phone app window is black (a graphics problem on some Windows PCs).

    python tools/kivy_check.py

It opens a tiny Kivy window (a red square and the word "hello") for 4 seconds with each of
Kivy's graphics modes, and asks whether you could see it. It then tells you which mode to use.
"""

import os
import subprocess
import sys

CHILD = r'''
import os
os.environ["KIVY_NO_ARGS"] = "1"
from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.uix.label import Label

class T(App):
    def build(self):
        root = Label(text="hello", font_size=60)
        with root.canvas.before:
            Color(1, 0, 0, 1)
            Rectangle(pos=(60, 60), size=(200, 200))
        Clock.schedule_once(lambda *_: self.stop(), 4)
        return root

T().run()
'''

MODES = [("default", None), ("sdl2", "sdl2"), ("angle", "angle_sdl2")]


def main():
    seen = []
    for name, backend in MODES:
        env = dict(os.environ)
        env.pop("KIVY_GL_BACKEND", None)
        if backend:
            env["KIVY_GL_BACKEND"] = backend
        print(f"\nOpening a test window with graphics mode '{name}' for 4 seconds...")
        subprocess.run([sys.executable, "-c", CHILD], env=env, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        ok = input("Did you see a RED square and the word 'hello'? (y/n) ").strip().lower() == "y"
        seen.append((name, backend, ok))
        if ok:
            break
    good = [m for m in seen if m[2]]
    print()
    if not good:
        print("None of the modes drew anything, so Kivy can't use your graphics right now.")
        print("Try: update your graphics driver (AMD / Intel / NVIDIA), then run this again.")
        print("Or try a different Python from python.org (3.11 or 3.12), not the Store version.")
        return
    name, backend, _ = good[0]
    if name == "default":
        print("Kivy draws fine, so the black window is something in Ozzie's phone app.")
        print("Tell Claude, and send the first lines the app prints.")
    else:
        print(f"Use graphics mode '{name}'. In PowerShell:")
        print(f"    $env:KIVY_GL_BACKEND='{backend}'; python run_phone.py")
        print("or just:  python run_phone.py --gl angle" if name == "angle" else "")


if __name__ == "__main__":
    main()

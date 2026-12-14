"""Entry point for the Android app (Buildozer needs a file called main.py).

On a computer, run the desktop app with:  python badge_maker.py
To try the phone version on a computer:   python main.py
"""

from mobile.app import run

if __name__ == "__main__":
    run()

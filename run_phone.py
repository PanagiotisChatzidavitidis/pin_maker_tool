"""Start the phone app.

On a computer this opens a window shaped like a phone (see mobile/launcher.py for options):
    python run_phone.py
On Android this file is what the APK starts (Buildozer needs it to be called main.py).
"""

from mobile.launcher import main

if __name__ == "__main__":
    main()

# tools/ — build helpers (not part of the app)

| File | What it does |
| --- | --- |
| `build_exe.py` | Packs the PC app into one executable (PyInstaller) |
| `windows_installer.iss` | Inno Setup script that wraps that .exe into a Setup installer |
| `make_icon.py` | Makes the app icon (.ico / .icns) from Ozzie's picture |
| `kivy_check.py` | Finds out why the phone app shows a black window (tries Kivy graphics modes) |
| `check_core_headless.py` | Checks the shared core never needs tkinter (the phone depends on it) |

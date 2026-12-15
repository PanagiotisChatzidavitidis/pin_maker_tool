# badge_pin_maker/ — the program

**Shared core** (plain Python, no windows; the phone app uses these too): `constants`, `shapes`,
`layout`, `imaging`, `filters`, `ring`, `scene`, `envs`, `palettes`, `project`, `canvas_files`,
`pdf_export`, `paths`, `settings`, `version`.

**PC windows:** `ui/` (tkinter). Start it with `python run_desktop.py` from the top folder.

Rule: nothing in the core may import `ui/` or `tkinter`. `python tools/check_core_headless.py` checks it.

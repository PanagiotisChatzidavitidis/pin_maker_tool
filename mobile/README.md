# mobile/ — the phone app

Touch-first Ozzie's Pin Studio (Kivy). Reuses `badge_pin_maker/` (layout, shapes, filters,
rings, themes, the `.pinproj` file format); it never imports `badge_pin_maker/ui/` (that is the PC window code).

| File | What it is |
| --- | --- |
| `launcher.py` | Starts the app; on a PC it makes a phone-shaped window (`python run_phone.py`) |
| `app.py` | All the screens: Home, Editor, Crop, Preview, themes, tour |
| `cropview.py` | The crop area: drag to move, pinch / mouse wheel to zoom |
| `sheetimg.py` | Draws a whole sheet as one picture |
| `widgets.py` | Buttons, cards, bottom sheets, text prompts |
| `platform_io.py` | The bits that differ on Android: file picker, share sheet, folders |
| `theme.py` | The cosy palettes as Kivy colours |
| `pin_widgets.kv` | Look of the pill buttons and cards |

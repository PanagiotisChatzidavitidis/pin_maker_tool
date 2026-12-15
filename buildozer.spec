[app]
title = Ozzie's Pin Studio
package.name = ozziespinstudio
package.domain = org.ozzie
version = 1.0.0

# main.py at the top of the project starts the phone app (mobile/app.py).
source.dir = .
source.include_exts = py,png,kv,json
source.include_patterns = assets/Ozzie.png,assets/icon.png
# The desktop window code and build scripts are not needed on the phone.
source.exclude_dirs = badge_pin_maker/ui, tools, .github, tests, bin, .buildozer, build, dist
source.exclude_patterns = run_desktop.py, run_phone.py, README.md

# reportlab is left out on purpose: on the phone the PDF is drawn with Pillow (see
# badge_pin_maker/project.py), which builds reliably under python-for-android.
# Python 3.11 and an older, proven python-for-android release: the newest ones default to
# Python 3.13 and fail to find Pillow/Kivy builds for Android.
requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0,pillow,pyjnius,android,androidstorage4kivy

icon.filename = %(source.dir)s/assets/icon.png
presplash.filename = %(source.dir)s/assets/icon.png
orientation = portrait
fullscreen = 0

# Pictures are picked with the system picker and the PDF is shared with the system share
# sheet, so no storage permission is needed on current Android versions.
android.permissions = READ_EXTERNAL_STORAGE
android.api = 34
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.enable_androidx = True
android.ndk = 25b
android.ndk_api = 24
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 1

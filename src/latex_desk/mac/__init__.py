"""Builds LaTeX Desk.app in the user's Applications folder.

The app is a small Objective-C program (main.m) compiled on this Mac with
Apple's command line tools, so nothing prebuilt has to be trusted or signed.
"""

import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import __version__

HERE = Path(__file__).parent
BUNDLE_ID = "io.github.arinavsar-1.latex-desk"
FOLDER_NOTE = "LaTeX Desk opens and compiles papers you keep in this folder."


def _info(app):
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            return plistlib.load(f)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return {}


def app_path():
    """~/Applications/LaTeX Desk.app, or the next free name if another app has it."""
    folder = Path.home() / "Applications"
    for name in ("LaTeX Desk", "LaTeX Desk (Python)"):
        app = folder / (name + ".app")
        if not app.exists() or _info(app).get("CFBundleIdentifier") == BUNDLE_ID:
            return app
    raise OSError("%s is another app. Rename or remove it first." % app)


def _build_id():
    h = hashlib.sha256(sys.executable.encode())
    for name in ("main.m", "icon.icns", "__init__.py"):
        h.update((HERE / name).read_bytes())
    return __version__ + "-" + h.hexdigest()[:16]


def ensure_app():
    """Build the app if it is missing or out of date. Returns (path, built)."""
    app, build = app_path(), _build_id()
    if _info(app).get("LDBuild") == build:
        return app, False
    app.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent, prefix=".latex-desk-") as tmp:
        new = Path(tmp) / app.name
        (new / "Contents" / "MacOS").mkdir(parents=True)
        (new / "Contents" / "Resources").mkdir()
        shutil.copyfile(HERE / "icon.icns", new / "Contents" / "Resources" / "icon.icns")
        info = {
            "CFBundleIdentifier": BUNDLE_ID,
            "CFBundleName": "LaTeX Desk",
            "CFBundleDisplayName": app.stem,
            "CFBundleExecutable": "LaTeX Desk",
            "CFBundleIconFile": "icon",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "11.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
            "NSDocumentsFolderUsageDescription": FOLDER_NOTE,
            "NSDesktopFolderUsageDescription": FOLDER_NOTE,
            "NSDownloadsFolderUsageDescription": FOLDER_NOTE,
            "LDPython": sys.executable,
            "LDBuild": build,
        }
        with open(new / "Contents" / "Info.plist", "wb") as f:
            plistlib.dump(info, f)
        _tool(["xcrun", "clang", "-fobjc-arc", "-O1", "-mmacosx-version-min=11.0", "-framework", "Cocoa",
               "-framework", "WebKit", str(HERE / "main.m"), "-o", str(new / "Contents" / "MacOS" / "LaTeX Desk")])
        _tool(["codesign", "--force", "--sign", "-", str(new)])
        if app.exists():
            os.rename(app, Path(tmp) / "old.app")
        os.rename(new, app)
    return app, True


def _tool(args):
    r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if r.returncode:
        raise OSError((r.stderr or r.stdout).strip() or args[0] + " failed")

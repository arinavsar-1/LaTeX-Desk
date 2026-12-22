"""Finds the TeX installation that compiles papers, and helps to install one."""

import os
import shutil
import subprocess
import sys
import webbrowser

DOWNLOAD = "https://www.tug.org/mactex/mactex-download.html"
# The same places the page looks in, before the usual PATH.
PLACES = ["/Library/TeX/texbin", "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
_PATH = os.pathsep.join(PLACES)


def find_tex():
    path = _PATH + os.pathsep + os.environ.get("PATH", "")
    return shutil.which("latexmk", path=path) or shutil.which("pdflatex", path=path)


def _yes(question):
    if not sys.stdin.isatty():
        return False
    try:
        return input(question + " [Y/n] ").strip().lower() in ("", "y", "yes")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def require_tex():
    """True if TeX is installed, or got installed now."""
    if find_tex():
        return True
    if sys.platform != "darwin":
        print("LaTeX Desk needs TeX Live with latexmk. Install it, then run latex-desk again.")
        return False
    print("LaTeX Desk needs MacTeX, which isn't installed. It is a download of several GB.")
    brew = shutil.which("brew", path=_PATH + os.pathsep + os.environ.get("PATH", ""))
    if brew:
        if _yes("Install it now with Homebrew? Your Mac will ask for your password."):
            # Newer Homebrew may ask the same question again.
            subprocess.run([brew, "install", "--cask", "mactex-no-gui"], env={**os.environ, "HOMEBREW_NO_ASK": "1"})
            if find_tex():
                return True
            print("MacTeX wasn't installed.")
    elif _yes("Open the MacTeX download page now?"):
        webbrowser.open(DOWNLOAD)
    print("Install MacTeX from %s\nThen run latex-desk again." % DOWNLOAD)
    return False

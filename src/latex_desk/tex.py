"""Finds the TeX installation that compiles papers."""

import os
import shutil
import sys

# The same places the page looks in, before the usual PATH.
PLACES = ["/Library/TeX/texbin", "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]


def find_tex():
    path = os.pathsep.join(PLACES + [os.environ.get("PATH", "")])
    return shutil.which("latexmk", path=path) or shutil.which("pdflatex", path=path)


def needs_mactex():
    """On a Mac the window opens anyway, and the page asks for MacTeX (desktop.js)."""
    return sys.platform == "darwin" and not find_tex()


OPERATIONS = {"needsMacTeX": needs_mactex}

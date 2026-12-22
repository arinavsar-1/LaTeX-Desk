"""The latex-desk command."""

import argparse
import json
import os
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__
from .server import HOST, DeskServer

# A fixed port, because browsers keep the page's settings per address.
PORT = 47823
# Browsers that can show a page in a window of its own, without tabs.
APP_BROWSERS = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"]


def state_file(port):
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "LaTeX Desk"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "latex-desk"
    return base / ("server-%d.json" % port)


def write_state(path, secret):
    """Keep the launch secret where only this user can read it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"secret": secret}, f)


def running_url(port):
    """If LaTeX Desk already runs on this port, get a new link from it."""
    try:
        secret = json.loads(state_file(port).read_text())["secret"]
        request = urllib.request.Request(
            "http://%s:%d/api/launch" % (HOST, port), data=b"", headers={"X-Launch-Secret": secret}
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=5) as r:
            return json.load(r)["url"]
    except (OSError, ValueError, KeyError):
        return None


def open_window(url, use_tab=False):
    if sys.platform == "darwin" and not use_tab:
        for name in APP_BROWSERS:
            if any((d / (name + ".app")).exists() for d in (Path("/Applications"), Path.home() / "Applications")):
                if subprocess.run(["open", "-na", name, "--args", "--app=" + url], capture_output=True).returncode == 0:
                    return True
    return webbrowser.open(url)


def main(argv=None):
    p = argparse.ArgumentParser(prog="latex-desk", description="A local LaTeX editor. Press Ctrl+C here to quit it.")
    p.add_argument("--port", type=int, default=PORT, help="port to use on this computer (default %(default)s)")
    p.add_argument("--tab", action="store_true", help="open a tab in your default browser, not a separate window")
    p.add_argument("--no-open", action="store_true", help="only print the link")
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    a = p.parse_args(argv)

    if os.name != "posix":
        sys.exit("LaTeX Desk is made for macOS and doesn't run on Windows.")
    try:
        server = DeskServer(a.port)
    except OSError as e:
        url = running_url(a.port)
        if not url:
            sys.exit("Can't use port %d (%s). Try: latex-desk --port %d" % (a.port, e.strerror, a.port + 1))
        print("LaTeX Desk is already running. Opening it again.")
        if a.no_open or not open_window(url, a.tab):
            print("Open this link: " + url)
        return

    port = server.server_address[1]
    state = state_file(port)
    write_state(state, server.launch_secret)
    print("LaTeX Desk is running. Keep this Terminal window open, and press Ctrl+C to quit.", flush=True)
    if a.no_open or not open_window(server.launch_url(), a.tab):
        print("Open this link (it works once): " + server.launch_url(), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLaTeX Desk stopped.")
    finally:
        server.server_close()
        state.unlink(missing_ok=True)

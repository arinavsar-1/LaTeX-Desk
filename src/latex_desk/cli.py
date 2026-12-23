"""The latex-desk command."""

import argparse
import json
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__, openai
from .server import HOST, DeskServer
from .tex import find_tex

# A fixed port, because browsers keep the page's settings per address.
PORT = 47823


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


def open_app():
    """Build LaTeX Desk.app if needed, and open it. Returns False if that can't be done."""
    from . import mac

    try:
        if not mac.app_path().exists():
            print("Setting up the LaTeX Desk app...", flush=True)
        app, built = mac.ensure_app()
        subprocess.run(["open", str(app)], check=True)
    except (OSError, subprocess.CalledProcessError) as e:
        print("Couldn't set up the Mac app, so LaTeX Desk will open in your browser.\n%s" % e, file=sys.stderr)
        print("If Apple's command line tools are missing, run: xcode-select --install", file=sys.stderr)
        return False
    if built:
        print("LaTeX Desk is in your Applications folder: %s" % app)
        print("From now on you can open it like any other app. If it was open already, quit it and open it again.")
    return True


def stop_with_app(server):
    """The app holds our standard input open. When it goes away, stop."""
    try:
        while sys.stdin.buffer.read(1024):
            pass
    finally:
        server.shutdown()


def main(argv=None):
    p = argparse.ArgumentParser(prog="latex-desk", description="A local LaTeX editor.")
    p.add_argument("--port", type=int, default=PORT, help="port to use on this computer (default %(default)s)")
    p.add_argument("--tab", action="store_true", help="use a browser tab instead of the Mac app")
    p.add_argument("--no-open", action="store_true", help="only print a link to open in a browser")
    p.add_argument("--skip-tex-check", action="store_true", help="open even if no TeX installation is found")
    p.add_argument("--for-app", action="store_true", help=argparse.SUPPRESS)  # how LaTeX Desk.app starts us
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    a = p.parse_args(argv)

    if os.name != "posix":
        sys.exit("LaTeX Desk is made for macOS and doesn't run on Windows.")
    # On a Mac, the page itself asks for MacTeX if it's missing.
    if sys.platform != "darwin" and not a.skip_tex_check and not find_tex():
        sys.exit("LaTeX Desk needs TeX Live with latexmk. Install it, then run latex-desk again.")
    if sys.platform == "darwin" and not (a.tab or a.no_open or a.for_app) and open_app():
        return
    try:
        server = DeskServer(a.port)
    except OSError as e:
        url = running_url(a.port)
        if not url:
            sys.exit("Can't use port %d (%s). Try: latex-desk --port %d" % (a.port, e.strerror, a.port + 1))
        if a.for_app:
            print(url, flush=True)
            return
        print("LaTeX Desk is already running. Opening it again.")
        if a.no_open or not webbrowser.open(url):
            print("Open this link: " + url)
        return

    threading.Thread(target=openai.remove_old_sign_in, daemon=True).start()
    port = server.server_address[1]
    state = state_file(port)
    write_state(state, server.launch_secret)
    if a.for_app:
        threading.Thread(target=stop_with_app, args=(server,), daemon=True).start()
        print(server.launch_url(), flush=True)
    else:
        print("LaTeX Desk is running. Keep this Terminal window open, and press Ctrl+C to quit.", flush=True)
        if a.no_open or not webbrowser.open(server.launch_url()):
            print("Open this link (it works once): " + server.launch_url(), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLaTeX Desk stopped.")
    finally:
        server.server_close()
        state.unlink(missing_ok=True)

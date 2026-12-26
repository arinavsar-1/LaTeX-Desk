#!/bin/bash
# Runs on a Mac: builds the app, opens it, and checks that it works and quits cleanly.
# It writes to ~/LaTeX, so it is meant for a test machine.
set -eu
mkdir -p shots ~/LaTeX/sample
shot() { screencapture -x "shots/$1.png" || true; }
fail() { echo "FAIL $1"; shot failed; exit 1; }
wait_for() { for _ in $(seq 60); do if eval "$2"; then echo "ok   $1"; return; fi; sleep 0.5; done; fail "$1"; }

cat > ~/LaTeX/sample/main.tex <<'T'
\documentclass{article}
\begin{document}
\title{A sample paper}\author{A. Author}\maketitle
Hello from LaTeX Desk. $E = mc^2$
\end{document}
T

APP="$HOME/Applications/LaTeX Desk.app"
latex-desk
[ -d "$APP" ] || fail "app was made"
codesign --verify "$APP" && echo "ok   signature"
wait_for "app runs" 'pgrep -xq "LaTeX Desk"'
wait_for "server runs" 'pgrep -fq "latex_desk --for-app"'
wait_for "page connected" 'lsof -nP -iTCP:47823 -sTCP:ESTABLISHED | grep -v Python | grep -q com.apple'
sleep 4; shot 1-open
osascript -e 'tell application "System Events" to tell process "LaTeX Desk" to get {position, size} of window 1' || true
osascript -e 'tell application "System Events" to tell process "LaTeX Desk" to get name of menu bar items of menu bar 1' || true

osascript -e 'tell application "System Events" to tell process "LaTeX Desk" to click menu item "Settings…" of menu 1 of menu bar item "LaTeX Desk" of menu bar 1' || fail "Settings is in the LaTeX Desk menu"
echo "ok   Settings in the menu bar"; sleep 1; shot 1b-settings
osascript -e 'tell application "System Events" to key code 53'

before=$(stat -f %m "$APP/Contents/Info.plist")
latex-desk
[ "$before" = "$(stat -f %m "$APP/Contents/Info.plist")" ] || fail "second start keeps the app"
[ "$(pgrep -x "LaTeX Desk" | wc -l)" -eq 1 ] || fail "second start keeps one window"
echo "ok   second start"

# The Trash is a Mac service.
python - <<'P'
from pathlib import Path
from latex_desk import files
p = Path.home() / "LaTeX" / "sample" / "old notes.txt"
p.write_text("x")
files.trash(str(p))
assert not p.exists()
print("ok   move to Trash")
P

# Open the sample from the Projects list, compile with the keyboard, then type and quit at once.
key() { osascript -e "tell application \"System Events\" to $1"; }
osascript -e 'tell application "LaTeX Desk" to activate'
key 'keystroke "p" using command down'; sleep 1; shot 2-search
key 'keystroke "sample"'; sleep 1; key 'keystroke return'
sleep 3; shot 3-project
key 'keystroke return using command down'
wait_for "compiles" '[ -f ~/LaTeX/sample/.texbuild/main.pdf ]'
sleep 4; shot 4-compiled
key 'keystroke "p" using command down'; sleep 1
key 'keystroke "main.tex"'; sleep 1; key 'keystroke return'; sleep 1
key 'key code 126 using command down' # top of the file
key 'keystroke "% A sentense typed just before quitting"'; key 'keystroke return'

osascript -e 'tell application "LaTeX Desk" to quit'
wait_for "app quits" '! pgrep -xq "LaTeX Desk"'
wait_for "server stops with it" '! pgrep -fq "latex_desk --for-app"'

open "$APP"
wait_for "opens from Finder" 'lsof -nP -iTCP:47823 -sTCP:ESTABLISHED | grep -v Python | grep -q com.apple'
[ "$(grep -c 'typed just before quitting' ~/LaTeX/sample/main.tex)" = 1 ] || fail "saves on quit"
echo "ok   saves on quit"
sleep 6; shot 5-reopened
pkill -9 -x "LaTeX Desk"
wait_for "server stops after a crash" '! pgrep -fq "latex_desk --for-app"'

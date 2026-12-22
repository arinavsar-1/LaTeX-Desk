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
wait_for "page connected" 'lsof -nP -iTCP:47823 -sTCP:ESTABLISHED | grep -qi webkit'
sleep 4; shot 1-open

before=$(stat -f %m "$APP/Contents/Info.plist")
latex-desk
[ "$before" = "$(stat -f %m "$APP/Contents/Info.plist")" ] || fail "second start keeps the app"
[ "$(pgrep -x "LaTeX Desk" | wc -l)" -eq 1 ] || fail "second start keeps one window"
echo "ok   second start"

# Trash and spelling use Mac services.
python - <<'P'
from pathlib import Path
from latex_desk import files
p = Path.home() / "LaTeX" / "sample" / "old notes.txt"
p.write_text("x")
files.trash(str(p))
assert not p.exists()
print("ok   move to Trash")
P

osascript -e 'tell application "LaTeX Desk" to quit'
wait_for "app quits" '! pgrep -xq "LaTeX Desk"'
wait_for "server stops with it" '! pgrep -fq "latex_desk --for-app"'

open "$APP"
wait_for "opens from Finder" 'lsof -nP -iTCP:47823 -sTCP:ESTABLISHED | grep -qi webkit'
sleep 3; shot 2-reopened
pkill -9 -x "LaTeX Desk"
wait_for "server stops after a crash" '! pgrep -fq "latex_desk --for-app"'

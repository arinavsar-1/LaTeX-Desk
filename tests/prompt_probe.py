"""Shows what the MacTeX question prints on a real terminal, and whether a typed answer arrives."""
import fcntl, os, pty, select, struct, sys, termios, time
CODE = "from latex_desk.tex import _yes; print('ANSWER', _yes('Install it now with Homebrew? Your Mac will ask for your password.'), flush=True)"

def read(fd, secs):
    out, end = b"", time.time() + secs
    while time.time() < end:
        if select.select([fd], [], [], 0.2)[0]:
            try: out += os.read(fd, 4096)
            except OSError: break
    return out

for term in (None, "dumb", "xterm-256color"):
    for size in ((0, 0), (24, 80), (24, 60)):
        for key in (b"y\r", b"y\n"):
            pid, fd = pty.fork()
            if pid == 0:
                os.environ.pop("TERM", None)
                if term: os.environ["TERM"] = term
                time.sleep(0.3)
                os.execv(sys.executable, [sys.executable, "-c", CODE])
            fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
            first = read(fd, 2); os.write(fd, key); after = read(fd, 1.5)
            print(term, size, key, "OK " if b"ANSWER True" in after else "BAD", first, after, flush=True)
            try: os.kill(pid, 9)
            except OSError: pass
            os.close(fd); os.waitpid(pid, 0)

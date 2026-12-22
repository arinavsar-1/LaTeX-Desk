"""The file, command and desktop operations the page can ask for.

Each function takes the JSON arguments of one request and returns something
JSON can hold, or bytes. Paths may start with "~/"; a relative path starts at
the home folder.
"""

import base64
import os
import shutil
import signal
import stat as statmod
import subprocess
import sys
from pathlib import Path

MAC = sys.platform == "darwin"


def _path(p):
    if not isinstance(p, str) or not p or "\0" in p:
        raise ValueError("a path is needed")
    if p == "~" or p.startswith("~/"):
        p = str(Path.home()) + p[1:]
    return os.path.join(str(Path.home()), p)


def _stats(st):
    return {
        "size": st.st_size,
        "mode": st.st_mode,
        "mtimeMs": st.st_mtime_ns / 1e6,
        "isFile": statmod.S_ISREG(st.st_mode),
        "isDirectory": statmod.S_ISDIR(st.st_mode),
    }


def read_file(path):
    with open(_path(path), "rb") as f:
        return f.read()


def write_file(path, data, encoding="utf8"):
    raw = base64.b64decode(data, validate=True) if encoding == "base64" else data.encode("utf-8", "replace")
    with open(_path(path), "wb") as f:
        f.write(raw)


def readdir(path):
    with os.scandir(_path(path)) as entries:
        return [
            {
                "name": e.name,
                "isFile": e.is_file(follow_symlinks=False),
                "isDirectory": e.is_dir(follow_symlinks=False),
                "isSymbolicLink": e.is_symlink(),
            }
            for e in entries
        ]


def stat(path):
    return _stats(os.stat(_path(path)))


def exists(path):
    return os.path.exists(_path(path))


def realpath(path):
    return os.path.realpath(_path(path))


def mkdir(path, recursive=False):
    if recursive:
        os.makedirs(_path(path), exist_ok=True)
    else:
        os.mkdir(_path(path))


def rm(path, recursive=False):
    p = _path(path)
    if recursive and os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    else:
        os.remove(p)


def rename(src, dst):
    os.replace(_path(src), _path(dst))


def copy_file(src, dst):
    shutil.copyfile(_path(src), _path(dst))


def homedir():
    return str(Path.home())


def run(command, cwd=None, timeout=None, input=None):
    """Run a shell command. A timeout (in ms) ends everything it started."""
    p = subprocess.Popen(
        ["/bin/sh", "-c", command],
        cwd=_path(cwd) if cwd else str(Path.home()),
        stdin=subprocess.DEVNULL if input is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,  # own process group, and no terminal to prompt on
    )
    timed_out = False
    try:
        out, err = p.communicate(None if input is None else input.encode(), timeout / 1000 if timeout else None)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = p.communicate()
    return {
        "stdout": out.decode("utf-8", "replace"),
        "stderr": err.decode("utf-8", "replace"),
        "code": None if timed_out or p.returncode < 0 else p.returncode,
        "signal": "SIGKILL" if timed_out else None,
        "truncated": False,
    }


def _do(args):
    r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise OSError((r.stderr or r.stdout).strip() or args[0] + " failed")
    return r.stdout.strip()


_TRASH = """function run(argv) {
  ObjC.import('Foundation');
  var err = $();
  var ok = $.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError($.NSURL.fileURLWithPath(argv[0]), null, err);
  if (!ok) throw new Error(ObjC.unwrap(err.localizedDescription));
}"""


def trash(path):
    p = _path(path)
    os.lstat(p)  # a missing file is reported as such
    _do(["osascript", "-l", "JavaScript", "-e", _TRASH, p] if MAC else ["gio", "trash", "--", p])


def show_in_folder(path):
    p = _path(path)
    _do(["open", "-R", p] if MAC else ["xdg-open", os.path.dirname(p)])


def open_path(path):
    _do(["open" if MAC else "xdg-open", _path(path)])


OPERATIONS = {
    "readFile": read_file,
    "writeFile": write_file,
    "readdir": readdir,
    "stat": stat,
    "exists": exists,
    "realpath": realpath,
    "mkdir": mkdir,
    "rm": rm,
    "rename": rename,
    "copyFile": copy_file,
    "homedir": homedir,
    "exec": run,
    "trashItem": trash,
    "showItemInFolder": show_in_folder,
    "openPath": open_path,
}

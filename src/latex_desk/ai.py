"""What asking Claude and asking OpenAI have in common: the Keychain, safe connections, stopping, errors.

Secrets are kept in the Mac's Keychain and read only by this server. They are never sent back
to the page, written to a file, put on a command line, or repeated in an error.
Failures come back as {"code": ...}, which the page turns into words.
"""

import functools
import json
import re
import ssl
import subprocess
import sys
import threading
import urllib.error
import urllib.request

MAX_PROMPT = 256 * 1024  # bytes, the same limit as in the Claude app
QUIET = 120  # seconds without a word from the other side before giving up
ACCOUNT = "latex-desk"

_jobs = {}  # job name -> Event that stops it
_lock = threading.Lock()


class Failed(Exception):
    def __init__(self, code, message=""):
        super().__init__(code)
        self.answer = {"code": code, "message": message}


def answers(f):
    """Turn a failure into an answer, so no exception text ever reaches the page."""

    @functools.wraps(f)
    def wrapped(**args):
        try:
            return f(**args)
        except Failed as e:
            return e.answer
        except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
            return {"code": "upstream_error", "message": ""}

    return wrapped


# ---------- the Keychain ----------
def available():
    return sys.platform == "darwin"


def security(line):
    # Commands go in through stdin, because other programs can see command lines.
    return subprocess.run(
        ["/usr/bin/security", "-i"], input=line + "\n", capture_output=True, text=True, timeout=60
    ).stdout


def _item(verb, service, rest=""):
    return '%s -a "%s" -s "%s"%s' % (verb, ACCOUNT, service, rest)


def fits_keychain(value):
    # `security -i` takes one line, so nothing that could end the line or the quotes, and not too long.
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9._~+/=|:-]{1,3500}", value))


def read_secret(service):
    value = security(_item("find-generic-password", service, " -w")).strip()
    return value if fits_keychain(value) else ""


def save_secret(service, value):
    if fits_keychain(value):
        security(_item("add-generic-password", service, ' -U -w "%s"' % value))
    if not value or read_secret(service) != value:
        raise Failed("keychain")


def forget_secret(service):
    security(_item("delete-generic-password", service))
    if read_secret(service):
        raise Failed("keychain")


# ---------- connections ----------
def _certificates():
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]:
        # Python from python.org has no certificates until its installer script is run. macOS has its own.
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # secrets go to the address we chose and nowhere else


def connect(url, headers, data, refused):
    """Open a connection. `refused(status, body)` makes the exception for an answer that isn't a success."""
    request = urllib.request.Request(url, data=data, headers={**headers, "User-Agent": "latex-desk"})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_certificates()), _NoRedirect)
    try:
        return opener.open(request, timeout=QUIET)
    except urllib.error.HTTPError as e:
        with e:
            raise refused(e.code, e.read(100000)) from None
    except OSError:
        raise Failed("offline") from None


def events(answer, stopped):
    """The events of a streamed answer."""
    try:
        for line in answer:
            if stopped.is_set():
                raise Failed("cancelled")  # leaving closes the connection, so the answer stops being written
            if line.startswith(b"data:") and line[5:].strip() != b"[DONE]":
                yield json.loads(line[5:])
    except OSError:
        raise Failed("offline") from None
    raise Failed("offline")  # it ended without saying it was done


# ---------- questions that can be stopped ----------
def check_prompt(prompt, job):
    if not isinstance(prompt, str) or not prompt.strip() or not isinstance(job, str):
        raise Failed("invalid_request")
    if len(prompt.encode("utf-8", "replace")) > MAX_PROMPT:
        raise Failed("prompt_too_large")


class running:
    """`with running(job) as stopped:` gives an Event that `stop` sets."""

    def __init__(self, job):
        self.job, self.stopped = job, threading.Event()

    def __enter__(self):
        with _lock:
            _jobs[self.job] = self.stopped
        return self.stopped

    def __exit__(self, *args):
        with _lock:
            _jobs.pop(self.job, None)


@answers
def stop(job):
    with _lock:
        event = _jobs.get(job)
    if event:
        event.set()
    return {"stopped": bool(event)}


OPERATIONS = {"aiAvailable": available, "aiStop": stop}

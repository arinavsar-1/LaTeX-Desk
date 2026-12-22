"""Ask Claude with the person's own Anthropic API key.

The key is kept in the Mac's Keychain and read only here. It is never sent back
to the page, written to a file, put on a command line, or repeated in an error.
Failures come back as {"code": ...}, which the page turns into words.
"""

import json
import re
import ssl
import subprocess
import sys
import threading
import urllib.error
import urllib.request

API = "https://api.anthropic.com/v1/"
VERSION = "2026-10-21"
MODEL = "claude-opus-5-6"
MAX_PROMPT = 256 * 1024  # bytes, the same limit as in the Claude app
QUIET = 120  # seconds without a word from the API before giving up
SERVICE = "LaTeX Desk (Anthropic API key)"
ACCOUNT = "latex-desk"

_jobs = {}  # job name -> Event that stops it
_lock = threading.Lock()


class Failed(Exception):
    def __init__(self, code, message=""):
        super().__init__(code)
        self.answer = {"code": code, "message": message}


def _answers(f):
    """Turn a failure into an answer, so no exception text ever reaches the page."""

    def wrapped(**args):
        try:
            return f(**args)
        except Failed as e:
            return e.answer
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            return {"code": "upstream_error", "message": ""}

    return wrapped


# ---------- the Keychain ----------
def _security(line):
    # Commands go in through stdin, because other programs can see command lines.
    return subprocess.run(
        ["/usr/bin/security", "-i"], input=line + "\n", capture_output=True, text=True, timeout=60
    ).stdout


def _item(verb, rest=""):
    return '%s -a "%s" -s "%s"%s' % (verb, ACCOUNT, SERVICE, rest)


def _read_key():
    key = _security(_item("find-generic-password", " -w")).strip()
    return key if _looks_right(key) else ""


def _looks_right(key):
    return isinstance(key, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{20,400}", key))


def available():
    return sys.platform == "darwin"


@_answers
def saved():
    return {"saved": bool(_read_key())}


@_answers
def save(key):
    if not _looks_right(key):
        raise Failed("bad_key")
    with _open("models?limit=1", key):  # costs nothing, and tells a wrong key at once
        pass
    _security(_item("add-generic-password", ' -U -w "%s"' % key))
    if _read_key() != key:
        raise Failed("keychain")
    return {"saved": True}


@_answers
def forget():
    _security(_item("delete-generic-password"))
    if _read_key():
        raise Failed("keychain")
    return {"saved": False}


# ---------- the API ----------
def _certificates():
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]:
        # Python from python.org has no certificates until its installer script is run. macOS has its own.
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # the key goes to Anthropic's address only


def _open(path, key, body=None):
    request = urllib.request.Request(
        API + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"x-api-key": key, "anthropic-version": VERSION, "Content-Type": "application/json", "User-Agent": "latex-desk"},
    )
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_certificates()), _NoRedirect)
    try:
        return opener.open(request, timeout=QUIET)
    except urllib.error.HTTPError as e:
        with e:
            raise _refused(e.code, e.read(100000), key) from None
    except OSError:
        raise Failed("offline") from None


def _refused(status, raw, key=""):
    try:
        error = json.loads(raw)["error"]
        kind, message = str(error.get("type")), str(error.get("message") or "")
    except (ValueError, KeyError, TypeError, AttributeError):
        kind, message = "", ""
    if key:
        message = message.replace(key, "(key)")
    code = {
        401: "bad_key", 402: "no_credit", 403: "key_blocked", 404: "key_blocked", 413: "prompt_too_large", 429: "rate_limited", 529: "rate_limited",
    }.get(status) or {"overloaded_error": "rate_limited", "rate_limit_error": "rate_limited", "billing_error": "no_credit"}.get(kind)
    # A 400 can be a spending limit the person set, among others, so its own words are the most useful.
    return Failed(code or ("api_error" if status == 400 and message else "upstream_error"), message[:400])


@_answers
def ask(prompt, job):
    if not isinstance(prompt, str) or not prompt.strip() or not isinstance(job, str):
        raise Failed("invalid_request")
    if len(prompt.encode("utf-8", "replace")) > MAX_PROMPT:
        raise Failed("prompt_too_large")
    key = _read_key()
    if not key:
        raise Failed("no_key")
    stop = threading.Event()
    with _lock:
        _jobs[job] = stop
    try:
        body = {
            "model": MODEL,
            "max_tokens": 64000,
            "stream": True,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "messages": [{"role": "user", "content": prompt}],
        }
        with _open("messages", key, body) as answer:
            return _read_stream(answer, stop, key)
    finally:
        with _lock:
            _jobs.pop(job, None)


def _read_stream(answer, stop, key):
    text, reason = [], None
    try:
        for line in answer:
            if stop.is_set():
                raise Failed("cancelled")  # leaving closes the connection, so Claude stops writing
            if not line.startswith(b"data:"):
                continue
            event = json.loads(line[5:])
            kind = event.get("type")
            if kind == "content_block_delta" and event["delta"].get("type") == "text_delta":
                text.append(event["delta"]["text"])
            elif kind == "message_delta":
                reason = event["delta"].get("stop_reason") or reason
            elif kind == "error":
                raise _refused(0, json.dumps(event).encode(), key)
            elif kind == "message_stop":
                break
        else:
            raise Failed("offline")  # it ended without saying it was done
    except OSError:
        raise Failed("offline") from None
    if reason == "refusal":
        raise Failed("refused")
    if not "".join(text).strip():
        raise Failed("empty_completion")
    return {"text": "".join(text), "truncated": reason in ("max_tokens", "model_context_window_exceeded")}


@_answers
def stop(job):
    with _lock:
        event = _jobs.get(job)
    if event:
        event.set()
    return {"stopped": bool(event)}


OPERATIONS = {
    "claudeAvailable": available,
    "claudeSaved": saved,
    "claudeSave": save,
    "claudeForget": forget,
    "claudeAsk": ask,
    "claudeStop": stop,
}

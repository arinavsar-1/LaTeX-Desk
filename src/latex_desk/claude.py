"""Ask Claude with the person's own Anthropic API key, kept in the Mac's Keychain."""

import json
import re

from . import ai
from .ai import Failed

API = "https://api.anthropic.com/v1/"
VERSION = "2026-10-21"
MODEL = "claude-opus-5-6"
SERVICE = "LaTeX Desk (Anthropic API key)"


def _looks_right(key):
    return isinstance(key, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{20,400}", key))


@ai.answers
def saved():
    return {"saved": bool(ai.read_secret(SERVICE))}


@ai.answers
def save(key):
    if not _looks_right(key):
        raise Failed("bad_key")
    with _open("models?limit=1", key):  # costs nothing, and tells a wrong key at once
        pass
    ai.save_secret(SERVICE, key)
    return {"saved": True}


@ai.answers
def forget():
    ai.forget_secret(SERVICE)
    return {"saved": False}


def _open(path, key, body=None):
    headers = {"x-api-key": key, "anthropic-version": VERSION, "Content-Type": "application/json"}
    data = None if body is None else json.dumps(body).encode()
    return ai.connect(API + path, headers, data, lambda status, raw: _refused(status, raw, key))


def _refused(status, raw, key):
    try:
        error = json.loads(raw)["error"]
        kind, message = str(error.get("type")), str(error.get("message") or "")
    except (ValueError, KeyError, TypeError, AttributeError):
        kind, message = "", ""
    message = message.replace(key, "(key)")
    code = {
        401: "bad_key", 402: "no_credit", 403: "key_blocked", 404: "key_blocked", 413: "prompt_too_large", 429: "rate_limited", 529: "rate_limited",
    }.get(status) or {"overloaded_error": "rate_limited", "rate_limit_error": "rate_limited", "billing_error": "no_credit"}.get(kind)
    # A 400 can be a spending limit the person set, among others, so its own words are the most useful.
    return Failed(code or ("api_error" if status == 400 and message else "upstream_error"), message[:400])


@ai.answers
def ask(prompt, job):
    ai.check_prompt(prompt, job)
    key = ai.read_secret(SERVICE)
    if not key:
        raise Failed("no_key")
    body = {
        "model": MODEL,
        "max_tokens": 64000,
        "stream": True,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium"},
        "messages": [{"role": "user", "content": prompt}],
    }
    with ai.running(job) as stopped, _open("messages", key, body) as answer:
        return _read(ai.events(answer, stopped), key)


def _read(events, key):
    text, reason = [], None
    for event in events:
        kind = event.get("type")
        if kind == "content_block_delta" and event["delta"].get("type") == "text_delta":
            text.append(event["delta"]["text"])
        elif kind == "message_delta":
            reason = event["delta"].get("stop_reason") or reason
        elif kind == "error":
            raise _refused(0, json.dumps(event).encode(), key)
        elif kind == "message_stop":
            break
    if reason == "refusal":
        raise Failed("refused")
    if not "".join(text).strip():
        raise Failed("empty_completion")
    return {"text": "".join(text), "truncated": reason in ("max_tokens", "model_context_window_exceeded")}


OPERATIONS = {"claudeSaved": saved, "claudeSave": save, "claudeForget": forget, "claudeAsk": ask}

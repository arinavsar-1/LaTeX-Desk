"""Ask OpenAI with the person's own OpenAI API key, kept in the Mac's Keychain."""

import json
import re
import urllib.parse

from . import ai
from .ai import Failed

API = "https://api.openai.com/v1/"
MODEL = "gpt-6.2-sol"
SERVICE = "LaTeX Desk (OpenAI API key)"


def _looks_right(key):
    return isinstance(key, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{20,400}", key))


@ai.answers
def saved():
    return {"saved": bool(ai.read_secret(SERVICE))}


@ai.answers
def save(key):
    if not _looks_right(key):
        raise Failed("bad_key")
    if key.startswith("sk-ant-"):
        raise Failed("other_company")  # an Anthropic key, which OpenAI should never see
    try:
        with _open("models/" + MODEL, key):  # costs nothing, and tells a wrong key at once
            pass
    except Failed as e:
        # A key can be limited to asking questions. Then it can't look up models, but it is a good key.
        if e.answer["code"] != "missing_permission":
            raise
    ai.save_secret(SERVICE, key)
    return {"saved": True}


@ai.answers
def forget():
    ai.forget_secret(SERVICE)
    return {"saved": False}


def _open(path, key, body=None):
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    data = None if body is None else json.dumps(body).encode()
    return ai.connect(API + path, headers, data, lambda status, raw: _refused(status, raw, key))


def _refused(status, raw, key):
    try:
        error = json.loads(raw)["error"]
        code, kind, message = (str(error.get(k) or "") for k in ("code", "type", "message"))
    except (ValueError, KeyError, TypeError, AttributeError):
        code = kind = message = ""
    message = message.replace(key, "(key)")[:400]
    if status in (401, 403) and re.search(r"missing scopes|insufficient permissions", message, re.I):
        return Failed("missing_permission", message)
    if status == 401:
        return Failed("bad_key")  # without the message, which can repeat part of the key
    known = {
        "credit_balance_exhausted": "no_credit", "insufficient_quota": "no_credit", "model_not_found": "key_blocked",
        "context_length_exceeded": "prompt_too_large", "rate_limit_exceeded": "rate_limited", "slow_down": "rate_limited",
        "server_is_overloaded": "rate_limited", "organization_spend_limit_exceeded": "spend_limit", "project_spend_limit_exceeded": "spend_limit",
        "api_key_spend_limit_exceeded": "spend_limit", "organization_usage_limit_exceeded": "spend_limit",
    }
    by_status = {404: "key_blocked", 413: "prompt_too_large", 429: "rate_limited", 503: "rate_limited"}
    # A 400 or 403 can be a country or an unverified organization, among others, so its own words are the most useful.
    return Failed(known.get(code) or known.get(kind) or by_status.get(status) or ("api_error" if status in (400, 403) and message else "upstream_error"), message)


@ai.answers
def ask(prompt, job):
    ai.check_prompt(prompt, job)
    key = ai.read_secret(SERVICE)
    if not key:
        raise Failed("no_key")
    body = {
        "model": MODEL,
        "input": prompt,
        "max_output_tokens": 64000,
        "reasoning": {"effort": "medium"},
        "store": False,  # or OpenAI would keep the answer for later requests
        "stream": True,
    }
    with ai.running(job) as stopped, _open("responses", key, body) as answer:
        return _read(ai.events(answer, stopped), key)


def _read(events, key):
    text, refused, reason = [], False, None
    for event in events:
        kind = event.get("type")
        if kind == "response.output_text.delta":
            text.append(event["delta"])
        elif kind == "response.refusal.delta":
            refused = True
        elif kind == "response.failed":
            raise _refused(0, json.dumps(event.get("response")).encode(), key)
        elif kind == "error":
            raise _refused(0, json.dumps({"error": event.get("error") or event}).encode(), key)
        elif kind == "response.incomplete":
            reason = ((event.get("response") or {}).get("incomplete_details") or {}).get("reason") or "unknown"
            break
        elif kind == "response.completed":
            break
    if refused or reason == "content_filter":
        raise Failed("refused")
    if not "".join(text).strip():
        raise Failed("empty_completion")
    return {"text": "".join(text), "truncated": reason is not None}


# ---------- versions 0.8.0 and 0.9.0 ----------
OLD_CLIENT = "LaTeX Desk (OpenAI registration)"
OLD_SIGN_IN = "LaTeX Desk (OpenAI sign-in)"
OLD_ITEMS = (OLD_SIGN_IN, OLD_CLIENT, "LaTeX Desk (OpenAI app ID on this Mac)")
OLD_REVOKE = "https://auth.openai.com/api/accounts/oauth/revoke"


@ai.answers
def remove_old_sign_in():
    """Those versions used "Sign in with ChatGPT". Cancel a sign-in they left at OpenAI, and remove it from this Mac."""
    if not ai.available():
        return {"removed": False}
    client, sign_in = ai.read_secret(OLD_CLIENT).split("|")[0], ai.read_secret(OLD_SIGN_IN)
    try:
        if client and sign_in:
            form = urllib.parse.urlencode({"token": sign_in, "token_type_hint": "refresh_token", "client_id": client}).encode()
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            with ai.connect(OLD_REVOKE, headers, form, lambda *_: Failed("upstream_error")):
                pass
    except Failed:
        pass  # offline, for example: it still goes from this Mac, and ends by itself at OpenAI within 30 days
    found = [item for item in OLD_ITEMS if ai.read_secret(item)]
    for item in found:
        ai.forget_secret(item)
    return {"removed": bool(found)}


OPERATIONS = {"openaiSaved": saved, "openaiSave": save, "openaiForget": forget, "openaiAsk": ask}

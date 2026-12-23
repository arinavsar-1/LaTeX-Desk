"""Ask OpenAI's model through the person's own ChatGPT plan ("Sign in with ChatGPT").

Follows OpenAI's instructions for open-source apps that run on the person's own computer:
https://developers.openai.com/siwc/token-sharing-open-source
The sign-in happens in the person's browser, on OpenAI's site. This app never sees a password.
What must last is kept in the Mac's Keychain; the one-hour access token stays in memory.
"""

import base64
import hashlib
import hmac
import html
import http.server
import json
import re
import secrets
import socketserver
import subprocess
import threading
import time
import urllib.parse
import uuid

from . import ai
from .ai import Failed

AUTH = "https://auth.openai.com/"
API = "https://api.openai.com/v1"  # also the "resource" the sign-in is for
ISSUER = "https://auth.openai.com"
APP_NAME = "LaTeX Desk"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = "openid profile email offline_access resource.invoke " + PLAN_SCOPE
FIRST_TIME = "dynamic_agent_client"
SIGN_IN_TIME = 300  # seconds to finish in the browser
HOST_ITEM = "LaTeX Desk (OpenAI app ID on this Mac)"
CLIENT_ITEM = "LaTeX Desk (OpenAI registration)"  # client ID and account ID
REFRESH_ITEM = "LaTeX Desk (OpenAI sign-in)"

_access = {}  # {"token": ..., "until": ...}
_model = {}  # {"slug": ..., "name": ...}, the first model OpenAI lists for this person
_tokens_lock = threading.Lock()  # a refresh token works once, so only one refresh at a time


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ---------- talking to the sign-in server ----------
def _auth_refused(status, raw):
    try:
        error = json.loads(raw).get("error")
        code = error.get("code") if isinstance(error, dict) else error
    except (ValueError, AttributeError):
        code = ""
    gone = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"}
    return Failed("signed_out" if code in gone else "upstream_error")


def _post(path, **form):
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    with ai.connect(AUTH + path, headers, urllib.parse.urlencode(form).encode(), _auth_refused) as answer:
        raw = answer.read(1000000)
    return json.loads(raw) if raw.strip() else {}


def _keep(tokens):
    """Remember fresh tokens. The refresh token first, because the one before it no longer works."""
    if tokens.get("refresh_token"):
        ai.save_secret(REFRESH_ITEM, tokens["refresh_token"])
    _access.update(token=tokens["access_token"], until=time.monotonic() + int(tokens.get("expires_in", 3600)) - 120)


def _token(fresh=False):
    with _tokens_lock:
        if _access and not fresh and _access["until"] > time.monotonic():
            return _access["token"]
        client, refresh = ai.read_secret(CLIENT_ITEM).split("|")[0], ai.read_secret(REFRESH_ITEM)
        if not client or not refresh:
            raise Failed("no_key")
        try:
            _keep(_post("api/accounts/oauth/token", grant_type="refresh_token", client_id=client, refresh_token=refresh, resource=API))
        except Failed as e:
            if e.answer["code"] == "signed_out":
                _access.clear()
                ai.forget_secret(REFRESH_ITEM)
            raise
        return _access["token"]


# ---------- signing in ----------
def check_id_token(token, client, nonce):
    """The account this token is for, once its signature and contents are checked."""
    head, body, signature = token.split(".")
    header, claims = json.loads(_unb64(head)), json.loads(_unb64(body))
    with ai.connect(AUTH + ".well-known/jwks.json", {}, None, _auth_refused) as answer:
        keys = json.loads(answer.read(1000000))["keys"]
    key = next((k for k in keys if k.get("kid") == header.get("kid") and k.get("kty") == "RSA"), None)
    if header.get("alg") != "RS256" or not key:
        raise Failed("sign_in_failed")
    # RS256: the signature, raised to the public key, must be this exact padding around the hash.
    n, e = (int.from_bytes(_unb64(key[k]), "big") for k in "ne")
    size = (n.bit_length() + 7) // 8
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256((head + "." + body).encode()).digest()
    expected = b"\0\1" + b"\xff" * (size - len(digest) - 3) + b"\0" + digest
    good = hmac.compare_digest(pow(int.from_bytes(_unb64(signature), "big"), e, n).to_bytes(size, "big"), expected)
    audience = claims.get("aud")
    if not (
        good and size >= 256 and claims.get("iss") == ISSUER and client in (audience if isinstance(audience, list) else [audience])
        and claims.get("exp", 0) > time.time() and hmac.compare_digest(str(claims.get("nonce")), nonce) and claims.get("sub")
    ):
        raise Failed("sign_in_failed")
    return claims["sub"]


class _Callback(http.server.BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        got = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        ours = url.path == "/auth/callback" and hmac.compare_digest(got.get("state", "").encode(), self.server.state.encode())
        say = "You can close this window and go back to LaTeX Desk." if ours else "Not found."
        page = ("<!doctype html><meta charset=utf-8><title>LaTeX Desk</title><p style='font:16px system-ui;margin:4em'>" + html.escape(say)).encode()
        self.send_response(200 if ours else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(page)
        if ours:
            self.server.got = got


def _open_browser(url):
    subprocess.run(["/usr/bin/open", url], check=True, timeout=30)


@ai.answers
def sign_in(job):
    if not isinstance(job, str):
        raise Failed("invalid_request")
    host = ai.read_secret(HOST_ITEM)
    if not host:
        host = "urn:uuid:" + str(uuid.uuid4())  # says nothing about the person or the Mac
        ai.save_secret(HOST_ITEM, host)
    known, _, account = ai.read_secret(CLIENT_ITEM).partition("|")
    verifier, state, nonce = (secrets.token_urlsafe(48) for _ in range(3))
    # Not HTTPServer: it looks up this computer's network name, and a Mac asks for permission for that.
    with ai.running(job) as stopped, socketserver.TCPServer(("127.0.0.1", 0), _Callback) as listener:
        back = "http://127.0.0.1:%d/auth/callback" % listener.server_address[1]
        ask = {
            "client_id": known or FIRST_TIME, "ext_agent_host_id": host, "response_type": "code", "redirect_uri": back,
            "scope": SCOPES, "resource": API, "state": state, "nonce": nonce,
            "code_challenge_method": "S256", "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        }
        if not known:
            ask["agent_name_hint"] = APP_NAME
        listener.state, listener.got, listener.timeout = state, None, 0.3
        _open_browser(AUTH + "api/accounts/authorize?" + urllib.parse.urlencode(ask, quote_via=urllib.parse.quote))
        end = time.monotonic() + SIGN_IN_TIME
        while listener.got is None:
            if stopped.is_set() or time.monotonic() > end:
                raise Failed("cancelled")
            listener.handle_request()
        got = listener.got
    if got.get("error"):
        raise Failed("cancelled" if got["error"] == "access_denied" else "sign_in_failed")
    client = got.get("client_id") or known
    if not client or not got.get("code") or (known and client != known) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", client):
        raise Failed("sign_in_failed")
    tokens = _post("api/accounts/oauth/token", grant_type="authorization_code", client_id=client, code=got["code"], code_verifier=verifier, redirect_uri=back, resource=API)
    person = check_id_token(tokens["id_token"], client, nonce)
    if account and person != account:
        raise Failed("sign_in_failed")
    if PLAN_SCOPE not in str(tokens.get("scope", "")).split():
        raise Failed("plan_not_allowed")
    if not tokens.get("refresh_token"):
        raise Failed("sign_in_failed")
    with _tokens_lock:
        ai.save_secret(CLIENT_ITEM, client + "|" + person)
        _keep(tokens)
        _model.clear()
    return {"saved": True}


@ai.answers
def saved():
    return {"saved": bool(ai.read_secret(REFRESH_ITEM))}


@ai.answers
def forget():
    """Sign out here and at OpenAI. "revoked" says whether OpenAI confirmed it."""
    with _tokens_lock:
        client, refresh, revoked = ai.read_secret(CLIENT_ITEM).split("|")[0], ai.read_secret(REFRESH_ITEM), True
        if client and refresh:
            try:
                _post("api/accounts/oauth/revoke", token=refresh, token_type_hint="refresh_token", client_id=client)
            except Failed:
                revoked = False
        _access.clear()
        _model.clear()
        ai.forget_secret(REFRESH_ITEM)
        # The registration goes too, so that the next person can sign in with another account.
        ai.forget_secret(CLIENT_ITEM)
    return {"saved": False, "revoked": revoked}


# ---------- asking ----------
def _refused(status, raw):
    try:
        body = json.loads(raw)
        error = body.get("error") or (body.get("response") or {}).get("error") or {}
        code, message = str(error.get("code") or ""), str(error.get("message") or "")
    except (ValueError, AttributeError):
        code, message = "", ""
    ours = {
        "subscription_sharing_user_not_eligible": "plan_not_eligible",
        "subscription_sharing_usage_limit_exceeded": "plan_limit",
        "subscription_sharing_usage_unavailable": "plan_unavailable",
        "subscription_sharing_user_unavailable": "plan_unavailable",
        "context_length_exceeded": "prompt_too_large",
        "rate_limit_exceeded": "rate_limited",
    }.get(code)
    by_status = {401: "signed_out", 403: "plan_not_eligible", 413: "prompt_too_large", 429: "rate_limited", 503: "plan_unavailable"}
    return Failed(ours or by_status.get(status) or ("api_error" if status == 400 and message else "upstream_error"), message[:400])


def _api(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    for fresh in (False, True):
        headers = {"Authorization": "Bearer " + _token(fresh), "Content-Type": "application/json"}
        try:
            return ai.connect(API + path, headers, data, _refused)
        except Failed as e:
            if fresh or e.answer["code"] != "signed_out":
                raise  # once more with a new token, and only if the old one was the problem


def _pick_model():
    if not _model:
        with _api("/models") as answer:
            models = json.loads(answer.read(5000000))["models"]
        first = next((m for m in models if m.get("visibility") == "list"), None)
        if not first:
            raise Failed("plan_not_eligible")
        _model.update(slug=first["slug"], name=str(first.get("display_name") or first["slug"]))
    return _model["slug"]


@ai.answers
def ask(prompt, job):
    ai.check_prompt(prompt, job)
    if not ai.read_secret(REFRESH_ITEM):
        raise Failed("no_key")
    with ai.running(job) as stopped:
        body = {"model": _pick_model(), "input": [{"role": "user", "content": prompt}], "store": False, "stream": True}
        with _api("/responses", body) as answer:
            return _read(ai.events(answer, stopped))


def _read(events):
    text, refused, cut = [], False, False
    for event in events:
        kind = event.get("type")
        if kind == "response.output_text.delta":
            text.append(event["delta"])
        elif kind == "response.refusal.delta":
            refused = True
        elif kind in ("response.failed", "error"):
            raise _refused(0, json.dumps(event if event.get("error") or event.get("response") else {"error": event}).encode())
        elif kind == "response.incomplete":
            cut = True
            break
        elif kind == "response.completed":
            break
    if not "".join(text).strip():
        raise Failed("refused" if refused else "empty_completion")
    return {"text": "".join(text), "truncated": cut}


OPERATIONS = {"openaiSaved": saved, "openaiSignIn": sign_in, "openaiForget": forget, "openaiAsk": ask}

"""Sign in with ChatGPT, against a stand-in for OpenAI's servers, the Keychain and the browser."""

import hashlib
import http.server
import json
import random
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

from latex_desk import ai, openai
import test_server


def _prime(bits, rng):
    while True:
        p = rng.getrandbits(bits) | (3 << (bits - 2)) | 1
        if all(p % q for q in (3, 5, 7, 11, 13, 17, 19, 23)) and (p - 1) % 65537 and all(pow(a, p - 1, p) == 1 for a in (2, 3, 5, 7)):
            return p


_rng = random.Random(1)
_P, _Q = _prime(1024, _rng), _prime(1024, _rng)
N, E, D = _P * _Q, 65537, pow(65537, -1, (_P - 1) * (_Q - 1))
b64 = openai._b64


def signed(claims, alg="RS256"):
    head = b64(json.dumps({"alg": alg, "kid": "k1"}).encode()) + "." + b64(json.dumps(claims).encode())
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(head.encode()).digest()
    block = b"\0\1" + b"\xff" * (256 - len(digest) - 3) + b"\0" + digest
    return head + "." + b64(pow(int.from_bytes(block, "big"), D, N).to_bytes(256, "big"))


class Keychain:
    def __init__(self):
        self.items = {}

    def __call__(self, line):
        service = line.split('-s "')[1].split('"')[0]
        if line.startswith("find"):
            return self.items.get(service, "") + "\n"
        if line.startswith("add"):
            self.items[service] = line.split('-w "')[1].split('"')[0]
        else:
            self.items.pop(service, None)
        return ""


class FakeOpenAI(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, status, value):
        body = b"" if value is None else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _bearer_ok(self):
        return self.headers.get("Authorization") == "Bearer " + self.server.access

    def do_GET(self):
        s = self.server
        s.seen.append((self.path, dict(self.headers), None))
        if self.path.endswith("jwks.json"):
            return self._json(200, {"keys": [{"kty": "RSA", "kid": "k1", "n": b64(N.to_bytes(256, "big")), "e": "AQAB"}]})
        if not self._bearer_ok():
            return self._json(401, {"detail": "no"})
        self._json(200, {"models": [
            {"slug": "hidden-1", "display_name": "Hidden", "visibility": "hide"},
            {"slug": "gpt-made-up", "display_name": "GPT Made Up", "visibility": "list"},
        ]})

    def do_POST(self):
        s, raw = self.server, self.rfile.read(int(self.headers["Content-Length"]))
        if "json" in self.headers["Content-Type"]:
            body = json.loads(raw)
            s.seen.append((self.path, dict(self.headers), body))
            return self._answer(body)
        form = dict(urllib.parse.parse_qsl(raw.decode()))
        s.seen.append((self.path, dict(self.headers), form))
        if self.path.endswith("/revoke"):
            return self._json(500 if s.mode == "no revoke" else 200, None)
        if form["grant_type"] == "refresh_token":
            if s.mode == "disconnected" or form["refresh_token"] != s.refresh:
                return self._json(400, {"error": {"code": "refresh_token_reused"}})
        else:
            challenge = b64(hashlib.sha256(form["code_verifier"].encode()).digest())
            if form["code"] != "the-code" or challenge != s.query["code_challenge"] or form["redirect_uri"] != s.query["redirect_uri"]:
                return self._json(400, {"error": "invalid_grant"})
        s.count += 1
        s.access, s.refresh = "access.%d" % s.count, "refresh.%d" % s.count
        claims = {"iss": openai.ISSUER, "aud": form["client_id"], "sub": s.person, "exp": time.time() + 600, "nonce": s.query["nonce"], **s.claims}
        scope = openai.SCOPES if s.mode != "no plan" else "openid email"
        self._json(200, {"access_token": s.access, "refresh_token": s.refresh, "id_token": s.forge(signed(claims)), "expires_in": 3600, "scope": scope})

    def _answer(self, body):
        s = self.server
        if not self._bearer_ok():
            return self._json(401, {"detail": "no"})
        if s.mode in ERRORS:
            status, code = ERRORS[s.mode]
            return self._json(status, {"error": {"code": code, "message": "Reason."}})
        self.send_response(200)
        self.end_headers()

        def send(kind, **more):
            self.wfile.write(b"event: x\ndata: " + json.dumps({"type": kind, **more}).encode() + b"\n\n")
            self.wfile.flush()

        send("response.created", response={"error": None})
        if s.mode == "slow":
            try:
                for _ in range(100):
                    send("response.in_progress")
                    time.sleep(0.05)
            except OSError:
                pass
            return
        if s.mode == "limit midway":
            return send("response.failed", response={"error": {"code": "subscription_sharing_usage_limit_exceeded"}})
        for part in ("Use ", "µm."):
            send("response.output_text.delta", delta=part)
        if s.mode != "cut off":
            send("response.incomplete" if s.mode == "long" else "response.completed", response={})


ERRORS = {
    "limit": (429, "subscription_sharing_usage_limit_exceeded"), "not eligible": (403, "subscription_sharing_user_not_eligible"),
    "unavailable": (503, "subscription_sharing_usage_unavailable"), "bad request": (400, "subscription_sharing_unsupported_capability"),
    "broken": (500, "x"),
}


class OpenAITest(unittest.TestCase):
    api = test_server.ServerTest.api
    ask = test_server.ServerTest.ask

    def setUp(self):
        test_server.ServerTest.setUp(self)
        s = self.fake = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)
        s.mode, s.seen, s.count, s.access, s.refresh, s.person, s.claims, s.query = "ok", [], 0, "none", "none", "user-1", {}, {}
        s.forge, s.callback = (lambda token: token), {}
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.keychain, base = Keychain(), "http://127.0.0.1:%d/" % s.server_address[1]
        openai._access.clear()
        openai._model.clear()
        for module, name, value in ((openai, "AUTH", base), (openai, "API", base + "v1"), (openai, "_open_browser", self.browser), (ai, "security", self.keychain)):
            p = mock.patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict("os.environ", {"OPENAI_API_KEY": "sk-not-to-be-used", "no_proxy": "127.0.0.1"})
        p.start()
        self.addCleanup(p.stop)

    def browser(self, url):
        """The person signs in: OpenAI sends the browser back to the app."""
        q = self.fake.query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.asked = url
        if self.fake.mode == "never":
            return
        back = {"code": "the-code", "state": q["state"], "client_id": "oaiapp_new" if q["client_id"] == openai.FIRST_TIME else q["client_id"], **self.fake.callback}

        def visit():
            try:
                urllib.request.urlopen(q["redirect_uri"] + "?" + urllib.parse.urlencode({k: v for k, v in back.items() if v})).read()
            except (urllib.error.URLError, OSError):
                pass

        threading.Thread(target=visit, daemon=True).start()

    def call(self, name, **args):
        status, data = self.api(name, **args)
        self.assertEqual(status, 200)
        for secret in (b"access.", b"refresh.", b"oaiapp_"):
            self.assertNotIn(secret, data)
        return json.loads(data)["value"]

    def test_a_new_person_from_start_to_finish(self):
        self.assertEqual(self.call("openaiSaved"), {"saved": False})
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="0")["code"], "no_key")
        self.assertEqual(self.fake.seen, [])
        self.assertEqual(self.call("openaiSignIn", job="1"), {"saved": True})
        q = self.fake.query
        self.assertEqual((q["client_id"], q["agent_name_hint"], q["code_challenge_method"]), (openai.FIRST_TIME, "LaTeX Desk", "S256"))
        self.assertTrue(q["redirect_uri"].startswith("http://127.0.0.1:") and q["ext_agent_host_id"].startswith("urn:uuid:"))
        self.assertEqual(self.call("openaiSaved"), {"saved": True})
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="2"), {"text": "Use µm.", "truncated": False})
        path, headers, body = self.fake.seen[-1]
        self.assertEqual(path, "/v1/responses")
        self.assertEqual(body, {"model": "gpt-made-up", "input": [{"role": "user", "content": "Hi"}], "store": False, "stream": True})
        self.assertEqual(headers["User-Agent"], "latex-desk")
        self.assertNotIn("access.1", json.dumps(self.keychain.items))  # the access token stays in memory
        self.assertEqual(self.call("openaiForget"), {"saved": False, "revoked": True})
        self.assertEqual(self.fake.seen[-1][2]["token"], "refresh.1")
        self.assertEqual(list(self.keychain.items), [openai.HOST_ITEM])
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="3")["code"], "no_key")

    def test_signing_in_again_keeps_the_registration(self):
        self.call("openaiSignIn", job="1")
        host = self.fake.query["ext_agent_host_id"]
        self.keychain.items.pop(openai.REFRESH_ITEM)
        self.assertEqual(self.call("openaiSignIn", job="2"), {"saved": True})
        self.assertEqual((self.fake.query["client_id"], self.fake.query["ext_agent_host_id"]), ("oaiapp_new", host))
        self.assertNotIn("agent_name_hint", self.fake.query)
        self.fake.person = "someone-else"
        self.assertEqual(self.call("openaiSignIn", job="3")["code"], "sign_in_failed")
        self.fake.person, self.fake.callback = "user-1", {"client_id": "oaiapp_other"}
        self.assertEqual(self.call("openaiSignIn", job="4")["code"], "sign_in_failed")

    def test_refresh(self):
        self.call("openaiSignIn", job="1")
        openai._access.clear()  # as after a restart
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="2")["text"], "Use µm.")
        self.assertEqual(self.keychain.items[openai.REFRESH_ITEM], "refresh.2")
        self.fake.access = "changed"  # the access token stops working early
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="3")["text"], "Use µm.")
        openai._access.clear()
        self.fake.mode = "disconnected"
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="4")["code"], "signed_out")
        self.assertEqual(self.call("openaiSaved"), {"saved": False})

    def test_sign_ins_that_must_fail(self):
        s = self.fake
        good = s.forge
        cases = [
            ("wrong nonce", {"claims": {"nonce": "x"}}, "sign_in_failed"), ("expired", {"claims": {"exp": 1}}, "sign_in_failed"),
            ("other app", {"claims": {"aud": "x"}}, "sign_in_failed"), ("other issuer", {"claims": {"iss": "https://example.com"}}, "sign_in_failed"),
            ("changed contents", {"forge": lambda t: ".".join([t.split(".")[0], b64(json.dumps({**json.loads(openai._unb64(t.split(".")[1])), "sub": "evil"}).encode()), t.split(".")[2]])}, "sign_in_failed"),
            ("no signature", {"forge": lambda t: b64(b'{"alg":"none","kid":"k1"}') + "." + t.split(".")[1] + "."}, "sign_in_failed"),
            ("denied", {"callback": {"error": "access_denied", "code": ""}}, "cancelled"), ("no client", {"callback": {"client_id": ""}}, "sign_in_failed"),
            ("plan not allowed", {"mode": "no plan"}, "plan_not_allowed"), ("wrong code", {"callback": {"code": "x"}}, None),
        ]
        for name, change, code in cases:
            s.claims, s.forge, s.callback, s.mode = {}, good, {}, "ok"
            for k, v in change.items():
                setattr(s, k, v)
            got = self.call("openaiSignIn", job=name)
            self.assertIn("code", got, name)
            if code:
                self.assertEqual(got["code"], code, name)
            self.assertNotIn(openai.REFRESH_ITEM, self.keychain.items, name)

    def test_a_forged_callback_is_ignored_and_cancel_works(self):
        self.fake.mode, out = "never", []
        t = threading.Thread(target=lambda: out.append(self.call("openaiSignIn", job="s")))
        t.start()
        while not self.fake.query:
            time.sleep(0.02)
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.fake.query["redirect_uri"] + "?code=evil&client_id=evil&state=guess")
        self.assertEqual(out, [])
        self.assertTrue(self.call("aiStop", job="s")["stopped"])
        t.join(5)
        self.assertEqual(out[0]["code"], "cancelled")

    def test_refusals(self):
        self.call("openaiSignIn", job="1")
        for mode, code in {
            "limit": "plan_limit", "limit midway": "plan_limit", "not eligible": "plan_not_eligible", "unavailable": "plan_unavailable",
            "bad request": "api_error", "broken": "upstream_error", "cut off": "offline",
        }.items():
            self.fake.mode = mode
            self.assertEqual(self.call("openaiAsk", prompt="Hi", job=mode)["code"], code, mode)
        self.fake.mode = "long"
        self.assertTrue(self.call("openaiAsk", prompt="Hi", job="long")["truncated"])
        self.fake.mode = "no revoke"
        self.assertEqual(self.call("openaiForget"), {"saved": False, "revoked": False})
        self.assertEqual(ai._jobs, {})

    def test_stop(self):
        self.call("openaiSignIn", job="1")
        self.fake.mode, out = "slow", []
        t = threading.Thread(target=lambda: out.append(self.call("openaiAsk", prompt="Hi", job="s")))
        t.start()
        while not self.call("aiStop", job="s")["stopped"]:
            time.sleep(0.02)
        t.join(5)
        self.assertEqual(out[0]["code"], "cancelled")

    def test_needs_the_token(self):
        for name in openai.OPERATIONS:
            self.assertEqual(self.api(name, {"X-Desk-Token": "wrong"})[0], 403, name)


if __name__ == "__main__":
    unittest.main()

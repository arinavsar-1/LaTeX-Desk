"""Ask OpenAI, against a stand-in for OpenAI's API and for the Keychain."""

import http.server
import json
import re
import threading
import time
import unittest
import urllib.parse
from unittest import mock

from latex_desk import ai, claude, openai
from latex_desk.server import WEB
import test_server

GOOD = "sk-proj-made-up-key-for-tests"
OTHER = "sk-proj-someone-elses-made-up-key"
LIMITED = "sk-proj-made-up-key-that-can-only-ask"


class Keychain:
    def __init__(self):
        self.items, self.locked = {}, False

    def __call__(self, line):
        service = line.split('-s "')[1].split('"')[0]
        if line.startswith("find"):
            return self.items.get(service, "") + "\n"
        if not self.locked and line.startswith("add"):
            self.items[service] = line.split('-w "')[1].split('"')[0]
        elif not self.locked:
            self.items.pop(service, None)
        return ""


# mode: status, code, type, what the page should be told
ERRORS = {
    "revoked": (401, "invalid_api_key", "invalid_request_error", "bad_key"),
    "no credit": (429, "credit_balance_exhausted", "insufficient_quota", "no_credit"),
    "no credit, older": (429, "insufficient_quota", "insufficient_quota", "no_credit"),
    "own limit": (429, "api_key_spend_limit_exceeded", "insufficient_quota", "spend_limit"),
    "limit": (429, "rate_limit_exceeded", "requests", "rate_limited"),
    "busy": (503, "server_is_overloaded", "service_unavailable_error", "rate_limited"),
    "no model": (404, "model_not_found", "invalid_request_error", "key_blocked"),
    "too long": (400, "context_length_exceeded", "invalid_request_error", "prompt_too_large"),
    "country": (403, "unsupported_country_region_territory", "request_forbidden", "api_error"),
    "unverified": (400, "unsupported_value", "invalid_request_error", "api_error"),
    "broken": (500, None, "server_error", "upstream_error"),
}


class FakeOpenAI(http.server.BaseHTTPRequestHandler):
    mode, seen, closed = "ok", [], False

    def log_message(self, *args):
        pass

    def _json(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status, code, kind, message):
        self._json(status, {"error": {"message": message, "type": kind, "param": None, "code": code}})

    def do_GET(self):
        FakeOpenAI.seen.append((self.path, dict(self.headers), None))
        key = self.headers["Authorization"].replace("Bearer ", "")
        if key == LIMITED:
            return self._error(403, None, "invalid_request_error", "You have insufficient permissions for this operation. Missing scopes: api.model.read.")
        if key not in (GOOD, OTHER):
            return self._error(401, "invalid_api_key", "invalid_request_error", "Incorrect API key provided: sk-proj-**ests.")
        self._json(200, {"id": openai.MODEL})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
        body = json.loads(raw) if "json" in self.headers["Content-Type"] else dict(urllib.parse.parse_qsl(raw))
        FakeOpenAI.seen.append((self.path, dict(self.headers), body))
        if self.path == "/revoke":
            return self._json(500 if self.mode == "broken" else 200, {})
        if self.mode in ERRORS:
            status, code, kind, _ = ERRORS[self.mode]
            return self._error(status, code, kind, "Reason with " + self.headers["Authorization"])
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(200)
        self.end_headers()

        def send(kind, **more):
            self.wfile.write(b"event: x\ndata: " + json.dumps({"type": kind, **more}).encode() + b"\n\n")
            self.wfile.flush()

        send("response.created", response={"error": None})
        if self.mode == "slow":
            try:
                for _ in range(100):
                    send("response.in_progress")
                    time.sleep(0.05)
            except OSError:
                FakeOpenAI.closed = True
            return
        if self.mode == "fails midway":
            return send("response.failed", response={"error": {"code": "rate_limit_exceeded", "message": "x"}})
        if self.mode == "error midway":
            return send("error", code="server_is_overloaded", message="x")
        if self.mode == "refusal":
            send("response.refusal.delta", delta="No.")
        else:
            for part in ("Use ", "µm."):
                send("response.output_text.delta", delta=part)
        if self.mode == "long":
            return send("response.incomplete", response={"incomplete_details": {"reason": "max_output_tokens"}})
        if self.mode != "cut off":
            send("response.completed", response={})


class OpenAITest(unittest.TestCase):
    api = test_server.ServerTest.api
    ask = test_server.ServerTest.ask

    def setUp(self):
        test_server.ServerTest.setUp(self)
        FakeOpenAI.mode, FakeOpenAI.seen, FakeOpenAI.closed = "ok", [], False
        fake = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        self.addCleanup(fake.server_close)
        self.addCleanup(fake.shutdown)
        self.keychain, base = Keychain(), "http://127.0.0.1:%d/" % fake.server_address[1]
        for module, name, value in (
            (openai, "API", base + "v1/"), (openai, "OLD_REVOKE", base + "revoke"), (ai, "security", self.keychain), (ai, "available", lambda: True),
        ):
            p = mock.patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        # Someone else's key on this computer must not be used.
        p = mock.patch.dict("os.environ", {"OPENAI_API_KEY": OTHER, "no_proxy": "127.0.0.1"})
        p.start()
        self.addCleanup(p.stop)

    def call(self, name, **args):
        status, data = self.api(name, **args)
        self.assertEqual(status, 200)
        self.assertNotIn(b"sk-proj-", data)
        return json.loads(data)["value"]

    def test_a_new_person_from_start_to_finish(self):
        self.assertEqual(self.call("openaiSaved"), {"saved": False})
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="1")["code"], "no_key")
        self.assertEqual(FakeOpenAI.seen, [])
        self.assertEqual(self.call("openaiSave", key=GOOD), {"saved": True})
        self.assertEqual(self.call("openaiSaved"), {"saved": True})
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="2"), {"text": "Use µm.", "truncated": False})
        path, headers, body = FakeOpenAI.seen[-1]
        self.assertEqual((path, headers["Authorization"], headers["User-Agent"]), ("/v1/responses", "Bearer " + GOOD, "latex-desk"))
        self.assertEqual((body["model"], body["input"], body["store"], body["stream"]), (openai.MODEL, "Hi", False, True))
        self.assertEqual(self.call("openaiForget"), {"saved": False})
        self.assertEqual(self.keychain.items, {})
        self.assertEqual(self.call("openaiAsk", prompt="Hi", job="3")["code"], "no_key")

    def test_both_companies_keep_their_own_key(self):
        self.keychain.items[claude.SERVICE] = "sk-ant-made-up-key-for-tests"
        self.call("openaiSave", key=GOOD)
        self.call("openaiForget")
        self.assertEqual(list(self.keychain.items), [claude.SERVICE])

    def test_an_anthropic_key_is_never_sent_to_openai(self):
        self.assertEqual(self.call("openaiSave", key="sk-ant-api03-made-up-key-for-tests")["code"], "other_company")
        self.assertEqual((FakeOpenAI.seen, self.keychain.items), ([], {}))

    def test_wrong_keys_are_not_saved(self):
        for key in ("sk-proj-this-one-is-wrong", "", "short", 'x" -w "y' * 5, "a" * 30 + "\n", None, 5):
            self.assertEqual(self.call("openaiSave", key=key), {"code": "bad_key", "message": ""}, key)
        self.assertEqual(self.keychain.items, {})

    def test_a_key_that_can_only_ask(self):
        self.assertEqual(self.call("openaiSave", key=LIMITED), {"saved": True})

    def test_a_locked_keychain_is_reported(self):
        self.keychain.locked = True
        self.assertEqual(self.call("openaiSave", key=GOOD)["code"], "keychain")

    def test_refusals_from_the_api(self):
        self.keychain.items[openai.SERVICE] = GOOD
        others = {
            "refusal": "refused", "cut off": "offline", "fails midway": "rate_limited", "error midway": "rate_limited", "redirect": "upstream_error",
        }
        for mode, code in {**{m: e[3] for m, e in ERRORS.items()}, **others}.items():
            FakeOpenAI.mode = mode
            self.assertEqual(self.call("openaiAsk", prompt="Hi", job=mode)["code"], code, mode)
        self.assertNotIn("/elsewhere", [s[0] for s in FakeOpenAI.seen])
        FakeOpenAI.mode = "long"
        self.assertTrue(self.call("openaiAsk", prompt="Hi", job="long")["truncated"])
        self.assertEqual(ai._jobs, {})

    def test_stop(self):
        self.keychain.items[openai.SERVICE], FakeOpenAI.mode, out = GOOD, "slow", []
        t = threading.Thread(target=lambda: out.append(self.call("openaiAsk", prompt="Hi", job="s")))
        t.start()
        while not self.call("aiStop", job="s")["stopped"]:
            time.sleep(0.02)
        t.join(5)
        self.assertEqual(out[0]["code"], "cancelled")
        time.sleep(0.3)
        self.assertTrue(FakeOpenAI.closed)

    def old_sign_in(self):
        self.keychain.items = dict(zip(openai.OLD_ITEMS, ("old.refresh.token", "oaiapp_1|user-1", "urn:uuid:1")), **{openai.SERVICE: GOOD, claude.SERVICE: "x" * 30})

    def test_an_old_sign_in_is_cancelled_and_removed(self):
        for mode in ("ok", "broken"):  # it goes from the Mac even if OpenAI can't be reached
            FakeOpenAI.mode, FakeOpenAI.seen = mode, []
            self.old_sign_in()
            self.assertEqual(openai.remove_old_sign_in(), {"removed": True})
            self.assertEqual(sorted(self.keychain.items), sorted([openai.SERVICE, claude.SERVICE]))
            self.assertEqual(FakeOpenAI.seen[0][2], {"token": "old.refresh.token", "token_type_hint": "refresh_token", "client_id": "oaiapp_1"})
        FakeOpenAI.seen = []
        self.assertEqual(openai.remove_old_sign_in(), {"removed": False})
        self.assertEqual(FakeOpenAI.seen, [])  # nobody else's start-up contacts OpenAI

    def test_needs_the_token(self):
        for name in openai.OPERATIONS:
            self.assertEqual(self.api(name, {"X-Desk-Token": "wrong"})[0], 403, name)

    def test_the_package_ships_no_key(self):
        for f in WEB.parent.rglob("*"):
            if f.is_file():
                self.assertIsNone(re.search(rb"sk-(proj|svcacct)-[A-Za-z0-9_-]{8,}", f.read_bytes()), f)


if __name__ == "__main__":
    unittest.main()

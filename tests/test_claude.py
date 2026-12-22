"""Ask Claude, against a stand-in for Anthropic's API and for the Keychain.

Run with: python -m unittest discover tests
"""

import http.server
import json
import re
import threading
import time
import unittest
from unittest import mock

from latex_desk import ai, claude
from latex_desk.server import WEB
import test_server

GOOD = "sk-ant-api03-made-up-key-for-tests"
OTHER = "sk-ant-api03-someone-elses-made-up-key"


class FakeKeychain:
    """Understands the three commands ai.py writes to `security -i`."""

    def __init__(self):
        self.key, self.locked = "", False

    def __call__(self, line):
        if line.startswith("find"):
            return self.key + "\n" if self.key else ""
        if not self.locked:
            self.key = re.search(r'-w "([^"]*)"', line).group(1) if line.startswith("add") else ""
        return ""


class FakeApi(http.server.BaseHTTPRequestHandler):
    mode, seen, closed = "ok", [], False

    def log_message(self, *args):
        pass

    def _error(self, status, kind, message="Some reason."):
        body = json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _events(self, *events):
        for e in events:
            self.wfile.write(b"event: x\ndata: " + json.dumps(e).encode() + b"\n\n")
            self.wfile.flush()

    def do_GET(self):
        FakeApi.seen.append(("GET", self.path, dict(self.headers), None))
        if self.headers["x-api-key"] not in (GOOD, OTHER):
            return self._error(401, "authentication_error", "invalid x-api-key")
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeApi.seen.append(("POST", self.path, dict(self.headers), body))
        errors = {
            "revoked": (401, "authentication_error"), "no credit": (402, "billing_error"), "blocked": (403, "permission_error"),
            "no model": (404, "not_found_error"), "too large": (413, "request_too_large"), "limit": (429, "rate_limit_error"),
            "broken": (500, "api_error"), "busy": (529, "overloaded_error"), "spend limit": (400, "invalid_request_error"),
        }
        if self.mode in errors:
            return self._error(*errors[self.mode], message="Reason with " + self.headers["x-api-key"])
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(200)
        self.end_headers()
        self._events({"type": "message_start"}, {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "hidden"}})
        if self.mode == "slow":
            try:
                for _ in range(100):
                    self._events({"type": "ping"})
                    time.sleep(0.05)
            except OSError:
                FakeApi.closed = True
            return
        for part in ("Use ", "µm."):
            self._events({"type": "content_block_delta", "delta": {"type": "text_delta", "text": part}})
        if self.mode == "cut off":
            return
        if self.mode == "overloaded midway":
            return self._events({"type": "error", "error": {"type": "overloaded_error", "message": "x"}})
        reason = {"refusal": "refusal", "long": "max_tokens"}.get(self.mode, "end_turn")
        self._events({"type": "message_delta", "delta": {"stop_reason": reason}}, {"type": "message_stop"})


class ClaudeTest(unittest.TestCase):
    api = test_server.ServerTest.api
    ask = test_server.ServerTest.ask

    def setUp(self):
        test_server.ServerTest.setUp(self)
        FakeApi.mode, FakeApi.seen, FakeApi.closed = "ok", [], False
        fake = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        self.addCleanup(fake.server_close)
        self.addCleanup(fake.shutdown)
        self.keychain = FakeKeychain()
        for module, name, value in ((claude, "API", "http://127.0.0.1:%d/v1/" % fake.server_address[1]), (ai, "security", self.keychain)):
            p = mock.patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        # What someone else's keys on this computer would look like: they must not be used.
        p = mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": OTHER, "ANTHROPIC_AUTH_TOKEN": OTHER, "no_proxy": "127.0.0.1"})
        p.start()
        self.addCleanup(p.stop)

    def call(self, name, **args):
        status, data = self.api(name, **args)
        self.assertEqual(status, 200)
        self.assertNotIn(GOOD.encode(), data)
        return json.loads(data)["value"]

    def test_a_new_person_from_start_to_finish(self):
        self.assertEqual(self.call("claudeSaved"), {"saved": False})
        self.assertEqual(self.call("claudeAsk", prompt="Hi", job="1")["code"], "no_key")
        self.assertEqual(FakeApi.seen, [])  # nothing was sent, and the environment's key wasn't used
        self.assertEqual(self.call("claudeSave", key=GOOD), {"saved": True})
        self.assertEqual(self.call("claudeSaved"), {"saved": True})
        self.assertEqual(self.call("claudeAsk", prompt="Hi", job="2"), {"text": "Use µm.", "truncated": False})
        method, path, headers, body = FakeApi.seen[-1]
        self.assertEqual((method, path, headers["X-Api-Key"]), ("POST", "/v1/messages", GOOD))
        self.assertEqual(body["messages"], [{"role": "user", "content": "Hi"}])
        self.assertEqual(headers["User-Agent"], "latex-desk")
        self.assertEqual(self.call("claudeForget"), {"saved": False})
        self.assertEqual(self.keychain.key, "")
        self.assertEqual(self.call("claudeAsk", prompt="Hi", job="3")["code"], "no_key")

    def test_changing_to_another_key(self):
        self.call("claudeSave", key=GOOD)
        self.call("claudeSave", key=OTHER)
        self.call("claudeAsk", prompt="Hi", job="1")
        self.assertEqual(FakeApi.seen[-1][2]["X-Api-Key"], OTHER)

    def test_wrong_keys_are_not_saved(self):
        for key in ("sk-ant-api03-this-one-is-wrong", "", "short", 'x" -w "y' * 5, "a" * 30 + "\n", None, 5):
            self.assertEqual(self.call("claudeSave", key=key)["code"], "bad_key", key)
            self.assertEqual(self.keychain.key, "")

    def test_a_locked_keychain_is_reported(self):
        self.keychain.locked = True
        self.assertEqual(self.call("claudeSave", key=GOOD)["code"], "keychain")

    def test_refusals_from_the_api(self):
        self.keychain.key = GOOD
        for mode, code in {
            "revoked": "bad_key", "no credit": "no_credit", "blocked": "key_blocked", "no model": "key_blocked", "too large": "prompt_too_large",
            "limit": "rate_limited", "busy": "rate_limited", "broken": "upstream_error", "spend limit": "api_error", "refusal": "refused",
            "cut off": "offline", "overloaded midway": "rate_limited", "redirect": "upstream_error",
        }.items():
            FakeApi.mode = mode
            self.assertEqual(self.call("claudeAsk", prompt="Hi", job=mode)["code"], code, mode)
        self.assertNotIn("/elsewhere", [s[1] for s in FakeApi.seen])
        FakeApi.mode = "long"
        self.assertTrue(self.call("claudeAsk", prompt="Hi", job="long")["truncated"])
        self.assertEqual(self.call("claudeAsk", prompt="x" * (ai.MAX_PROMPT + 1), job="big")["code"], "prompt_too_large")
        self.assertEqual(ai._jobs, {})

    def test_no_connection(self):
        with mock.patch.object(claude, "API", "http://127.0.0.1:1/v1/"):
            self.assertEqual(self.call("claudeSave", key=GOOD)["code"], "offline")
            self.keychain.key = GOOD
            self.assertEqual(self.call("claudeAsk", prompt="Hi", job="1")["code"], "offline")

    def test_stop(self):
        self.keychain.key, FakeApi.mode = GOOD, "slow"
        out = []
        t = threading.Thread(target=lambda: out.append(self.call("claudeAsk", prompt="Hi", job="s")))
        t.start()
        while not self.call("aiStop", job="s")["stopped"]:
            time.sleep(0.02)
        t.join(5)
        self.assertEqual(out[0]["code"], "cancelled")
        time.sleep(0.3)
        self.assertTrue(FakeApi.closed)

    def test_needs_the_token(self):
        for name in {**ai.OPERATIONS, **claude.OPERATIONS}:
            self.assertEqual(self.api(name, {"X-Desk-Token": "wrong"})[0], 403, name)

    def test_the_key_stays_off_command_lines(self):
        with mock.patch.object(ai.subprocess, "run") as run:
            run.return_value.stdout = ""
            _SECURITY(ai._item("add-generic-password", claude.SERVICE, ' -U -w "%s"' % GOOD))
            self.assertNotIn(GOOD, " ".join(run.call_args.args[0]))
            self.assertIn(GOOD, run.call_args.kwargs["input"])

    def test_the_package_ships_no_key(self):
        for f in WEB.parent.rglob("*"):
            if f.is_file():
                self.assertIsNone(re.search(rb"sk-ant-[A-Za-z0-9_-]{8,}", f.read_bytes()), f)


_SECURITY = ai.security

if __name__ == "__main__":
    unittest.main()

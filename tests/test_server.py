"""Run with: python -m unittest discover tests"""

import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from latex_desk import cli, tex
from latex_desk.server import WEB, DeskServer


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.server = DeskServer(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        c.request(method, path, body, {"Host": host or self.server.address, **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def api(self, name, headers=None, host=None, **args):
        headers = {"X-Desk-Token": self.server.token, **(headers or {})}
        r, data = self.ask("POST", "/api/" + name, json.dumps(args), headers, host)
        return r.status, data

    # ---------- who may use it ----------
    def test_needs_the_token(self):
        for token in ("", "wrong", "\xe9"):
            status, _ = self.api("exec", {"X-Desk-Token": token}, command="touch ~/hacked")
            self.assertEqual(status, 403)
        self.assertFalse((self.home / "hacked").exists())

    def test_refuses_other_websites(self):
        for origin in ("https://evil.example", "null", "http://localhost:1234", "http://127.0.0.1:1"):
            self.assertEqual(self.api("homedir", {"Origin": origin})[0], 403, origin)
        self.assertEqual(self.api("homedir", {"Origin": self.server.origin})[0], 200)

    def test_refuses_dns_rebinding(self):
        for host in ("evil.example", "evil.example:%d" % self.server.server_address[1], "127.0.0.1"):
            self.assertEqual(self.api("homedir", host=host)[0], 403)
            self.assertEqual(self.ask("GET", "/", host=host)[0].status, 403)

    def test_never_agrees_to_cross_site_requests(self):
        r, _ = self.ask("OPTIONS", "/api/exec", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertGreaterEqual(r.status, 400)
        self.assertFalse([h for h, _ in r.getheaders() if h.lower().startswith("access-control")])

    def test_launch_code_works_once(self):
        code = self.server.launch_url().split("#launch=")[1]
        first, data = self.ask("POST", "/api/session", headers={"X-Launch-Code": code})
        self.assertEqual((first.status, json.loads(data)["token"]), (200, self.server.token))
        self.assertEqual(self.ask("POST", "/api/session", headers={"X-Launch-Code": code})[0].status, 403)
        self.assertEqual(self.ask("POST", "/api/session")[0].status, 403)
        self.assertEqual(self.ask("POST", "/api/launch")[0].status, 403)

    def test_listens_on_this_computer_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_serves_only_its_own_files(self):
        for path in ("/../server.py", "/%2e%2e/server.py", "/lib/", "//etc/passwd"):
            self.assertEqual(self.ask("GET", path)[0].status, 404, path)

    def test_page_holds_no_secret_and_forbids_other_scripts(self):
        r, data = self.ask("GET", "/")
        self.assertNotIn(self.server.token.encode(), data)
        scripts = re.search("script-src ([^;]*)", r.getheader("Content-Security-Policy")).group(1)
        self.assertNotIn("unsafe", scripts)
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))

    def test_pdf_scripts_stay_off(self):
        """CVE-2024-4367: every PDF is opened with isEvalSupported: false."""
        calls = re.findall(r"getDocument\([^)]*\)", (WEB / "index.html").read_text("utf-8"))
        self.assertTrue(calls)
        for c in calls:
            self.assertIn("isEvalSupported: false", c)

    # ---------- what it does ----------
    def test_files(self):
        self.assertEqual(self.api("mkdir", path="~/a/b", recursive=True)[0], 200)
        self.api("writeFile", path="~/a/b/é.tex", data="π\r\n")
        self.assertEqual(self.api("readFile", path="~/a/b/é.tex"), (200, "π\r\n".encode()))
        self.api("writeFile", path="~/a/x.bin", data="AP8=", encoding="base64")
        self.assertEqual(self.api("readFile", path="~/a/x.bin")[1], b"\0\xff")
        self.api("rename", src="~/a/x.bin", dst="~/a/y.bin")
        self.api("copyFile", src="~/a/y.bin", dst="~/a/z.bin")
        names = {e["name"]: e["isDirectory"] for e in json.loads(self.api("readdir", path="~/a")[1])["value"]}
        self.assertEqual(names, {"b": True, "y.bin": False, "z.bin": False})
        self.assertEqual(json.loads(self.api("stat", path="~/a/z.bin")[1])["value"]["size"], 2)
        self.api("rm", path="~/a", recursive=True)
        self.assertFalse((self.home / "a").exists())

    def test_errors_carry_a_code(self):
        status, data = self.api("readFile", path="~/missing")
        self.assertEqual(status, 400)
        self.assertTrue(json.loads(data)["error"].startswith("ENOENT"))
        self.assertEqual(self.api("readFile")[0], 400)
        self.assertEqual(self.api("nope")[0], 404)

    def test_commands(self):
        r = json.loads(self.api("exec", command="cat; echo oops >&2; exit 3", input="hi")[1])["value"]
        self.assertEqual((r["stdout"], r["stderr"], r["code"]), ("hi", "oops\n", 3))
        r = json.loads(self.api("exec", command="sleep 20 & sleep 20", timeout=300)[1])["value"]
        self.assertEqual((r["code"], r["signal"]), (None, "SIGKILL"))

    def test_second_start_reuses_the_first(self):
        port = self.server.server_address[1]
        self.assertIsNone(cli.running_url(port))
        cli.write_state(cli.state_file(port), self.server.launch_secret)
        self.assertEqual(cli.state_file(port).stat().st_mode & 0o777, 0o600)
        self.assertTrue(cli.running_url(port).startswith(self.server.origin + "/#launch="))

    def test_without_tex(self):
        # On a Mac the window opens and asks for MacTeX. Elsewhere the command stops and says what to install.
        for platform, opens in (("darwin", True), ("linux", False)):
            with mock.patch.object(tex.shutil, "which", return_value=None), mock.patch.object(tex.sys, "platform", platform), \
                 mock.patch.object(cli, "open_app", return_value=True) as app, mock.patch.object(cli, "DeskServer") as started:
                self.assertEqual(self.api("needsMacTeX"), (200, b'{"value": true}' if opens else b'{"value": false}'))
                if opens:
                    cli.main([])
                else:
                    self.assertRaises(SystemExit, cli.main, [])
                self.assertEqual(app.called, opens)
                started.assert_not_called()
        with mock.patch.object(tex.shutil, "which", return_value="/Library/TeX/texbin/latexmk"), mock.patch.object(tex.sys, "platform", "darwin"):
            self.assertEqual(self.api("needsMacTeX"), (200, b'{"value": false}'))


if __name__ == "__main__":
    unittest.main()

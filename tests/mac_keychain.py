"""The Anthropic key in this Mac's real Keychain, with a made-up key. Run on a test machine only."""

import contextlib
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from latex_desk import ai, claude

KEY = "sk-ant-api03-made-up-key-for-the-mac-test_-"


def listed():
    return subprocess.run(["security", "find-generic-password", "-s", claude.SERVICE], capture_output=True).returncode == 0


assert not listed(), "a key is already saved on this Mac; not touching it"
print("real API refuses it:", claude.save(key=KEY))
assert claude.save(key=KEY)["code"] == "bad_key" and not listed()
with mock.patch.object(claude, "_open", lambda *a: contextlib.nullcontext()):
    for key in (KEY, KEY + "2"):  # save, then replace
        assert claude.save(key=key) == {"saved": True}
        assert ai.read_secret(claude.SERVICE) == key
assert claude.saved() == {"saved": True} and listed()
assert claude.ask(prompt="hi", job="1")["code"] == "bad_key"
assert claude.forget() == {"saved": False} and not listed()
assert claude.ask(prompt="hi", job="2")["code"] == "no_key"
# A long, odd sign-in token, as OpenAI's could be.
LONG = "LaTeX Desk (test)"
ai.save_secret(LONG, "aZ0._~+/=-|:" * 280)
assert len(ai.read_secret(LONG)) == 3360
ai.forget_secret(LONG)
print("ok")

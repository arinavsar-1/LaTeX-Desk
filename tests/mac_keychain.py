"""The API keys in this Mac's real Keychain, with made-up keys. Run on a test machine only."""

import contextlib
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from latex_desk import ai, claude, openai


def listed(service):
    return subprocess.run(["security", "find-generic-password", "-s", service], capture_output=True).returncode == 0


for company, key in ((claude, "sk-ant-api03-made-up-key-for-the-mac-test_-"), (openai, "sk-proj-made-up-key-for-the-mac-test_-" + "x" * 130)):
    name = company.__name__
    assert not listed(company.SERVICE), "a key is already saved on this Mac; not touching it"
    print(name, "real API refuses it:", company.save(key=key))
    assert company.save(key=key)["code"] == "bad_key" and not listed(company.SERVICE)
    with mock.patch.object(company, "_open", lambda *a: contextlib.nullcontext()):
        for k in (key, key + "2"):  # save, then replace
            assert company.save(key=k) == {"saved": True}
            assert ai.read_secret(company.SERVICE) == k
    assert company.saved() == {"saved": True} and listed(company.SERVICE)
    assert company.ask(prompt="hi", job="1")["code"] == "bad_key"
    assert company.forget() == {"saved": False} and not listed(company.SERVICE)
    assert company.ask(prompt="hi", job="2")["code"] == "no_key"

# What versions 0.8.0 and 0.9.0 could have left behind.
assert not any(map(listed, openai.OLD_ITEMS)), "an old sign-in is on this Mac; not touching it"
for item, value in zip(openai.OLD_ITEMS, ("aZ0._~+/=-:" * 300, "oaiapp_made-up|user-made-up", "urn:uuid:made-up")):
    ai.save_secret(item, value)
    assert ai.read_secret(item) == value
assert openai.remove_old_sign_in() == {"removed": True} and not any(map(listed, openai.OLD_ITEMS))
assert openai.remove_old_sign_in() == {"removed": False}
print("ok")

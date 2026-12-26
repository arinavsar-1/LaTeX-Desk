"""Tries the features that need a real Mac or the internet, in Safari.

Run on a test machine only: it writes to ~/LaTeX and the login keychain.
Needs: pip install selenium, and sudo safaridriver --enable
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By

PAPER = Path.home() / "LaTeX" / "features"
SOURCE = r"""\documentclass%s
\begin{document}
\title{A sample paper}
\author{A. Author}
\maketitle
This sentense has two observatons in it. The rest is spelled correctly.

\bibliographystyle{plain}
\bibliography{refs}
\end{document}
"""
failed = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name, "" if ok else detail, flush=True)
    if not ok:
        failed.append(name)


def sh(cmd, **k):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60, **k)


def wait(test, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        try:
            v = test()
            if v:
                return v
        except Exception:
            pass
        time.sleep(0.3)
    return None


class Page:
    def __init__(self):
        self.server = subprocess.Popen(["latex-desk", "--no-open"], stdout=subprocess.PIPE, text=True)
        url = None
        while not url:
            line = self.server.stdout.readline()
            assert line, "the server stopped"
            url = re.search(r"http\S+", line)
        self.d = webdriver.Safari() if sys.platform == "darwin" else webdriver.Chrome()
        self.d.set_script_timeout(20)
        self.d.set_window_size(1400, 850)
        self.d.get(url.group())

    def js(self, code, *a):
        return self.d.execute_script(code, *a)

    def text(self, i):
        return self.js("return document.getElementById(arguments[0]).textContent", i)

    def value(self, i):
        return self.js("return document.getElementById(arguments[0]).value", i)

    def shown(self, i):
        return self.js("return !document.getElementById(arguments[0]).hidden", i)

    def click(self, i):
        self.js("document.getElementById(arguments[0]).click()", i)

    def fill(self, i, v):
        self.js("const e=document.getElementById(arguments[0]);e.value=arguments[1];e.dispatchEvent(new Event('input',{bubbles:true}))", i, v)

    def editor(self, code, *a):
        return self.js("const c=document.querySelector('.CodeMirror').CodeMirror;" + code, *a)

    def command(self, label):
        """Run a command by name from the search box."""
        self.click("palbtn")
        self.fill("palq", label)
        time.sleep(0.4)
        self.js("document.getElementById('palq').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true,cancelable:true}))")
        time.sleep(0.4)

    def open(self):
        wait(lambda: self.js("const b=[...document.querySelectorAll('.pj')].find(b=>b.textContent.includes('features'));if(b)b.click();return !!b"))
        assert wait(lambda: "sample paper" in self.editor("return c.getValue()")), "the paper didn't open"

    def shot(self, name):
        self.d.save_screenshot("shots/%s.png" % name)

    def close(self):
        self.d.quit()
        self.server.send_signal(2)
        self.server.wait(10)


def spelling(p):
    words = "return [...document.querySelectorAll('.misspelt')].map(e=>e.textContent)"
    got = wait(lambda: p.js(words)) or []
    check("spelling underlines only the mistakes", sorted(got) == ["observatons", "sentense"], got)
    check("spelling didn't switch itself off", not p.shown("spellnote"))
    p.js("const e=[...document.querySelectorAll('.misspelt')].find(e=>e.textContent==='sentense'),r=e.getBoundingClientRect();"
         "e.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.x+r.width/2,clientY:r.y+r.height/2}))")
    menu = wait(lambda: p.js("return [...document.querySelectorAll('#deskmenu button')].map(b=>b.textContent)")) or []
    check("spelling suggests the right word", "sentence" in menu, menu)
    p.shot("spelling")
    p.js("[...document.querySelectorAll('#deskmenu button')].find(b=>b.textContent==='sentence')?.click()")
    check("picking a suggestion fixes the word", wait(lambda: "This sentence has" in p.editor("return c.getValue()"), 5))


def citations(p):
    for asked, title, key in (
        ("10.1038/s41586-020-2649-2", "Array programming with NumPy", "Harris2020"),
        ("https://doi.org/10.3847/1538-3881/aabc4f", "Building an Open-science Project", "PriceWhelan2018"),
        ("https://arxiv.org/abs/1801.02634", "Astropy", ""),
        ("arXiv:2207.14220v1", "Catalog of spiral arm tangents", "Vallee2022"),
    ):
        p.editor("c.setCursor({line:5,ch:0})")
        p.command("Find a citation")
        p.fill("cin", asked)
        wait(lambda: p.shown("cprev") or not re.search("^(Looking|$)", p.text("cmsg")), 40)
        got = p.value("cprev") if p.shown("cprev") else p.text("cmsg")
        check("looks up " + asked, title.lower() in got.lower().replace("{", "").replace("}", "") and key in got, got[:600])
        check("  and tidies it", "<" not in got and not re.search(r"author\s*=\s*\{\s*and ", got), got[:600])
        print(got[:300])
        p.shot("cite")
        p.click("cadd")
        wait(lambda: not p.shown("citebox"), 8)
    bib = (PAPER / "refs.bib").read_text() if (PAPER / "refs.bib").exists() else ""
    check("adds the entries to refs.bib", len(re.findall(r"^@", bib, re.M)) >= 3, bib[:300])
    check("leaves the paper's text alone", "\\cite" not in p.editor("return c.getValue()"))
    # Cite them all by hand, so that compiling has something to look up.
    p.editor("c.replaceRange('\\\\cite{'+arguments[0]+'}\\n',{line:5,ch:0})", ",".join(re.findall(r"^@\w+\{([^,]+),", bib, re.M)))
    p.command("Find a citation")
    p.fill("cin", "10.1038/this-is-not-a-real-doi-0000")
    msg = wait(lambda: re.search("No paper|Couldn", p.text("cmsg")), 40)
    check("says so when a DOI doesn't exist", msg and "No paper" in p.text("cmsg"), p.text("cmsg"))
    p.js("document.querySelector('[data-close=citebox]').click()")


def arxiv_fallback(p):
    """With doi.org out of reach, arXiv papers still work."""
    p.js("const f=window.fetch;window.fetch=(u,o)=>{if(String(u).endsWith('/exec')&&o.body.includes('doi.org'))o={...o,body:o.body.replace('https://doi.org/','https://doi.invalid/')};return f(u,o)};window.__fetch=f")
    p.command("Find a citation")
    p.fill("cin", "arXiv:1706.03762")
    wait(lambda: p.shown("cprev") or not re.search("^(Looking|$)", p.text("cmsg")), 60)
    check("falls back to arxiv.org", "eprint" in p.value("cprev"), p.text("cmsg"))
    print(p.value("cprev")[:300])
    p.js("window.fetch=window.__fetch;document.querySelector('[data-close=citebox]').click()")


def compiles(p):
    p.click("compile")
    time.sleep(1)
    done = wait(lambda: p.text("compile") == "Recompile" and re.search("Compiled|error|isn", p.text("status")), 120)
    log = PAPER / ".texbuild" / "main.log"
    log = log.read_text(errors="replace") if log.exists() else ""
    check("compiles with the citations", done and "Compiled" in p.text("status"), p.text("status"))
    check("no citation is left undefined", "undefined citations" not in log and "There were undefined references" not in log, log[-800:])
    p.shot("compiled")


def looks(p):
    """Interface styles, night mode and editor themes, as Safari draws them."""
    pick = "const p=document.getElementById(arguments[0]);p.value=arguments[1];p.onchange();return p.value===arguments[1]"
    page = "return getComputedStyle(document.documentElement).colorScheme"
    back = "return getComputedStyle(document.querySelector('.CodeMirror')).backgroundColor"
    names = [n for n in p.js("return [...document.getElementById('p-ui').options].map(o=>o.value)") if n]
    check("offers eight styles", len(names) == 8, names)
    seen = set()
    for n in names:
        p.js(pick, "p-ui", n)
        for theme, scheme in (("dark", "dark"), ("light", "light")):
            p.js(pick, "p-theme", theme)
            check("%s, night mode %s" % (n, theme), p.js(page) == scheme, p.js(page))
        seen.add(p.js("const s=getComputedStyle(document.getElementById('projbtn'));return s.backgroundImage+s.backgroundColor+s.boxShadow+s.borderRadius+s.fontFamily"))
        check(n + " fits the window", p.js("return document.documentElement.scrollWidth<=innerWidth&&document.querySelector('footer').getBoundingClientRect().bottom<=innerHeight+1"))
        time.sleep(0.4)
        end = p.js("const c=document.querySelector('.CodeMirror');return c.querySelector('.CodeMirror-lines').getBoundingClientRect().right-c.getBoundingClientRect().right")
        check(n + " shows whole lines", end <= 1, end)
        p.shot("look-" + n)
    check("every style looks different", len(seen) == 8, len(seen))
    p.js(pick, "p-ui", "")
    p.js(pick, "p-editor", "nord")
    check("a dark editor theme works by day", p.js(back) == "rgb(46, 52, 64)", p.js(back))
    p.js(pick, "p-editor", "")


def token(p, secret):
    p.command("Overleaf settings")
    wait(lambda: p.shown("olpanel"))
    check("asks for a token at first", wait(lambda: p.shown("oltokenbox"), 5))
    p.fill("oltoken", secret)
    p.click("oltokensave")
    check("token saved", wait(lambda: p.shown("oltokenok"), 20), p.text("status"))
    check("token field is emptied", p.js("return document.getElementById('oltoken').value") == "")
    # Listing the item needs no permission. Its password is read by the helper that stored it, as the app does.
    r = sh("security find-internet-password -s git.overleaf.com")
    check("token is in the keychain", r.returncode == 0 and secret not in r.stdout, r.stderr)
    r = sh("printf 'protocol=https\\nhost=git.overleaf.com\\n\\n' | git credential-osxkeychain get")
    check("Git gets the same token back", "password=" + secret in r.stdout, r.stderr)
    kept = [f for f in Path.home().glob("L*/**/*") if f.is_file() and f.stat().st_size < 3e6 and "LaTeX" in str(f) and secret.encode() in f.read_bytes()]
    check("token isn't in LaTeX Desk's files", not kept, kept)


def token_later(p):
    p.command("Overleaf settings")
    check("token is remembered after a restart", wait(lambda: p.shown("oltokenok"), 20))
    # Overleaf's own server, with the made-up token: it has to answer and refuse.
    p.fill("olurl", "https://git.overleaf.com/000000000000000000000000")
    p.click("oltest")
    wait(lambda: p.shown("olerr"), 70)
    print("Overleaf:", p.text("olerr"))
    check("Overleaf's server answers and refuses a made-up token", "refused the sign-in" in p.text("olerr"), p.text("olerr"))
    p.shot("overleaf")
    p.click("oltokenforget")
    check("token can be forgotten", wait(lambda: p.shown("oltokenbox"), 20))
    check("token has left the keychain", sh("security find-internet-password -s git.overleaf.com").returncode != 0)


def sync(p):
    """The whole sync with this Mac's Git, against a local stand-in for Overleaf."""
    sh("rm -rf /tmp/ol.git /tmp/olw; git init -q --bare -b master /tmp/ol.git; git clone -q /tmp/ol.git /tmp/olw; cp -R %s/. /tmp/olw/; cd /tmp/olw; rm -rf .texbuild; "
       "git add -A; git -c user.name=a -c user.email=a@b.c commit -qm x; git push -q origin HEAD:master" % PAPER)
    p.js("window.__OLTEST=true")
    p.fill("olurl", "/tmp/ol.git")
    p.click("ollink")
    wait(lambda: p.text("olsyncbtn") == "Sync Overleaf", 20)
    p.click("olclose")
    sh("cd /tmp/olw; echo 'From a co-author.' > coauthor.tex; git add -A; git -c user.name=a -c user.email=a@b.c commit -qm y; git push -q origin HEAD:master")
    p.editor("c.replaceRange('% From me.\\n',{line:1,ch:0})")
    p.click("olsyncbtn")
    ok = wait(lambda: p.text("olst").startswith("✓"), 30)
    check("sync reports success", ok, p.text("olst") + p.text("olerr"))
    check("sync sends my edit", "% From me." in sh("git -C /tmp/ol.git show master:main.tex").stdout)
    check("sync brings in the co-author's file", (PAPER / "coauthor.tex").exists())


def main():
    full = "--full-tex" in sys.argv
    os.makedirs("shots", exist_ok=True)
    PAPER.mkdir(parents=True, exist_ok=True)
    (PAPER / "main.tex").write_text(SOURCE % ("[twocolumn]{aastex631}" if full else "{article}"))
    secret = "made-up-token-" + os.urandom(6).hex()
    p = Page()
    p.open()
    for step in [compiles] if full else [spelling, citations, arxiv_fallback, compiles, looks, lambda q: token(q, secret)]:
        run(step, p)
    p.close()
    if not full:
        p = Page()
        p.open()
        run(token_later, p)
        run(sync, p)
        p.close()
    print("%d failed" % len(failed))
    sys.exit(bool(failed))


def run(step, p):
    try:
        step(p)
    except Exception as e:
        check(getattr(step, "__name__", "step"), False, repr(e)[:500])
        p.shot("failed")


if __name__ == "__main__":
    main()

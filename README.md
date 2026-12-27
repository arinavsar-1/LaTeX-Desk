# LaTeX Desk

A LaTeX editor that runs on your own Mac. Edit, compile and see the PDF side by side, with optional Overleaf sync.

> **LaTeX Desk changes constantly, so update it often.** Quit the app, then run:
>
> ```sh
> python3 -m pip install --upgrade git+https://github.com/arinavsar-1/LaTeX-Desk.git
> latex-desk
> ```

![LaTeX Desk with a sample paper open](https://raw.githubusercontent.com/arinavsar-1/LaTeX-Desk/main/docs/screenshot.png)

- **Write:** autocomplete for citations, references and commands, spelling, find and replace, and an outline.
- **Compile:** uses your own TeX installation, recompiles when a figure changes, and shows the first error above the PDF in plain words, with a button that takes you to it.
- **Jump** between a line in the source and the same place in the PDF.
- **Go back:** version history, with a PDF that marks what changed.
- **Finish:** checks for missing references and repeated words, and packs a .zip for a journal or arXiv, [checked against arXiv's rules](#submission-package).
- **Organize:** sort projects into folders (it starts with Papers and Proposals), or remove one from the list and keep its files.
- **Rename or move files:** double-click a file to rename it, or drag it onto a folder. LaTeX Desk offers to update the lines of your paper that use the old name.
- **Pick up where you left off:** each paper reopens with the same tabs, line and PDF page.
- **Review:** comments and suggested changes, with Accept and Reject. This is off until you turn it on.
- **Find citation:** search SciX (the new home of NASA ADS) for a paper, choose what to call it, and [add its BibTeX to your .bib file](#find-citation). A DOI or arXiv link works too.
- **Ask Claude or OpenAI:** ask about your paper or have its LaTeX errors fixed, with your own Anthropic or OpenAI API key. You approve each change. Optional, and [use it with care](#ask-claude-or-openai).
- **Your own AI agent:** papers are ordinary folders, so an agent such as Claude Code [can work on them too](#use-your-own-ai-agent).
- **Overleaf:** two-way sync through Overleaf's Git access.
- **Make it yours:** night mode on or off, interface styles from 1991 to 2025, and [color themes for the editor](#night-mode-styles-and-editor-colors).

## What you need

- A Mac with macOS 12 or newer and Safari 17.5 or newer (both come with macOS updates), and Python 3.9 or newer.
- Apple's command line tools: `xcode-select --install`
- [MacTeX](https://www.tug.org/mactex/mactex-download.html), which does the compiling (a download of several GB). If it's missing, LaTeX Desk tells you when it opens and links to the download.
- For Overleaf sync only: a project whose owner has a paid Overleaf plan, and your own [Overleaf Git token](https://docs.overleaf.com/integrations-and-add-ons/git-integration-and-github-synchronization/git-integration/git-integration-authentication-tokens).
- For searching SciX only: a free [SciX token](https://scixplorer.org/user/settings/token) of your own.
- For the 🤖 button only: your own Anthropic or OpenAI API key. That company bills you for what you use.
- Optional: [pandoc](https://pandoc.org/installing.html), for better Word imports.

## Install

In Terminal:

```sh
python3 -m pip install git+https://github.com/arinavsar-1/LaTeX-Desk.git
latex-desk
```

The second command puts **LaTeX Desk** in the Applications folder in your home folder, and opens it. After that, open it like any other app, from Spotlight, Finder or the Dock.

pip can't install MacTeX itself. If it's missing, a pop-up in the app links to the [download page](https://www.tug.org/mactex/mactex-download.html). You can open the app without it, but papers won't compile until it's installed.

If pip says the environment is "externally managed" (common with Homebrew's Python), give LaTeX Desk its own environment instead:

```sh
python3 -m venv ~/.latex-desk
~/.latex-desk/bin/pip install git+https://github.com/arinavsar-1/LaTeX-Desk.git
~/.latex-desk/bin/latex-desk
```

If `latex-desk` isn't found after installing, use `python3 -m latex_desk`.

## Use

The start screen offers a new paper, an Overleaf project, a folder you already have, or a .zip or Word file. Later, use **＋ Add** under Projects. Keep your papers in a folder called `LaTeX` in your home folder, because macOS can block access to Documents, Desktop, Downloads and iCloud.

To use a browser instead of the app, run `latex-desk --tab`. `latex-desk --help` lists the other options.

### Night mode, styles and editor colors

<img src="https://raw.githubusercontent.com/arinavsar-1/LaTeX-Desk/main/docs/interface-styles.jpg" width="100%" alt="The same sample paper in the eight interface styles, from 1991 black and white to 2025 glass, and once more in the glass style with night mode on">

These are in Settings (**LaTeX Desk** → Settings… in the menu bar, **•••** → Settings, or ⌘,), and change right away. They work in any combination.

- **Night mode:** Off, On, or Same as this Mac. You can also type "night" in the search box at the top.
- **Interface style:** LaTeX Desk's own look, or one of eight drawn in the manner of its time. Each has a day and a night version.

  | Style | After |
  | --- | --- |
  | 1991 · Black and white | [Mac System 7](https://en.wikipedia.org/wiki/System_7) |
  | 1995 · Gray bevels | [Windows 95](https://en.wikipedia.org/wiki/Windows_95) |
  | 2001 · Glossy blue | [Aqua, in Mac OS X 10.0](https://en.wikipedia.org/wiki/Mac_OS_X_10.0) |
  | 2001 · Blue and green | [Luna, in Windows XP](https://en.wikipedia.org/wiki/Windows_XP_visual_styles) |
  | 2011 · Leather and linen | [Skeuomorphic apps](https://en.wikipedia.org/wiki/Skeuomorph), as in Mac OS X Lion |
  | 2013 · Flat | [Flat design](https://en.wikipedia.org/wiki/Flat_design), as in iOS 7 |
  | 2014 · Paper and shadow | [Material Design](https://en.wikipedia.org/wiki/Material_Design) |
  | 2025 · Glass | [Liquid Glass](https://en.wikipedia.org/wiki/Liquid_Glass) |

- **Editor colors:** Solarized, Gruvbox and High contrast follow night mode. Paper is always light. Nord, Dracula, Monokai, Blue screen, Green terminal and Amber terminal are always dark. Some colors are a little stronger than in the original themes, so that math and comments stay easy to read.

The PDF always keeps its real colors.

### Overleaf sync

1. In Overleaf, open Account Settings, then Git integration, and create a token.
2. In LaTeX Desk, click **＋ Add**, choose **From Overleaf**, and paste the project's link and your token.

The token is kept in your Mac's Keychain. Never share it.

### Comments and suggested changes

Select some text and choose **Comment or suggest** in the ••• menu, or press ⌘⌥M. The first time, LaTeX Desk explains what the feature does and asks before turning it on.

- They are saved in your `.tex` files, so anyone you send the source to can read them. The submission package leaves comments out, and isn't made while suggestions are open.
- They don't appear in Overleaf's own review panel, and comments made there don't appear here. A co-author can add one by typing `%% COMMENT (Name): text` on its own line in the source.
- Suggestions show in the PDF, blue for added and red for removed, until you accept or reject them.
- Syncing through Git, with or without this feature, [can move or delete comments and tracked changes](https://docs.overleaf.com/integrations-and-add-ons/git-integration-and-github-synchronization/git-integration) in Overleaf's review panel.

### Find citation

The button is at the top left of the window, in the same row as Recompile. You can also press ⌘⇧C.

<img src="https://raw.githubusercontent.com/arinavsar-1/LaTeX-Desk/main/docs/find-citation-toolbar.png" width="100%" alt="The LaTeX Desk window. In the toolbar, from the left: a sidebar button, Recompile, the robot button, then Find citation, outlined in red">

It opens this window:

<img src="https://raw.githubusercontent.com/arinavsar-1/LaTeX-Desk/main/docs/find-citation.png" width="600" alt="Find citation showing Discovery of a shell around Alpha Lyrae (Aumann et al. 1984), with its BibTeX ready to add">

1. Click **Find citation**, type a title, author or year, and press Return. You can also paste a DOI, an arXiv link or BibTeX.
2. Pick the paper, and choose the name you want to use in `\cite{}`.
3. Edit the BibTeX if you like, then click **Add** to save it to your .bib file.

It tells you if the paper is already in your bibliography or the name is taken. The first search asks for your SciX token, which is kept in your Mac's Keychain. Searches go to SciX, which sets a daily limit and has its own [terms](https://adsabs.github.io/scixhelp/policies-scix/terms/).

This is new, and searching with a real SciX token hasn't been confirmed yet. Check each entry before you use it.

### Submission package

**•••** → Submission package compiles a copy of your paper on its own and checks it against [arXiv's documented rules](https://info.arxiv.org/help/submit_tex.html). If it finds errors, it lists them and offers to fix what it can, in the copy only. LaTeX errors go to Claude or OpenAI, whichever you have set up and chosen, and only if you agree. You see each change, and your own files change only if you say so. Always look through the PDF arXiv makes before you submit.

### Ask Claude or OpenAI

> **Use with discretion.** AI can make mistakes, and accidental deletions are possible. Read every change before you apply it.

The 🤖 button is at the top left of the window, next to Recompile.

<img src="https://raw.githubusercontent.com/arinavsar-1/LaTeX-Desk/main/docs/robot-button.png" width="100%" alt="The LaTeX Desk window with a sample paper open. The robot button, to the right of Recompile, is outlined in red">

Click it, and choose Claude or OpenAI at the top of the window. Then ask a question, or leave the box empty to have the paper's errors fixed.

<img src="https://raw.githubusercontent.com/arinavsar-1/LaTeX-Desk/main/docs/ask-figure.png" width="100%" alt="A question about a figure that is called 2.1 in the text but 1 in its caption. Below it, an explanation, a proposed change to the figure's lines, and a button to apply it">

<sub>The answer is an example made for the picture.</sub>

- **What is sent:** nothing until you press **Ask** or **Fix problems**. Then the company you chose gets your question, the compiler's messages, the lines around your cursor and around each problem, the setup lines of your main file, your last three questions and answers and, when they matter, your citation keys, labels or file names. The whole paper is sent only if you tick that box. **See exactly what is sent** shows the full text first. Switching between the two starts a new conversation, so neither gets what you asked the other.
- **Changes:** the AI can't edit your files by itself. You see each proposed change and apply the ones you want. Changes that remove a lot of text start unticked. **Undo** takes them back, and the earlier text is kept in Version history.

**With Claude**

- **Set up:** paste an [Anthropic API key](https://platform.claude.com/settings/keys). It is kept in your Mac's Keychain. **Forget key** removes it. Never share it.
- **Who pays:** you do. Anthropic bills your API account for what you use, at its [API prices](https://platform.claude.com/docs/en/about-claude/pricing) for Claude Opus 5.6. This is separate from a Claude subscription, which can't be used here.
- Accounts with zero data retention can't use this model.

**With OpenAI**

This is new, and hasn't been confirmed with a real OpenAI key yet.

- **Set up:** paste an [OpenAI API key](https://platform.openai.com/api-keys). It is kept in your Mac's Keychain. **Forget key** removes it. Never share it.
- **Who pays:** you do. OpenAI bills your API account for what you use, at its [API prices](https://developers.openai.com/api/docs/models/gpt-6.2-sol) for GPT-6.2 Sol. This is [separate from a ChatGPT plan](https://developers.openai.com/api/docs/quickstart).
- **Your data:** what you send goes from your Mac to OpenAI. OpenAI says it [doesn't train on it](https://developers.openai.com/api/docs/guides/your-data) unless you opt in, and normally keeps logs for up to 30 days.
- **If you signed in with ChatGPT in 0.8.0 or 0.9.0:** that is gone. The first start of this version cancels the sign-in at OpenAI and removes it from your Keychain. If you were offline then, or want to be sure, also disconnect LaTeX Desk in ChatGPT's settings, under Security and login.

### Use your own AI agent

Each paper is an ordinary folder on your Mac, in `~/LaTeX`, so an agent you already use, such as Claude Code or Claude Cowork, can read and edit it. Give the agent only that paper's folder. It asks for permission through its own settings, not through LaTeX Desk. Its changes show up in LaTeX Desk within a few seconds. Wait until it is done before you edit the same file.

> **Use with discretion.** Agents can make mistakes, make up facts and citations, and delete things by accident. Check every change. If the paper syncs with Overleaf automatically, the agent's changes go there too. While LaTeX Desk is open, Version history keeps the text from before an agent's changes, but not figures.

### Update or remove

To update, quit LaTeX Desk, then run:

```sh
python3 -m pip install --upgrade git+https://github.com/arinavsar-1/LaTeX-Desk.git
latex-desk
```

To remove it, move LaTeX Desk from your Applications folder to the Trash, then run `python3 -m pip uninstall latex-desk`.

Your papers are ordinary files and stay where they are. Version history is in `~/Library/Application Support/LaTeX Desk`.

## Safety

LaTeX Desk reads and writes your files and runs LaTeX and Git, so it can do anything your own account can.

- The app is compiled on your own Mac from [main.m](src/latex_desk/mac/main.m), so there is no prebuilt program to trust.
- Its server listens only on your own computer (127.0.0.1).
- Every request needs a secret that only the LaTeX Desk window has, so other websites open in your browser can't use it.
- **iCloud backup is on by default.** If you use iCloud Drive, a copy of each open project is kept in its `LaTeX` folder. Turn it off under **•••** → Settings.
- Nothing else is uploaded, except to Overleaf if you turn on sync, and to Anthropic or OpenAI when you use [the 🤖 button](#ask-claude-or-openai). Looking up a citation sends its DOI or arXiv ID to doi.org, and searching for one sends your search to SciX.
- The PDF viewer has script execution turned off, which closes [CVE-2024-4367](https://github.com/advisories/GHSA-wgrm-67xf-hhpq).

As with any LaTeX editor, only compile papers from people you trust.

## Status

Made for macOS. On Linux it opens in a browser, without spelling, the 🤖 button or a saved Overleaf token. It doesn't run on Windows.

To run the tests from a copy of this repository: `pip install -e .`, then `python -m unittest discover tests`.

LaTeX Desk is not affiliated with Overleaf, Anthropic, OpenAI, Apple, Microsoft or Google.

## License

[MIT](LICENSE). The bundled libraries (CodeMirror, PDF.js, fflate and mammoth.js) keep their own licenses, listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

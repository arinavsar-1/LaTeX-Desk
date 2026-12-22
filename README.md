# LaTeX Desk

A LaTeX editor that runs on your own Mac. Edit, compile and see the PDF side by side, with optional Overleaf sync.

![LaTeX Desk with a sample paper open](https://raw.githubusercontent.com/arinavsar-1/latex-desk/main/docs/screenshot.png)

- **Write:** autocomplete for citations, references and commands, spelling, find and replace, and an outline.
- **Compile:** uses your own TeX installation, recompiles when a figure changes, and explains common errors in plain words.
- **Jump** between a line in the source and the same place in the PDF.
- **Go back:** version history, with a PDF that marks what changed.
- **Finish:** checks for missing references and repeated words, and packs a .zip for arXiv or a journal.
- **Overleaf:** two-way sync through Overleaf's Git access.

## What you need

- A Mac with Python 3.9 or newer.
- [MacTeX](https://tug.org/mactex/), which does the compiling (a large download).
- Apple's command line tools, for installing from GitHub and for Overleaf sync: `xcode-select --install`
- For Overleaf sync only: a project whose owner has a paid Overleaf plan, and your own [Overleaf Git token](https://docs.overleaf.com/integrations-and-add-ons/git-integration-and-github-synchronization/git-integration/git-integration-authentication-tokens).
- Optional: [pandoc](https://pandoc.org/installing.html), for better Word imports.

## Install

```sh
python3 -m pip install git+https://github.com/arinavsar-1/latex-desk.git
```

If pip says the environment is "externally managed" (common with Homebrew's Python), give LaTeX Desk its own environment:

```sh
python3 -m venv ~/.latex-desk
~/.latex-desk/bin/pip install git+https://github.com/arinavsar-1/latex-desk.git
```

and use `~/.latex-desk/bin/latex-desk` in place of `latex-desk` below.

## Use

```sh
latex-desk
```

LaTeX Desk opens in a window of its own if you have Chrome, Edge or Brave, and otherwise in a tab of your default browser. Keep the Terminal window open while you work, and press Ctrl+C there to quit. Running `latex-desk` again while it is open gives you a new window.

Click **＋ Add** under Projects to start. Keep your papers in a folder called `LaTeX` in your home folder, because macOS can block access to Documents, Desktop, Downloads and iCloud.

| Option | What it does |
| --- | --- |
| `--tab` | opens a tab in your default browser |
| `--port 47900` | uses another port, if the usual one (47823) is taken |
| `--no-open` | only prints the link |

If `latex-desk` isn't found after installing, use `python3 -m latex_desk`.

### Overleaf sync

1. In Overleaf, open Account Settings, then Git integration, and create a token.
2. In LaTeX Desk, click **＋ Add**, choose **From Overleaf**, and paste the project's link and your token.

The token is kept in your Mac's Keychain. Never share it.

### Update or remove

```sh
python3 -m pip install --force-reinstall git+https://github.com/arinavsar-1/latex-desk.git
python3 -m pip uninstall latex-desk
```

Your papers are ordinary files and stay where they are. Version history is in `~/Library/Application Support/LaTeX Desk`.

## Safety

LaTeX Desk reads and writes your files and runs LaTeX and Git, so it has the same access to your Mac as any program you start in Terminal.

- Its server listens only on your own computer (127.0.0.1).
- Every request needs a secret that only the LaTeX Desk window has, so other websites open in your browser can't use it.
- **iCloud backup is on by default.** If you use iCloud Drive, a copy of each open project is kept in its `LaTeX` folder. Turn it off under **•••** → Settings.
- Nothing else is uploaded, except to Overleaf if you turn on sync. Looking up a citation sends its DOI or arXiv ID to doi.org.
- The PDF viewer has script execution turned off, which closes [CVE-2024-4367](https://github.com/advisories/GHSA-wgrm-67xf-hhpq).

As with any LaTeX editor, only compile papers from people you trust.

## Status

Beta, and made for macOS. Most of it also runs on Linux, where it is tested, but spelling and saving an Overleaf token need a Mac. It doesn't run on Windows.

To run the tests from a copy of this repository: `pip install -e .`, then `python -m unittest discover tests`.

LaTeX Desk is not affiliated with Overleaf.

## License

[MIT](LICENSE). The bundled libraries (CodeMirror, PDF.js, fflate and mammoth.js) keep their own licenses, listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

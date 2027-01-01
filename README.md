# IdeaForge

A personal desktop app for Linux and Mac that finds problems worth solving, checks whether a solution already exists,
and keeps your best ideas. It runs on your computer, with no account and no server.

**[User guide](docs/USER_GUIDE.md)**: how to set it up, use it and connect Claude.

## Install on Linux

On Ubuntu 24.04 or later, download the `.deb` from [Releases](https://github.com/luckace82/ideaforge/releases/latest) and
run `sudo apt install ./ideaforge_*_amd64.deb`. Or build it:

    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python -r requirements-dev.txt
    packaging/build.sh                                   # build the app and the .deb (about 45 seconds)
    sudo apt install ./dist/ideaforge_1.1.1_amd64.deb    # for every user, or:
    packaging/install-user.sh                            # only for you, without sudo (--remove uninstalls)

`ideaforge --check` prints what is working without opening a window.

## Install on a Mac

On Apple silicon, download the app from [Releases](https://github.com/luckace82/ideaforge/releases/latest). Or build it,
with [uv](https://docs.astral.sh/uv/) installed:

    git clone https://github.com/luckace82/ideaforge.git && cd ideaforge
    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python -r requirements-dev.txt
    packaging/build-mac.sh
    cp -R dist/IdeaForge.app /Applications/

## Run from source

After the two `uv` commands above:

    .venv/bin/python app.py

## AI

- **Ollama (default).** You need one chat model, for example `ollama pull llama3.1:8b`. IdeaForge starts Ollama when
  needed and stops it on exit. With `ollama pull nomic-embed-text` it also recognizes reworded repeats.
- **Claude (optional).** Use your own Claude Code sign-in and plan, or the Claude API.
- **OpenRouter (optional).** Add a key and choose a model in Settings.

Everything except Ollama sends your ideas to the cloud.

On an RTX 3060 laptop with llama3.1:8b, one evaluated idea takes about 20 to 40 seconds and research takes about 35.

## Built-in browser

Links to sources open inside the app. The browser opens websites only, has no downloads, refuses requests for things like
your location or camera, and forgets cookies and history when you leave it. Switch it off in Settings to use your default
browser. `ideaforge --check-browser` shows whether it works and how it is protected.

## What leaves your computer

With Ollama, only search words, sent to DuckDuckGo, GitHub, Hacker News, arXiv and Crossref when you research, search or look for
New technology ideas. Each service can be switched off in Settings. Websites you open
in the built-in browser see your visit, as in any browser. API keys are kept in the system keyring (the Keychain on a Mac).

## Your data

Ideas are in `~/.local/share/ideaforge/ideaforge.db`, or `~/Library/Application Support/IdeaForge/ideaforge.db` on a
Mac. Use Settings > Back up now to copy them. To restore, close the
app and put the copy in that place.

## Shortcuts

Ctrl+1 to Ctrl+6: pages. Ctrl+F: search the vault. Ctrl+N: add an idea. Ctrl+Q: quit. On a Mac, use Command instead of Ctrl.

## Development

    .venv/bin/python -m pytest                                      # 124 tests, no network or AI needed
    PYTHONPATH=src .venv/bin/python scripts/live_check.py build 1   # the real AI and search services
    xvfb-run -a .venv/bin/python scripts/screenshots.py OUT         # pictures of every page

See `docs/` for requirements, architecture, contracts and decisions.

## License

[MIT](LICENSE). The bundled `libxcb-cursor` library has its [own license](assets/lib/libxcb-cursor0.LICENSE).

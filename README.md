# IdeaForge

A personal Linux desktop app that finds problems worth solving, checks whether a solution already exists,
and keeps your best ideas. It runs on your computer, with no account and no server.

**[User guide](docs/USER_GUIDE.md)**: how to set it up, use it and connect Claude.

## Install

    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python -r requirements-dev.txt
    packaging/build.sh                                   # build the app and the .deb (about 35 seconds)
    sudo apt install ./dist/ideaforge_1.0.0_amd64.deb    # for every user, or:
    packaging/install-user.sh                            # only for you, without sudo (--remove uninstalls)

`ideaforge --check` prints what is working without opening a window.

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

## What leaves your computer

With Ollama, only search words, sent to DuckDuckGo, GitHub, Hacker News, arXiv and Crossref when you research, search or look for
New technology ideas. Each service can be switched off in Settings. API keys are kept in the system keyring.

## Your data

Ideas are in `~/.local/share/ideaforge/ideaforge.db`. Use Settings > Back up now to copy them. To restore, close the
app and put the copy in that place.

## Shortcuts

Ctrl+1 to Ctrl+6: pages. Ctrl+F: search the vault. Ctrl+N: add an idea. Ctrl+Q: quit.

## Development

    .venv/bin/python -m pytest                                      # 111 tests, no network or AI needed
    PYTHONPATH=src .venv/bin/python scripts/live_check.py build 1   # the real AI and search services
    xvfb-run -a .venv/bin/python scripts/screenshots.py OUT         # pictures of every page

See `docs/` for requirements, architecture, contracts and decisions.

## License

[MIT](LICENSE). The bundled `libxcb-cursor` library has its [own license](assets/lib/libxcb-cursor0.LICENSE).

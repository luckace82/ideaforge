# Decisions

**D1. The package is `src/ideaforge/`,** not loose folders in `src/`. Names like `core` and `ui` clash easily.

**D2. APScheduler 3.11, not 4.** Version 4 is still an alpha that its authors advise against for production.

**D3. The database decides when schedules run.** APScheduler's own job store would be a second source of truth, and its
timers don't advance during suspend. One check handles on-time, missed and after-sleep runs.

**D4. Ollama's `think` option is never sent.** Some versions ignore the JSON schema when it is off
([ollama#14645](https://github.com/ollama/ollama/issues/14645)).

**D5. Ideas start from a person and a lens.** LLM ideas are less varied than those of a group of people; ordinary
personas plus step-by-step thinking help ([arXiv 2602.20408](https://arxiv.org/abs/2602.20408)). One small trial here
with llama3.1:8b, nine ideas each way: average similarity fell from 0.75 to 0.64, the closest pair from 0.91 to 0.76.

**D6. Repeat limit of 0.84.** With nomic-embed-text a reworded idea scored 0.86 and a different one 0.54. That is a
small sample, so the limit can be changed in Settings. Without embeddings, words are compared.

**D7. "Verified" means the quote is in the source.** Code checks that at least four words appear in order. It doesn't
prove that the AI read them correctly, and the page says so.

**D8. Code calculates the score.** The AI gives five ratings and fixed weights combine them. Ratings made before
research are marked as general knowledge.

**D9. Deleted ideas are remembered** so they aren't suggested again. Settings can erase that memory.

**D10. `libxcb-cursor` is bundled.** Qt needs it on X11 and Ubuntu doesn't install it by default.

**D11. No OpenAlex.** Without a key, its small daily allowance is shared by everyone on the same network.

**D12. Additions to the PRD:** four kinds of discovery, a "Does it already exist?" search, adding your own ideas,
Markdown export, backup, undo for dismiss, and starting Ollama automatically.

**D13. Two ways to use Claude.** The Claude API provider uses the official SDK. The Claude Code provider runs the
user's own unmodified `claude -p`, which draws on their plan. It is for personal use only: Anthropic doesn't allow apps
to route other people's requests through their plans. Its documentation doesn't discuss a personal app like this one
directly, so check it again before sharing the app.

**D14. Claude Code runs isolated.** No tools, `--safe-mode`, an empty folder, and no `ANTHROPIC_*` or `CLAUDE*`
variables, so an API key in the environment can't be billed by surprise. `--bare` isn't used because it ignores plan
sign-ins.

**D15. Mac support.** The same code runs on both systems; only the data folder, key store, program lookup and packaging
differ. GitHub Actions tests both and tries the built app on a Mac. The app isn't signed by a registered Apple developer,
because that costs money every year, so macOS warns about downloaded copies.

**D16. Built-in browser.** Qt WebEngine (Chromium) shows sources inside the app. It adds about 100 MB to the download, so
it is loaded only when a link is opened and removed when the page is left. Websites are untrusted: only http and https
open, downloads and permission requests are refused, and nothing is stored on disk. Graphics acceleration is off because
its thread runs inside the app's own process and crashed it during testing. Security fixes arrive with new PySide6 versions, so
rebuild and release after Qt WebEngine updates.

**D17. Browser protection on Ubuntu.** Chromium protects the computer with a system call filter and process isolation.
Ubuntu 24.04 blocks the second for unknown apps. The `.deb` installs an AppArmor profile that allows it. An install
without sudo can't do that and has the filter only.

**D18. No application-wide event filters in Python.** One of these crashed the app as soon as a link opened in the
built-in browser (1.1.0, withdrawn), because it also received events for browser objects that were still being built.
Filters go on single widgets. `--check-browser` now opens links in the complete window, and runs in the tests and on the
built apps.

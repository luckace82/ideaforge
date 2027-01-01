# Tasks

M1 foundation, M2 interface, M3 generation, M4 evaluation and saving, M5 schedules, M6 research, M7 tests and packaging:
all done on 2027-01-01.

## Known limits
- The Claude API and OpenRouter are tested against simulated replies only, because no key was available. Claude Code is
  tested for real.
- Without the `.deb`, the built-in browser on Ubuntu has one of its two protection layers (D17).
- The built-in browser can't show PDFs or download files.
- Repeats are compared by meaning only with Ollama, by wording with the other providers.
- DuckDuckGo has no official API. If it blocks automated searches, web results are missing and the app says so.
- An 8B model's ratings are rough and its ideas uneven. Use them to sort, not to decide.
- Tested on X11 only, not in a Wayland session.

## Possible next steps
- A `systemd --user` timer for discovery while the window is closed
- A second web search service as a fallback

# Product requirements, version 1.0

Platform: Ubuntu 24.04 or later. Personal use.

IdeaForge answers five questions: What could I build? Which problems aren't solved properly? Which new technologies
are worth exploring? Does this idea already exist? Is it worth my time?

## Features
- **F1 Discovery:** by category or across industries, daily or weekly, no repeats, save the good ones. 13 built-in
  categories plus custom ones.
- **F2 Schedules:** daily, weekly and custom; latest results shown; no duplicates; manual discovery too.
- **F3 Evaluation:** problem, solution, audience, alternatives, feasibility, novelty, difficulty, impact,
  monetization and technology.
- **F4 Research:** products, repositories, papers and articles; URLs and dates; verified findings kept apart from AI
  hypotheses; evidence against the idea.
- **F5 Vault:** save, edit, delete, tag, categorize, set status, search, filter and write notes.
- **F6 Idea page:** overview, research, evaluation, related ideas, sources and notes.
- **F7 Dashboard:** latest discoveries, saved ideas, next schedule, sectors, recently researched, shortlisted.

## Other requirements
Dark, resizable interface. Works offline for saved ideas. Low memory use and no heavy background work. Clear loading,
success and error states. SQLite. No server or registration. Secure key storage. Modular and tested. Missed schedules
can run at the next launch.

## Not in version 1
Multiple users, cloud sync, mobile apps, code generation, multi-agent orchestration, subscriptions, continuous
background research.

## Acceptance criteria

| # | Criterion | Checked by |
|---|---|---|
| 1 | Installs and launches on Ubuntu | .deb contents run on Ubuntu 24.04 under X11; `install-user.sh` run in a test home |
| 2 | Choose categories | `test_discover_save_dismiss_and_undo` |
| 3 | Generate and save ideas | same test; live run with llama3.1:8b |
| 4 | Structured evaluation | `test_discovery_creates_evaluated_ideas`; live run |
| 5 | Schedule discoveries | `test_jobs_and_scheduler.py`; packaged app caught up on a missed run |
| 6 | Research stores sources | `test_research_separates_fact_from_guess`; live run |
| 7 | Ideas persist after restart | `test_ideas_persist_after_reopening` |
| 8 | Search, filter and manage | `test_vault_search_filter_and_clear` |
| 9 | No cloud backend | default setup uses local AI and SQLite |
| 10 | Automated tests | 111 tests |

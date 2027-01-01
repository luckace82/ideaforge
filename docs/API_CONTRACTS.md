# Interface contracts

For anyone working on the UI or adding a provider. Change these only together with their callers.

## What the UI uses (`AppContext`)
- `start_discovery(mode, category_ids, count)`, `start_evaluation(id)`, `start_research(id)`, `start_search(text)`:
  queue work; return False if the same job is already active.
- `jobs.active()`, `jobs.is_active(key)`, `jobs.cancel(key)`
- `ideas`: create, edit, save, dismiss, undo_dismiss, set_status, set_notes, delete, related, to_markdown,
  add_category, delete_category, set_favorites
- `scheduler`: add, edit, set_enabled, delete, run_now
- `repo`: reading only, plus backup and forget_deleted. Returned objects are detached: changing them saves nothing.
- `apply_settings(Settings)`, `secrets.get/set/delete`

`UserFacingError` carries a message that can be shown as it is.

## Events (`bus.subscribe(name, handler)`)
`ideas_changed` (idea id or None), `categories_changed`, `schedules_changed`, `settings_changed`, `job_updated`
(`JobInfo`: key, title, state, message, result). Handlers run on the emitting thread; UI code uses `BusBridge`.

## New AI provider
Subclass `AIProvider`. Implement `status()`, which must not raise, and `_complete()`, which returns the raw reply and
calls `ctx.check()` while waiting. Optionally implement `embed()` and `close()`. Raise `ProviderUnavailable` when trying
later may help, otherwise `ProviderError`. Then add it to `Settings.ai_provider`, `AppContext._make_provider` and `PROVIDERS`
in the Settings page. Schemas may use only standard JSON Schema keywords; a test checks this.

## New search service
Add a method to `SearchHub` that returns `SearchResult` objects, list it in `search()`, and add a switch to `Settings`
and `SEARCH_SERVICES`.

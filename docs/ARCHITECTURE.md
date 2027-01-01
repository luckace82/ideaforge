# Architecture

    ui/          PySide6 pages. Read through the repository, act through services.
    services/    discovery, evaluation, research, ideas (duplicates, related, export), catalog of starting points
    providers/   AI (Ollama, Claude API, Claude Code, OpenRouter) behind one interface; search services
    scheduler/   decides when a schedule is due
    database/    tables, and the repository: the only code that talks to SQLite
    core/        settings, keyring, event bus, job queue, AI answer shapes
    context.py   builds and connects everything

Dependencies point downwards. Only `ui/` and `main.py` import Qt.

## Background work
`JobRunner` runs one job at a time on one thread, for manual and scheduled work alike. A job has a key such as
`research:12`, and a second job with the same key is refused. Jobs report through the event bus, and `BusBridge`
carries events to the UI thread.

## Discovery
For each batch: pick a category, a person and a lens not used recently, ask for two ideas, drop repeats, store each new
idea at once, and finally evaluate them. Stopping keeps what was found.

## Research
Write queries, ask all services in parallel, rank by similarity, and let the AI label sources and quote from them. Code
checks each quote against the downloaded text. If the AI is down, sources are still collected. If every search
fails, earlier research is kept.

## Schedules
Every 30 seconds one check looks for rows whose `next_run_at` has passed. It moves the time forward first and then
queues the job. An unavailable AI is retried every 30 minutes, up to three times.

"""Exercise the real AI and search services. Uses a throwaway database.

Run: PYTHONPATH=src .venv/bin/python scripts/live_check.py [mode] [count]
"""
import sys
import tempfile
import time
from pathlib import Path

from ideaforge.context import AppContext
from ideaforge.core.jobs import JobContext
from ideaforge.core.schemas import DiscoveryMode

mode = DiscoveryMode(sys.argv[1] if len(sys.argv) > 1 else "build")
count = int(sys.argv[2]) if len(sys.argv) > 2 else 2
start = time.monotonic()
ctx = JobContext(lambda text: print(f"[{time.monotonic() - start:5.1f}s] {text}", flush=True))
with tempfile.TemporaryDirectory() as folder:
    app = AppContext(Path(folder) / "live.db")
    try:
        ids = [c.id for c in app.repo.categories() if c.name in ("Agriculture", "Education", "Cybersecurity")]
        result = app.discovery.discover(ctx, mode, ids, count)
        print("repeats skipped:", result.duplicates, "| warning:", result.warning or "none")
        app.research.research(ctx, result.idea_ids[0])
        for idea_id in result.idea_ids:
            print("\n" + "=" * 80 + "\n" + app.ideas.to_markdown(idea_id))
        print("research:", app.repo.get_idea(result.idea_ids[0]).research)
        print("angles:", app.repo.recent_runs(1)[0].angles)
    finally:
        app.close()
print(f"finished in {time.monotonic() - start:.0f}s")

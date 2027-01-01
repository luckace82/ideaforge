"""Run IdeaForge from source: .venv/bin/python app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from ideaforge.main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

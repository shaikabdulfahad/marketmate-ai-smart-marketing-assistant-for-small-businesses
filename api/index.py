"""Vercel entry point. All logic lives in the marketmate package."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from marketmate.app import create_app  # noqa: E402

app = create_app()

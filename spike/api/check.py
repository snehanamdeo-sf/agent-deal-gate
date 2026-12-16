"""Vercel function: serves /api/check. The code lives in src/stage_spike/web.py; this file only exposes it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stage_spike.web import app  # noqa: E402,F401  (Vercel loads the top-level name `app`)

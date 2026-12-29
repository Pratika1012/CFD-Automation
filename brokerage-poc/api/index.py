"""Vercel entrypoint: wraps the existing Meridian handler for serverless use."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brokerage.server import handler_for  # noqa: E402
from brokerage.storage import initialize  # noqa: E402

# Vercel's filesystem is read-only except /tmp. Data lives there and resets on cold start.
DB_PATH = Path("/tmp/meridian.sqlite3")
initialize(DB_PATH)

handler = handler_for(DB_PATH, ROOT / "static")

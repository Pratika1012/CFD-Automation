import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brokerage.server import handler_for  # noqa: E402
from brokerage.storage import initialize  # noqa: E402

DB_PATH = Path("/tmp/meridian.sqlite3")
STATIC_DIR = ROOT / "static"
initialize(DB_PATH)

_DemoHandler = handler_for(DB_PATH, STATIC_DIR)


class handler(_DemoHandler):
    pass

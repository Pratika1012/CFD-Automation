import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brokerage.server import handler_for  # noqa: E402
from brokerage.storage import initialize  # noqa: E402

DB_PATH = Path("/tmp/meridian.sqlite3")
STATIC_DIR = ROOT / "static"
initialize(DB_PATH)

_DemoHandler = handler_for(DB_PATH, STATIC_DIR)


class handler(_DemoHandler):
    def parse_request(self):
        ok = super().parse_request()
        if ok:
            # Vercel rewrites every request to /api/index?path=<original path>.
            # Restore the original path so the router sees "/", "/api/state", etc.
            parts = urlsplit(self.path)
            if parts.path == "/api/index":
                pairs = parse_qsl(parts.query, keep_blank_values=True)
                original = "/" + next((v for k, v in pairs if k == "path"), "").lstrip("/")
                rest = [(k, v) for k, v in pairs if k != "path"]
                self.path = original + (f"?{urlencode(rest)}" if rest else "")
        return ok

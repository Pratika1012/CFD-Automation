"""Run Meridian, an offline CFD brokerage demonstration."""

from argparse import ArgumentParser
from pathlib import Path

from brokerage.server import serve


def main() -> None:
    project_dir = Path(__file__).resolve().parent
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, help="Local HTTP port (default: 8000)")
    parser.add_argument(
        "--db",
        type=Path,
        default=project_dir / "data" / "meridian.sqlite3",
        help="SQLite database path (default: data/meridian.sqlite3)",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    db_path = args.db.resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        serve("127.0.0.1", args.port, db_path, project_dir / "static")
    except KeyboardInterrupt:
        print("\nMeridian stopped.")
    except OSError as error:
        parser.exit(1, f"Could not start Meridian on port {args.port}: {error}\n")


if __name__ == "__main__":
    main()

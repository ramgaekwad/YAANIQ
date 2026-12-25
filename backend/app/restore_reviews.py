"""Restore a demo SQLite snapshot into a new file, discarding all old evidence."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from .core.clock import system_clock
from .repo.migrations import validate_schema, VERSION
from .repo.reviews import sanitize_restore


def restore(source, destination):
    with (
        closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db,
        closing(sqlite3.connect(":memory:")) as clean,
    ):
        db.backup(clean)
        clean.row_factory = sqlite3.Row
        if clean.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            raise ValueError("Use a current marketplace snapshot")
        validate_schema(clean)
        clean.execute("PRAGMA foreign_keys=ON")
        clean.execute("PRAGMA secure_delete=ON")
        with clean:
            sanitize_restore(clean, system_clock())
        clean.execute("VACUUM")
        validate_schema(clean)
        destination.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(destination)) as target:
            clean.backup(target)
            validate_schema(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    restore(args.source, args.destination)

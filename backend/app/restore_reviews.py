"""Restore a demo SQLite snapshot into a new file, discarding all old evidence."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from .core.clock import system_clock
from .repo.migrations import validate_schema, VERSION, micros
from .repo.moderation import provision, roles
from .repo.reviews import sanitize_restore


def lockdown(db, now):
    """Discard access from before the snapshot. Requeue assignments through policy."""
    db.execute("DELETE FROM sessions")
    db.execute(
        """UPDATE arrival_codes SET invalidated_at=?, invalidation_reason='revoked'
        WHERE consumed_at IS NULL AND invalidated_at IS NULL""",
        (micros(now),),
    )
    users = db.execute(
        """SELECT id,name FROM users WHERE id IN
           (SELECT user_id FROM staff_grants UNION SELECT user_id FROM evidence_grants)
           ORDER BY id"""
    ).fetchall()
    for uid, name in users:
        for role in sorted(roles(db, uid)):
            provision(db, now, name, role, False)


def restore(source, destination, *, reset_access=False, clock=system_clock):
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
            now = clock()
            sanitize_restore(clean, now)
            if reset_access:
                lockdown(clean, now)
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
    parser.add_argument(
        "--reset-access",
        action="store_true",
        help="End sessions, revoke staff grants and invalidate live arrival codes",
    )
    args = parser.parse_args()
    restore(args.source, args.destination, reset_access=args.reset_access)

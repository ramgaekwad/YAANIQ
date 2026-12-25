"""Local provisioning for existing fictional marketplace accounts."""

import argparse
from pathlib import Path

from .core.clock import system_clock
from .repo.market_repo import MarketRepo
from .repo.deliveries import retry_exhausted
from .repo.migrations import VERSION
from .repo.moderation import ROLES, provision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("operation", choices=("grant", "revoke", "retry-alerts"))
    parser.add_argument("name", nargs="?")
    parser.add_argument("role", choices=ROLES, nargs="?")
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("Start the local marketplace to initialize this database first.")
    with MarketRepo(args.database).connect(write=True) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            parser.error("Expected a Phase 4 database.")
        if args.operation == "retry-alerts":
            print(f"Requeued {retry_exhausted(db)} alerts")
            return
        if not args.name or not args.role:
            parser.error("Provide the account name and role")
        try:
            uid = provision(
                db, system_clock(), args.name, args.role, args.operation == "grant"
            )
        except ValueError as exc:
            parser.error(str(exc))
    print(f"Account #{uid} · {args.role} · {args.operation}")


if __name__ == "__main__":
    main()

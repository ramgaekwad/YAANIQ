"""HTTPS-only local marketplace with a fresh disposable database per run."""

import argparse
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory

import uvicorn

from .factory import create_market_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8443)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid local port")
    with TemporaryDirectory(prefix="yaaniq-stage-") as root:
        db = Path(root) / "stage.sqlite3"
        os.environ["YAANIQ_VISIT_KEYS"] = json.dumps({"stage": secrets.token_hex(32)})
        app = create_market_app(db, staging=True)
        print("Fictional rehearsal only. Stopping discards this database.", flush=True)
        print(f"Local staff CLI database: {db}", flush=True)
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
            ssl_certfile=str(args.cert),
            ssl_keyfile=str(args.key),
        )


if __name__ == "__main__":
    main()

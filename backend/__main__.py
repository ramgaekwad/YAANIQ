"""Run a disposable YAANIQ demo on loopback with simulated visits enabled."""

import argparse
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory

import uvicorn

from .app.factory import create_market_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port between 1 and 65535.")
    with TemporaryDirectory(prefix="yaaniq-demo-") as directory:
        os.environ["YAANIQ_VISIT_KEYS"] = json.dumps({"demo": secrets.token_hex(32)})
        app = create_market_app(Path(directory) / "demo.sqlite3")
        app.state.cookie_name = "yaaniq_demo_session"
        print(f"Open http://127.0.0.1:{args.port}/", flush=True)
        print(
            "Fictional data only. Stopping the demo discards its records.", flush=True
        )
        uvicorn.run(
            app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False
        )


if __name__ == "__main__":
    main()

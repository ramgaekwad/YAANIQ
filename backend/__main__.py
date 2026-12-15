"""Local demonstration launcher with a temporary credential."""
import os
import secrets

import uvicorn


if __name__ == "__main__":
    os.environ["VOLTGUARD_MODEL"] = "rebuild"
    token = secrets.token_urlsafe(32)
    os.environ["VOLTGUARD_API_TOKEN"] = token
    print("Open http://127.0.0.1:8000/docs and select Authorize.", flush=True)
    print(f"Temporary local token: {token}", flush=True)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)

# YAANIQ | EV charging marketplace

YAANIQ helps drivers find a charger and reserve time with a host. The local demo uses eight fictional Pune listings. The map is illustrative and cannot provide directions.

**Payment stays between driver and host.** They arrange it independently, for example through their own UPI apps. YAANIQ displays an estimated price and manages the reservation. It does not initiate, collect, verify or refund money. No money changes hands in the demo.

## Start here

| Goal | Read first | Then use |
| --- | --- | --- |
| Understand the driver and host experience | [Product requirements](docs/PRD.md) | [Acceptance criteria](docs/PRD.md#acceptance-criteria) |
| Decide what to build next | [Phase 3 implementation plan](docs/PHASE_3_IMPLEMENTATION_PLAN.md) | [Team responsibilities](docs/TEAM_RESPONSIBILITIES.md) |
| Change the application | [Architecture](docs/SYSTEM_ARCHITECTURE.md) | [API contracts](docs/API_CONTRACTS.md) and [database design](docs/DATABASE_DESIGN.md) |
| Verify a release | [Test plan](docs/TESTING_STRATEGY.md) | [Risk register](docs/RISK_REGISTER.md) |
| Revisit the separate battery project | [ML audit and setup](ml_project/docs/ML_AUDIT.md) | [Battery API example](ml_project/docs/API_CONTRACTS.md) |

## Upgrading to YAANIQ

Keep your existing `market.sqlite3`. Accounts, listings and bookings stay in place. Sign in again after restarting the server because the session cookie is now `yaaniq_session`.

If you configured environment variables, move their values to the following names before restarting. The previous names are no longer read.

| Variable | Purpose |
| --- | --- |
| `YAANIQ_COOKIE_SECURE` | Set to `true` for HTTPS deployments. Leave unset for local HTTP. |

## Run Phase 1 locally

Use Python 3.13 and PowerShell from the repository root. Skip the first two commands if the marketplace environment is ready.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/market-requirements.txt
node --check web/market.js
node --check web/visits.js
.\.venv\Scripts\python.exe -B -m pytest tests/unit tests/integration tests/test_market.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

On macOS or Linux, create the environment with `python3.13 -m venv .venv`, install `backend/market-requirements.txt` (and optionally `backend/dev-requirements.txt` for linting), and use `.venv/bin/python` for subsequent commands:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/market-requirements.txt
node --check web/market.js
node --check web/visits.js
.venv/bin/python -B -m pytest tests/unit tests/integration tests/test_market.py -q -p no:cacheprovider
.venv/bin/python -m uvicorn backend.market:app --host 127.0.0.1 --port 8010
```

Open [Explore](http://127.0.0.1:8010/) or [API docs](http://127.0.0.1:8010/docs). Use fictional accounts and listings only. Stop the server with Ctrl+C.

## Verify the marketplace

Use Node 24 and Python 3.13. Activate the environment first with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. From the repository root run the following commands on either platform.

```sh
python -m pip install -r backend/market-requirements.txt -r backend/dev-requirements.txt
python -m playwright install --only-shell chromium
ruff check backend/app backend/market.py tests/unit tests/integration tests/browser tests/test_market.py
ruff format --check backend/app backend/market.py tests/unit tests/integration tests/browser tests/test_market.py
node --check web/market.js
node --check web/visits.js
python -B -m pytest tests/unit tests/integration tests/test_market.py tests/browser -q -p no:cacheprovider
```

On a fresh Linux runner use `python -m playwright install --with-deps --only-shell chromium`. To use installed Chrome instead, set `YAANIQ_BROWSER_CHANNEL=chrome`. Each browser test starts a loopback server with temporary SQLite storage. No running demo or existing account is needed. The optional [pre-commit configuration](.pre-commit-config.yaml) runs the same static checks when installed with `pre-commit install` and the environment active.

See the [Phase 1 verification report](docs/PHASE_1_COMPLETION_REPORT.md) for local results and the outstanding release decision. The marketplace test suite runs independently of the [paused ML project](ml_project/README.md).

### Optional Phase 3 database assessment

The default server uses SQLite. The [Phase 3 HTTP and browser checks](docs/TESTING_STRATEGY.md#phase-3-http-and-browser-regression) run FastAPI against a disposable PostgreSQL/PostGIS service with generated accounts and listings. They leave the local demo database untouched.

## Try both sides of a booking

1. **Host** — Sign up, open Host space and publish a Type 2 home charger from 07:00 to 22:00 at ₹60/hour. Use a fictional name.
2. **Driver** — Sign out and create a different account, or use a separate browser profile. Find the listing and request tomorrow from 10:00 to 12:00 IST. The estimated price is ₹120.
3. **Host** — Refresh Host space and accept the request. Competing requests for the same time are declined.
4. **Driver** — Refresh My bookings. Confirmed means the slot is reserved. Cancel to release it. No payment action is required.

Seeded homes confirm immediately. Public listings are for discovery only. For host approval, use a home you created with the other account.

## Try a simulated visit

Configure [the local visit key](docs/API_CONTRACTS.md#local-visit-setup) before starting the server. For a disposable database in a macOS or Linux shell, run the following once in the shell that starts Uvicorn.

```sh
export YAANIQ_VISIT_KEYS="$(python3 -c 'import json,secrets; print(json.dumps(dict(local=secrets.token_hex(32))))')"
```

Keep the same key across restarts when reusing a database. Use two signed-in browser profiles and a host-created listing. Seeded homes have no attending host.

1. In **My bookings**, open the confirmed booking near arrival and choose **Get arrival code**. The code appears once and lasts up to five minutes.
2. During the booked interval, refresh **Host space**, choose **Verify arrival**, and enter the six digits. Check the version with the driver first.
3. Choose **Finish visit** from the host account. Both accounts can open **Session summary** and **Visit history** after refreshing.

## Project files

| Path | Responsibility |
| --- | --- |
| [web/](web/) | Browser interface, filters, listing forms and illustrative map |
| [backend/market.py](backend/market.py) and [backend/app/](backend/app/) | Account, listing, schedule, notification, and booking routes, services, and SQLite repository |
| [backend/market-requirements.txt](backend/market-requirements.txt) | Marketplace runtime dependencies without ML packages |
| [backend/dev-requirements.txt](backend/dev-requirements.txt) | Pinned Ruff and Playwright dependencies |
| [tests/](tests/) | Unit, integration, and baseline marketplace tests |
| [docs/](docs/) | Delivery plan and technical references |

Local data persists in the ignored file `market.sqlite3`. Keep the demo on loopback. YAANIQ-201/202 add the internal lifecycle and [automatic SQLite upgrade](docs/DATABASE_DESIGN.md#upgrade-and-recovery). Stop old workers before startup. The [visit API](docs/API_CONTRACTS.md#local-visit-setup) is implemented. Check-in requires a configured key. The [Phase 2 report](docs/PHASE_2_COMPLETION_REPORT.md) covers the browser journey and verification limits. Battery research is paused and has no role in booking or pricing.

## License

[MIT](LICENSE)

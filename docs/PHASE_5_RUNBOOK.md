# Phase 5 local operating guide

**Decision — defer invitations.** The [plan](PHASE_5_IMPLEMENTATION_PLAN.md) and [decision record](PHASE_5_DECISION.md) cover a fictional rehearsal. Keep all activity on one computer. No real chargers, personal information, documents, payments or contact with participants.

## Run the recovery drill

From the repository root with the [marketplace dependencies](../README.md#run-the-marketplace-locally) installed, run the following command.

```sh
.venv/bin/python -B -m backend.app.pilot
```

The [drill](../backend/app/pilot.py) creates its own private temporary directory, visit key and five fictional accounts. It drives the actual API in process with a controlled IST clock. A successful run prints a JSON report with `recovery` set to `passed`, two delivered alerts, five numerator/denominator pairs and `decision` set to `defer`. An unexpected comparison or HTTP response stops the run. Never interpret a successful simulation as an approval.

1. The host publishes one attended Type 2 listing. The driver requests three slots. The host accepts two. Another driver attempts an occupied time and receives a conflict.
2. Both participants see the same completed visit and original estimate. A second code is live when the backup is taken. The host has a pending fictional review.
3. The driver reports a connector discrepancy. Support assigns the case and the reviewer suspends the listing. The outstanding request is declined. Two inbox deliveries remain queued while the worker is stopped.
4. Once clients stop writing, the drill validates a SQLite backup against the complete source dump. It simulates a failed release by removing the hold **only in a disposable candidate copy**. It discards that candidate and recovers the pre-change snapshot to a fresh path.
5. The drill checks booking snapshots, sessions, event history, schedules, holds, inbox rows and queued deliveries. It verifies removal of old access, reopens the recovered database, rejects a stale reservation and drains the inbox twice. The second drain must deliver nothing.

## Try the browser rehearsal

For automated verification, run the [HTTPS browser test](../tests/browser/test_staging.py) with the [test dependencies](TESTING_STRATEGY.md#phase-5-rehearsal). It creates a one-day certificate using OpenSSL, verifies the server with that certificate and uses a disposable Chrome context. The computer's trust settings stay unchanged.

To operate the interactive server, use an existing locally trusted development certificate for the IP address `127.0.0.1` and its matching key. Replace the private paths below. Keep credentials outside the repository.

```sh
.venv/bin/python -B -m backend.app.staging --cert /private/path/local.pem --key /private/path/local-key.pem
```

1. Open [readiness](https://127.0.0.1:8443/readyz). Wait for HTTP 200 and `ready` set to `true`. Stop if the certificate fails validation. Open the [local rehearsal](https://127.0.0.1:8443/) in separate browser profiles.
2. Select **Rehearsal → Test guide** in the header. Use fictional usernames and unique test passwords. Follow the host and driver steps. The server runs on the current IST clock. Use the automated drill for a visit with no waiting.
3. For report handling, follow the [staff walkthrough](../README.md#try-the-phase-4-report-queue). Replace `market.sqlite3` in **every** staff command with the temporary path printed by the staging server. Keep the server running while you use those commands.
4. Choose the walkthrough step and outcome in **Test guide**. Read the generated note to the facilitator. The guide stores nothing and closes with Escape. The facilitator can record aggregate counts by step and result only. Keep codes, accounts and screenshots of private views out of feedback.
5. Stop with Ctrl+C. A normal exit removes the staging directory. Start again for a clean run. After an abrupt process or machine failure, treat any leftover folder as private and keep it offline. Do not reuse it as the next staging database.

## Monitoring and support

The [readiness probe](API_CONTRACTS.md#phase-5-local-https) checks the worker, database version and failed deliveries. During a walkthrough check it before starting, between stages and after a failure. A 503 during initial startup can precede the first worker cycle. A later 503, an increase in server errors or a failed access check calls for investigation. Readiness reports status only. It does not automatically stop traffic.

| Observation | First response | Escalation and restart condition |
| --- | --- | --- |
| Wrong listing or booking outcome | Participant stops that journey and uses Report listing. Facilitator records only the step and outcome. | Support assigns an independent reviewer. Keep a disputed listing held until reviewed and corrected. |
| Unintended disclosure, wrong-account access or conflicting confirmations | Stop the rehearsal immediately. Share no credentials or private payloads. | A investigates access and booking history. B rechecks both participant views. Both must review the failure before resuming. |
| Readiness loss, missed alerts or server errors | Pause new actions. Check the local server and worker. Stop the process if integrity is uncertain. | A checks the database and queue. Requeue exhausted alerts only after resolving the cause. Verify readiness, then check a single delivery and its retry. |
| Possible real incident or urgent support request | End the simulation and involve the designated human lead. The app has no emergency dispatch. | A named lead, actual contact route, fallback and coverage hours are required before invitations. No such service operates here. |

## Recovery of an isolated backup

The interactive server is intentionally disposable. Use the automated recovery drill above to exercise rollback. For a separate, known v7 **fictional** SQLite snapshot, stop writers and preserve the original database and any WAL/SHM files. Follow the [database recovery instructions](DATABASE_DESIGN.md#recover-a-demo-snapshot) with a new destination.

```sh
.venv/bin/python -B -m backend.app.restore_reviews --reset-access /private/path/snapshot.sqlite3 /private/path/recovered.sqlite3
```

The tool clears live evidence and invalidates approvals. The additional flag ends sessions, invalidates live arrival codes and revokes staff roles through the audited workflow. Holds stay active. Staff must be reviewed and provisioned again. Existing account passwords are unchanged. A restored copy is still sensitive.

Compare source and destination offline. Reconcile every post-backup write, especially changed credentials, participant deletions, sessions, holds, listings, active bookings and alert receipts. Check expired and withdrawn data across backup copies. Keep the service stopped if access or visibility differs unexpectedly. A live rollback would also require a compatible application revision, a designated recovery contact, an access-controlled backup store, approved recovery time and data-loss limits, and independent review. This local drill never switches real traffic.

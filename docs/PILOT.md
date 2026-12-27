# Pilot decision and operating guide

**25 December 2026 · Defer real invitations.** The local rehearsal uses fictional Pune listings, an attended Type 2 home and five test accounts. No real site, launch area, participant group or pilot date has been approved.

[Decision and owners](#evidence-and-owners) · [Recovery drill](#run-the-recovery-drill) · [HTTPS walkthrough](#try-the-browser-rehearsal) · [Support](#monitoring-and-support) · [Backup recovery](#recovery-of-an-isolated-backup) · [Risks](#risk-register) · [Metrics](#fictional-baseline)

## Evidence and owners

| Decision | Evidence available | Outstanding review |
| --- | --- | --- |
| Area, site permission and operating scope | Fictional fixture only | No approved site. Name a site lead and obtain qualified site and local operating reviews. |
| Data access and retention | [Staff permissions](API_CONTRACTS.md#people-and-permissions) and [access reset](DATABASE_DESIGN.md#recover-a-demo-snapshot) | Assign a privacy owner. Approve evidence requirements, deletion and retention for primary records, logs and backups. |
| Monitoring and rollback | [HTTPS rehearsal and recovery drill](#run-the-recovery-drill) | Contributor A and rollback contact remain unnamed. Validate the actual environment, secrets, isolation, alerts, recovery objectives and release reversal. |
| Participant support | [Escalation steps](#monitoring-and-support) and in-browser guidance | Contributor B, support lead, backup contact, coverage hours, urgent response and participant contact channel remain unconfirmed. |
| Release review | Local checks against working changes based on `3a9666f` | A and B have not recorded approval. Hosted CI for these changes is unverified. Review [the recorded results](TESTING_STRATEGY.md#verification-history) against the candidate revision. |

### Remaining release checks

- Review OpenFreeMap traffic, privacy, licensing, Pune coverage and outage fallback. Retain synthetic destinations and keep directions to actual homes disabled. Check logs, storage, caches and outbound requests before considering precise locations. The optional entrance trial uses fictional labels only.
- Review the [database constraints](DATABASE_DESIGN.md#trial-schema-v4--booking-and-history-integrity) and rehearse cutover in the target environment. SQLite remains authoritative. If both stores have accepted writes, freeze both and reconcile before rollback.
- Obtain independent reviews of staff access, data retention, host evidence, escalation, keyboard use and participant-facing wording. The demo accepts only predefined selections. Use the [permissions matrix](API_CONTRACTS.md#people-and-permissions) and [T12 evidence](TESTING_STRATEGY.md#moderation-and-review-checks).
- Before reconsidering invitations, record the actual candidate revision and hosted workflow, named reviewers with decisions and dates, approved scope and sites, evidence links, support and rollback contacts, pilot targets, stop criteria and unresolved risks. Keep private details in an authorized record outside the repository. A successful test run cannot grant approval.

Keep all rehearsal activity on one computer. Do not enter real addresses, account details, documents, photos or payment evidence. Stop on unexpected access or booking outcomes and follow the [escalation steps](#monitoring-and-support).

## Run the recovery drill

From the repository root with the [marketplace dependencies](../README.md#run-the-marketplace-locally) installed, run the following command.

```sh
.venv/bin/python -B -m backend.app.pilot
```

The [drill](../backend/app/pilot.py) creates its own private temporary directory, visit key and five fictional accounts. It drives the actual API in process with a controlled IST clock. A successful run prints a JSON report with `recovery` set to `passed`, two delivered alerts, five numerator/denominator pairs and `decision` set to `defer`. An unexpected comparison or HTTP response stops the run. Never interpret a successful simulation as an approval.

1. The host publishes one attended Type 2 listing with a sample photo. The drill checks that the photo is available and compares the saved image bytes after recovery. The driver requests three slots. The host accepts two. Another driver attempts an occupied time and receives a conflict.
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
3. For report handling, follow the [staff walkthrough](DEMO_GUIDE.md#try-the-phase-4-report-queue). Replace `market.sqlite3` in **every** staff command with the temporary path printed by the staging server. Keep the server running while you use those commands.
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

The interactive server is intentionally disposable. Use the automated recovery drill above to exercise rollback. For a separate, known v8 **fictional** SQLite snapshot, stop writers and preserve the original database and any WAL/SHM files. Follow the [database recovery instructions](DATABASE_DESIGN.md#recover-a-demo-snapshot) with a new destination.

```sh
.venv/bin/python -B -m backend.app.restore_reviews --reset-access /private/path/snapshot.sqlite3 /private/path/recovered.sqlite3
```

The tool clears live evidence and invalidates approvals. The additional flag ends sessions, invalidates live arrival codes and revokes staff roles through the audited workflow. Holds stay active. Staff must be reviewed and provisioned again. Existing account passwords are unchanged. A restored copy is still sensitive.

Compare source and destination offline. Reconcile every post-backup write, especially changed credentials, participant deletions, sessions, holds, listings, active bookings and alert receipts. Check expired and withdrawn data across backup copies. Keep the service stopped if access or visibility differs unexpectedly. A live rollback would also require a compatible application revision, a designated recovery contact, an access-controlled backup store, approved recovery time and data-loss limits, and independent review. This local drill never switches real traffic.

## Risk register

A owns backend and data. B owns the participant experience. These [proposed roles](PRD.md#verification-and-ownership) still need named owners. A successful rehearsal alone cannot close a release risk.

| ID | Phase | Priority | Failure | Owner | Control and evidence |
| --- | --- | --- | --- | --- | --- |
| K01 | 1 | High | Two drivers receive the same time | A | Serialize booking writes and recheck conflicts. Keep T04 in regression tests. |
| K02 | 1 | High | A driver sees another person's reservations | A | Restrict participant queries and mutations. Verify T01 and T03. |
| K03 | All | High | A quote or confirmation is mistaken for proof of payment | Both | Explain direct payment before booking. Avoid paid badges, platform guarantees and transfer evidence. Verify T05. |
| K04 | 2 | High | Expired request accepted or arrival code reused | A | Enforce server deadlines, attempt limits and one-time redemption. Verify T06 and T07. |
| K05 | 2 | High | Duplicate visits or misleading energy figures | Both | Enforce one session per reservation. Leave unmeasured energy blank. Verify T08. |
| K06 | 3 | High | Stale or inaccurate map strands a driver | B | Distinguish fixtures, stale availability and verified locations. Retain a list fallback. Verify T09. |
| K07 | 3 | High | Home address exposed through pins, free text or logs | Both | Review titles, limit disclosure and inspect payloads. Verify T10. |
| K08 | 3 | High | Migration loses quotes or splits a shared calendar | A | Rehearse migration and rollback. Verify T11. |
| K09 | 4 | High | Fake listings or unauthorized moderation | Both | Review hosts and sites, restrict roles and audit actions. Verify T12. |
| K10 | 5 | High | Pilot site, privacy or operating requirements unresolved | Both | Obtain qualified site and local operating reviews and document retention rules before real use. Verify T13. |
| K11 | All | Medium | Two-person team takes on too much | Both | Prioritize the phase exit. Keep ML, hardware and native apps separate. |

## Direct-payment support boundary

YAANIQ can investigate a booking error, misleading listing or reported misconduct. Drivers and hosts handle money directly, for example via their own UPI apps. The platform cannot verify or reverse those transfers. Do not ask participants to upload financial evidence. A cancellation only releases the reservation. Review product wording with the pilot team before real use.

## Fictional baseline

The [repeatable scenario](../backend/app/pilot.py) runs from 09:00 to 11:45 IST on 25 December 2026, including the end-of-window moderation action. It uses five test accounts and one host-created station. These numbers describe scripted test coverage. Pilot targets and the real measurement window still require agreement.

| Measure | Numerator | Denominator | Observed |
| --- | --- | --- | --- |
| Request to confirmation | 2 requests ever confirmed | 3 created requests | 66.7% |
| Completed cross-account walkthroughs | 1 completed visit with matching summaries | 1 attempted walkthrough | 100% |
| Rejected slot conflicts | 1 occupied-slot rejection | 4 reservation submissions before backup | 25% |
| Confirmation to check-in | 1 visit started | 2 confirmed reservations | 50% |
| Reserved hours per active host | 2 scheduled hours on confirmed bookings | 1 host with a confirmation | 2 hours |

The second confirmed visit begins after the observation window. Its live code exercises recovery. The conflict denominator excludes the later restoration check. A suspension declined the remaining request. No driver abandoned a visit in this scenario.

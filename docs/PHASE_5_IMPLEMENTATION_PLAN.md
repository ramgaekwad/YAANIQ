# Phase 5 implementation plan — Controlled pilot readiness

[R12](PRD.md#acceptance-criteria) · [T13](TESTING_STRATEGY.md) · [K10](RISK_REGISTER.md#pilot-decision) · [Phase 4 handoff](PHASE_4_COMPLETION_REPORT.md#release-decisions)

**Decision to test** — Can the team detect a failure, stop traffic, recover consistent records and explain who can restart the service? The current decision is **defer real invitations**. All exercises use fictional accounts, listings and visits.

## Scope and trade-offs

| Approach | Benefit | Limitation |
| --- | --- | --- |
| Review the runbook alone | Quick way to identify missing owners | Cannot show that recovery works |
| Run an isolated HTTPS rehearsal locally | Exercises the app, browser, failure handling and rollback using existing tools | Cannot certify a site or a deployed environment |
| Invite drivers to a hosted pilot | Would produce real operating metrics | Requires approved sites, privacy and support coverage, deployment review and joint sign-off |

Start with the local rehearsal. Use Pune as a fictional scenario and an attended Type 2 home listing for the walkthrough. Keep the normal SQLite demo and PostGIS trial separate. Do not collect real addresses, photos, identity records, payment evidence or emergency reports. No paid services, public deployment or invitations.

## Implementation order

| Ticket | Owner | Deliverable and acceptance check |
| --- | --- | --- |
| YAANIQ-501 | A + B | Record scope, owners, evidence, stop conditions and decision. Missing approvals keep the decision at defer. |
| YAANIQ-502 | A | Add an opt-in HTTPS loopback server with a disposable database, separate session cookie, restricted hosts, origin checks and reduced logging. Confirm ordinary demo behavior stays intact. |
| YAANIQ-503 | A | Check database and worker readiness. Monitor failures without recording request paths, bodies, cookies, coordinates or account details. Rehearse loss of readiness. |
| YAANIQ-504 | B | Give participants a browser guide covering fictional visits, reporting, support limits and feedback. Check narrow and desktop layouts and keyboard access. |
| YAANIQ-505 | A + B | Exercise a booking and visit across accounts, reject a competing slot and escalate a report. Measure the five PRD outcomes over a stated window with explicit denominators. |
| YAANIQ-506 | A | Back up a populated v7 database, simulate a failed change in isolation and restore a fresh copy. Compare records, clear private evidence and access, preserve holds, and prove a stale reservation stays blocked. |
| YAANIQ-507 | A + B | Run T13 and regression checks. Record observed results, missing external evidence, outstanding risks and a dated go or defer decision. |

A covers backend and operations. B covers participant experience and review. [These roles](TEAM_RESPONSIBILITIES.md) have no named assignees yet. Role labels cannot substitute for approval.

## T13 acceptance checks

- **Isolation** — Generate disposable data independently of the working demo. Exercise HTTPS, separate sessions, cross-origin denial, a failing readiness probe and aggregate errors. No deployment credentials belong in the repository.
- **Participant journey** — Use separate host, driver and staff sessions. Confirm the intended owner can respond to the report and that a hold blocks new bookings. Capture structured feedback during a walkthrough without personal details.
- **Recovery** — Quiesce writers, validate a backup, introduce a controlled divergence, restore to a new path and reopen with the marketplace. Compare booking snapshots, history, inbox, pending deliveries and holds. Require new sessions, grants and evidence after recovery. Keep the source intact. Stop if any unexpected difference remains.
- **Decision** — Compare the evidence with the [pilot checklist](RISK_REGISTER.md#pilot-decision). Record baseline figures separately from pilot targets. Document missing evidence, named owners and review decisions. Confirm hosted CI for the candidate before any shared release.

## Dependencies outside the rehearsal

Site and operating reviews, deployment and map-provider approval, real retention rules, urgent handling and backup access need qualified owners. The [Phase 3 reviews](PHASE_3_COMPLETION_REPORT.md#remaining-release-work) and [Phase 4 decisions](PHASE_4_COMPLETION_REPORT.md#release-decisions) remain open. Production migration, public traffic, real charger control, money handling and emergency dispatch remain out of scope.

## Local deliverables

Follow the [operating guide](PHASE_5_RUNBOOK.md) to run the [recovery drill](../backend/app/pilot.py) or [local HTTPS server](../backend/app/staging.py). The [decision record](PHASE_5_DECISION.md) separates observed outcomes from unresolved reviews.

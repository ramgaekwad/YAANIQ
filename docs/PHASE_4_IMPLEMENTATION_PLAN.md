# Phase 4 implementation plan — Trust and operations

**Implemented locally · 25 December 2026 · R11 · T12 · K09**

[Requirements](PRD.md#acceptance-criteria) · [Testing strategy](TESTING_STRATEGY.md) · [Risk register](RISK_REGISTER.md) · [Team responsibilities](TEAM_RESPONSIBILITIES.md) · [Phase 3 release work](PHASE_3_COMPLETION_REPORT.md#remaining-release-work)

**Current local demo.** A driver reports a charger with the wrong connector. Support checks the report. A reviewer suspends the listing. It disappears from Explore, a stale booking attempt fails and the host sees what to correct. The reviewer can later restore the corrected listing. Both participants can follow the outcome without seeing private case details.

## Implementation status

| Ticket | Local implementation | Verification |
| --- | --- | --- |
| YAANIQ-401 | [Report contract](API_CONTRACTS.md#phase-4-report-contract--yaaniq-401) and [fixtures](phase4_examples.json) | [Projection and transition tests](../tests/unit/test_phase4_contract.py) |
| YAANIQ-402 | [Report schema](DATABASE_DESIGN.md#phase-4-report-storage), scoped staff grants and append-only history | [Migration, concurrency and access tests](../tests/integration/test_moderation.py) |
| YAANIQ-403 | Drivers can report listings and see receipts. Visit reports enter the same queue. | [Visit event and alert checks](../tests/integration/test_visits.py) |
| YAANIQ-404 | Support can assign a report. The assigned reviewer can inspect its history and dismiss it. | [Three-profile browser journey](../tests/browser/test_reports.py) and [local walkthrough](../README.md#try-the-phase-4-report-queue) |
| YAANIQ-405 | [Listing holds](../backend/app/repo/holds.py), pending declines, owner corrections and reviewer restoration. Owner pauses and other holds stay independent. | [Stale writes, races and rollback](../tests/integration/test_moderation.py) and [four-account walkthrough](../tests/browser/test_reports.py) |
| YAANIQ-406 | [Local inbox worker](../backend/app/repo/deliveries.py) with retry limits, ordered delivery per case and account, and manual recovery. | [Retry, duplicate and read-all tests](../tests/integration/test_moderation.py) and [import rehearsal](../tests/postgis/rehearse.py) |
| YAANIQ-407 | [Fictional listing review](../README.md#try-a-fictional-listing-review), assigned access, expiry, withdrawal and label invalidation. | [Lifecycle and restore tests](../tests/integration/test_reviews.py) and [browser review](../tests/browser/test_listing_review.py) |
| YAANIQ-408 | Local regression, recovery and load checks. Hosted checks and joint sign-off remain open. | [Completion report](PHASE_4_COMPLETION_REPORT.md) |

### Local verification through YAANIQ-408

See the [Phase 4 verification record](PHASE_4_COMPLETION_REPORT.md) for T12 coverage, regression results, discovery timings and recovery procedures. The current SQLite schema is v7. All verification uses isolated databases and fictional accounts.

The sections below preserve the proposed workflows. The [implemented report contract](API_CONTRACTS.md#holds-and-corrections--yaaniq-405-and-yaaniq-406) tracks corrections against a hold after suspension. The proposed separate **Awaiting host** report state remains outside the demo. Evidence reviewers can request changes directly on a listing review. Policy choices, both contributor decisions, hosted checks and pilot approval remain open.

## Brainstorming and recommendation

| Where to start | What we learn | Trade-off |
| --- | --- | --- |
| Require evidence before every listing goes live | Whether hosts can complete a review | Blocks publishing and needs a policy for existing listings and unattended demo stations. |
| Start with one report and a decision | Whether the right person can act, the booking rules hold and participants understand the result | Unreviewed listings remain visible during the demo. |
| Build a general administration dashboard | Which queues, filters and metrics help staff | Adds broad access before the team knows what a reviewer needs. |

**Recommendation.** Start with the report. Reuse the same permissions, decision history and inbox for host evidence review. Keep the first staff interface to a queue and one case detail screen. Add a review label only after testing changes, expiry and deletion.

Three decisions shape the prototype. These are working defaults for feedback.

| Decision | Proposed default | What would change it |
| --- | --- | --- |
| Who can report a listing? | A signed-in driver with a booking for that listing, including a past visit. Link the booking on the server. | Add reports from other visitors only after defining abuse handling and limits. |
| What does review mean? | “Demo listing reviewed” applies to one revision of one listing and its host’s fictional evidence. It makes no claim about identity, safety or charger availability. | A real verification policy must define acceptable evidence and who may assess it before any pilot. |
| What does suspension do? | Block new reservations and decline pending requests. Preserve confirmed and active visits for the non-emergency demo. | Cases involving immediate danger need a separate escalation and participant contact procedure before real use. |

## Build on the current marketplace

- Preserve the [visit report contract](API_CONTRACTS.md#phase-2-visit-contract). A confirmed driver can report an absent host and either participant can report an active interruption. Keep the existing response, history and participant alert. Link one case to the original report event. A report alone never changes a booking.
- Keep SQLite as the default and run parity tests against the optional PostgreSQL/PostGIS trial. Phase 3 still needs [release reviews](PHASE_3_COMPLETION_REPORT.md#remaining-release-work). Local work can proceed with fixtures.
- Reuse the existing session, browser app, polling and Alerts inbox. No paid services, external messages or new map providers. Keep real documents, selfies, precise addresses, payment evidence, charger controls and pilot deployment out of this phase.

## People and permissions

Host and driver remain activities of one account. Grant additional staff permissions through a trusted local provisioning command. Record grants and revocations. Registration, profile edits and the seeded system host cannot grant access.

| Person | Can see and do | Boundary to test |
| --- | --- | --- |
| Reporter | Submit an eligible report and see their own reference, status and public outcome | No evidence, internal notes or other reports |
| Listing owner | Submit fictional evidence, see their listing status and correction request, resubmit | Cannot see reporter identity through the case, clear a hold or approve a revision |
| Support | Triage a queue with case ID, category, age, listing reference and status. Escalate to a reviewer | No evidence, grant management, suspension or direct booking edits |
| Reviewer | Inspect assigned cases, request changes, dismiss, suspend or restore with a reason | No own listing or participant case. Separate permission required to inspect evidence |
| Evidence reviewer | Read assigned evidence and record a review outcome | No unrestricted file browsing or automatic permission to suspend |

Check the current grant, assignment and relationship on **every** request, including retries. Exclude conflicted staff from case queues and actions. If nobody eligible is available, leave the case awaiting assignment. Credentials, arrival codes and private entrance data stay outside all staff responses. Clear private views on logout, expiry or permission loss.

## Proposed workflows

### Reports and listing controls

1. In **My bookings**, choose **Report listing** and a category such as wrong connector, inaccurate hours or misleading listing. Show the affected listing and booking before submission. Keep existing in-visit actions separate. Use categories only for the first demo.
2. Create an **Open** case with a reference. Reuse it on identical retries and prevent a second open report for the same reporter, booking and category. Show the reporter a receipt and a status link.
3. **Operations** shows oldest open cases first. Support moves a case to **In review** and assigns an eligible reviewer. The reviewer can dismiss with a reason, request changes or suspend. A correction request enters **Awaiting host**. Resubmission returns it to **In review**.
4. Dismissal or suspension closes the report with an outcome. A suspension creates a separate listing hold. The host can submit corrections for a linked review. Only an explicit reviewer decision can lift the hold. A closed report remains in history.
5. Show safe, audience-specific outcomes in **Alerts**, **My bookings** and **Host space**. Record the action, actor, time, reason code, prior and resulting state, case ID and listing revision in append-only history. Do not include evidence content.

| Listing change | Required behavior |
| --- | --- |
| Report received | Keep visibility and bookings unchanged until a decision. |
| Reviewer suspends | In one transaction set the hold, decline all Requested bookings across units, record decisions and queue alerts. Preserve Confirmed and Active bookings, estimates and participant history. |
| Held listing | Exclude from public market data, discovery, busy slots, pins and direct booking links. Reject new requests, instant bookings and acceptance from stale tabs. Keep the owner’s correction screen and authorized booking views accessible. |
| Host pauses, edits or resumes | Keep owner controls independent of the hold. Edits cannot release it. Preserve live booking restrictions on equipment changes. If a visit blocks correction, explain why and keep the hold until correction and review. |
| Reviewer restores | Release only the reviewed hold. Check other holds, owner pause and archive state before showing the listing. Never resurrect declined requests. |

Serialize suspension with reservation and acceptance using the same station and unit lock order. An acceptance committed first becomes Confirmed and follows the preservation rule. A suspension committed first leaves no pending request to accept. A stale reviewer must reload before acting on a changed case or listing.

### Host evidence and deletion

- In **Host space** let the owner select a synthetic permission record and a fictional connector checklist from fixtures. Do not offer free-form uploads. Show **Unreviewed → Submitted → In review → Reviewed** or **Changes requested** with a reason and resubmission action.
- Bind the review to the host and listing revision. A change to host, site or charging equipment invalidates the label and requires review again. Keep existing listings unreviewed on migration. Approval alone cannot release a suspension.
- Store evidence separately from decisions. Audit access and deletion using opaque references. Exclude contents from public responses, logs, alerts, analytics and browser storage. Serve restricted responses with `Cache-Control: no-store`.
- For tests, use a configurable short lifetime and an injected clock. Test owner withdrawal, expiry and repeat deletion. Remove the evidence payload, end pending review, clear any dependent label and preserve minimal decision history. Clear all evidence before serving a restored backup. Decide real retention periods, backup expiry and escalation ownership before collecting real data.

## Contracts and storage

See [report commands](API_CONTRACTS.md#phase-4-report-contract--yaaniq-401) and [storage guarantees](DATABASE_DESIGN.md#phase-4-report-storage). See the [review contract](API_CONTRACTS.md#fictional-host-evidence--yaaniq-407) for assignment and decision rules.

| Surface | Contract |
| --- | --- |
| Participant | `POST /api/bookings/{key}/listing-reports` accepts a category. `GET /api/reports/{id}` returns only the reporter’s receipt and public outcome. Keep `POST /api/bookings/{key}/report` unchanged for visits. |
| Host correction | `POST /api/stations/{station}/holds/{id}/corrections` submits the saved listing revision and the current case version. |
| Host evidence | `POST /api/stations/{id}/reviews` submits fixture references and revision. `GET /api/stations/{id}/reviews` gives owner-safe status. `DELETE /api/reviews/{id}/evidence` withdraws the evidence. |
| Staff | `GET /api/operations/cases` and `GET /api/operations/cases/{id}` return scoped results. `POST /api/operations/cases/{id}/actions` takes an action, reason and expected version. Use a separate, audited evidence read endpoint. |
| Errors and retry | Follow existing origin and session checks. Use a UUID `Idempotency-Key` per write intent. Return 401 for missing sessions, 403 for missing capabilities, 404 for out-of-scope records, 409 for stale or conflicting writes and 422 for invalid input. |

- [Schema v6](../backend/app/repo/0006_cases.sql) adds listing revisions, holds and moderation deliveries to the v5 reporting tables. Legacy visit reports enter the queue once without resending participant alerts. [Schema v7](../backend/app/repo/0007_reviews.sql) separates temporary evidence from decisions and audit events.
- [SQLite migrations](../backend/app/repo/migrations.py) and the [trial importer](../backend/app/repo/postgres/import_v4.py) support v4 through v7 sources. Test populated v5 and v6 upgrades, then transfer a v7 snapshot with an active hold and queued alerts. Separately verify that import discards evidence and invalidates live reviews. Keep the source unchanged during trial import.
- **Delivery.** Save each decision and pending delivery in the same transaction. The report worker writes to the existing inbox and retries with bounded backoff. Evidence decisions use a single transaction with the local owner alert. Deduplicate by moderation event, recipient and channel. Keep booking event links separate. Test unread counts, read-all, worker restart and manual retry after exhaustion.
- **Browser.** Extend [market.js](../web/market.js) and [visits.js](../web/visits.js) and isolate staff views in a new `web/operations.js`. Support keyboard navigation, clear focus, loading, empty, offline, denied and stale states. Refresh after decisions and reconnect. Disable actions while state is uncertain.

## Implementation order

Owners follow the [two-contributor split](TEAM_RESPONSIBILITIES.md). A covers backend and data. B covers interface and browser tests. Both review each checkpoint.

| Ticket | Depends on | Work and acceptance check | Owner |
| --- | --- | --- | --- |
| YAANIQ-401 | R11 | Agree on policy and API examples. Walk the wrong-connector scenario through all four accounts and record denied actions. | A + B |
| YAANIQ-402 | 401 | Migrate both stores, provision scoped staff grants and enforce immutable history. Prove revocation takes effect on the next request and ordinary accounts retain their existing journeys. | A |
| YAANIQ-403 | 402 | Add listing reports and link visit events to cases. Deliver participant form, receipt and status. Retry a lost response and verify a single case. | A + B |
| YAANIQ-404 | 403 | Build the scoped queue, assignment and decision history. Demonstrate dismissal, conflicts of interest and a stale decision rejected across two tabs. | A + B |
| YAANIQ-405 | 404 | Implement suspension, correction and restoration across both stores and discovery surfaces. Race suspension against reservation and acceptance. | A + B |
| YAANIQ-406 | 405 | Deliver queued outcomes through Alerts. Stop the worker during a decision and restart it. Each recipient sees exactly one relevant alert per event. | A + B |
| YAANIQ-407 | 405, 406 | Build host review and restricted evidence access. Exercise changes requested, resubmission, approval, invalidation, withdrawal and expiry. Verify that approval leaves holds intact. | A + B |
| YAANIQ-408 | 405–407 | Run T12, regression and recovery checks. Record results, unresolved risks and both review decisions in a Phase 4 completion report. | A + B |

### YAANIQ-401 reference scenario

1. Create `docs/phase4_examples.json` with a fictional host, driver, support worker and reviewer, plus an unrelated account for denial tests. Include one listing with a confirmed booking and a separate pending request. Advance the demo clock past the preserved visit before correcting the connector.
2. Write the request, response and visible fields for each step in the first demo. Include lost-response retry, a stale booking attempt, unauthorized evidence access and restoration while the owner has paused the listing.
3. Add contract tests that read the fixtures and verify role-specific fields, allowed transitions, version conflicts and expected booking outcomes. Sketch the report dialog, case view and host correction panel against these examples.
4. Review the proposed defaults together and record the decisions in the contract before starting the migration.

## T12 acceptance and release checks

| Check | Evidence required |
| --- | --- |
| T12.1 Access | Anonymous, unrelated, revoked, conflicted and unassigned accounts cannot read or change restricted cases. Support cannot inspect evidence. Test direct API calls and browser navigation. |
| T12.2 Report lifecycle | Trace one report from receipt to resolution in separate browser profiles. Repeat both visit report kinds. Verify one case per source, unchanged booking state on report and no second participant alert. |
| T12.3 Moderation | Prove stale tabs, concurrent writes, multiple holds, owner resume and archive cannot bypass a decision. Compare cards, pins, market payloads and booking writes on SQLite and PostgreSQL. |
| T12.4 Audit and delivery | Reject audit edits and deletes. Inject a failed transaction and a worker crash after inbox insertion. Verify no partial decision, no lost outcome and no duplicate delivery. |
| T12.5 Evidence | Review, reject, resubmit and approve a fixture. Change the connector, withdraw evidence, advance the clock and restore a backup. Verify labels and access are revoked and deleted content stays unavailable. |
| T12.6 Regression | Run [T01–T11 and browser checks](TESTING_STRATEGY.md), compare discovery timings with the [Phase 3 baseline](PHASE_3_COMPLETION_REPORT.md#full-discovery-request-timings) and record CI status for the revision actually tested. |

**Rollback rehearsal.** Back up before migration and verify the restored copy in isolation. If v7 has accepted writes, freeze writes and reconcile decisions, holds, deletions and undelivered alerts before any rollback. Keep held listings blocked if staff screens or the worker are disabled. Keep older snapshots offline until their listing visibility is reconciled.

**Exit.** Record test results, reviewer decisions and remaining limitations. A successful local exercise demonstrates R11 using fictional data. The [Phase 5 pilot decision](PRD.md#7-roadmap-and-release-acceptance) still requires an agreed evidence policy, staff escalation process and deployment review.

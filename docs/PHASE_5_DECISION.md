# Phase 5 pilot decision

**25 December 2026 · DEFER real invitations** · [R12](PRD.md#acceptance-criteria) · [T13](PHASE_5_IMPLEMENTATION_PLAN.md#t13-acceptance-checks) · [K10](RISK_REGISTER.md#pilot-decision)

The local rehearsal uses fictional Pune inventory and an attended home Type 2 scenario. No actual address, site, city rollout, segment, participant cohort or real pilot dates have been approved. No real pilot metrics have been collected.

## Evidence and owners

| Decision | Evidence available | Outstanding review |
| --- | --- | --- |
| Area, site permission and operating scope | Fictional fixture only | No approved site. Name a site lead and obtain qualified site and local operating reviews. |
| Data access and retention | [Scoped staff access and review cleanup](PHASE_4_COMPLETION_REPORT.md) and [access reset](DATABASE_DESIGN.md#recover-a-demo-snapshot) | Assign a privacy owner. Approve evidence requirements, deletion and retention for primary records, logs and backups. |
| Monitoring and rollback | [HTTPS rehearsal and recovery drill](PHASE_5_RUNBOOK.md) | Contributor A and rollback contact remain unnamed. Validate the actual environment, secrets, isolation, alerts, recovery objectives and release reversal. |
| Participant support | [Escalation steps](PHASE_5_RUNBOOK.md#monitoring-and-support) and in-browser guidance | Contributor B, support lead, backup contact, coverage hours, urgent response and participant contact channel remain unconfirmed. |
| Release review | Local checks against working changes based on `3a9666f` | A and B have not recorded approval. Hosted CI for these changes is unverified. [Phase 3 release work](PHASE_3_COMPLETION_REPORT.md#remaining-release-work) and [Phase 4 approvals](PHASE_4_COMPLETION_REPORT.md#release-decisions) remain open. |

Stop for any unauthorized disclosure, conflicting confirmation, loss of a hold, unresolved failed delivery or loss of readiness. Use the [runbook](PHASE_5_RUNBOOK.md). Keep invitations deferred while critical evidence is missing.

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

## Verification record

The [drill](PHASE_5_RUNBOOK.md#run-the-recovery-drill) compared the original backup, rejected the candidate missing its hold, reopened a sanitized copy and delivered two pending alerts once. The staging command served a verified local HTTPS connection, omitted request paths and the test query from its captured output, and removed its temporary directory on normal shutdown.

Local verification used Python 3.14, Chrome, SQLite and the disposable PostGIS service. These runs overlap.

| Check | Observed result |
| --- | --- |
| Full default suite | 146 passed. The PostgreSQL-only unit editor was skipped. |
| Latest unit and integration rerun | 95 passed, including an additional [five-account staging exercise](../tests/integration/test_pilot.py) and a check for exhausted alert delivery. |
| PostGIS migration, API, moderation, review and browser run | 89 passed. The unit editor ran here. The dedicated HTTPS test uses its own disposable SQLite server in both browser configurations. |
| [HTTPS browser test](../tests/browser/test_staging.py) | Passed at 360 and 1280 pixels after adding explicit feedback labels. Checked keyboard use, focus return, registration, cookie attributes and local-only requests. |
| Static checks | Ruff lint and formatting, browser JavaScript syntax, documentation links and whitespace passed. |

The test client emitted a Starlette warning about its HTTPX dependency. The readiness failure and recovery checks use injected faults. No external alert provider, live traffic switch, remote backup or hosted deployment was exercised.

## Next decision

Before reconsidering invitations, record the actual candidate revision and hosted workflow, named reviewers with decisions and dates, approved scope and sites, evidence links, support and rollback contacts, pilot targets, stop criteria and unresolved risks. Keep private details in an authorized record outside the repository. A successful test run cannot grant approval.

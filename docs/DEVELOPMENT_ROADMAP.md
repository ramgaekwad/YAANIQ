# Development roadmap

[Overview](../README.md) · [Requirements](SOFTWARE_REQUIREMENTS.md) · [Owners](TEAM_RESPONSIBILITIES.md) · [Test evidence](TESTING_STRATEGY.md)

This is the phase order for both contributors. Phase 1 is the existing local demo. Phase 2 is in progress. Phases 3 to 5 are proposed. The old battery-first schedule is retired. Set dates after agreeing on weekly availability.

**Across all phases** drivers and hosts handle payment independently outside YAANIQ. The application can show a price estimate. No gateway, payment verification, commission, refund workflow or payment receipt is planned.

## Phase 1 — Local discovery and reservations

**Implemented locally.** The [marketplace walkthrough](../README.md#try-both-sides-of-a-booking) covers accounts, eight Pune fixtures, map and list filters, publishing, pause/resume, requests, approval and cancellation.

**Exit check** — Review the [Phase 1 completion report](PHASE_1_COMPLETION_REPORT.md) and confirm a clean marketplace CI run. Three independent browser profiles cover conflicting requests. API tests cover adjacency and concurrent approvals.

## Phase 2 — Booking expiry and simulated visits

**In progress.** See the [ticket review](PHASE_2_IMPLEMENTATION_PLAN.md#phase-2-status) for current gaps. On-access expiry already protects Phase 1 bookings. Deliver one complete visit without any payment dependency. Work in this order.

| Ticket | Owner | Depends on | Result to demonstrate |
| --- | --- | --- | --- |
| YAANIQ-201 | Both | Phase 1 walkthrough | Agree on allowed transitions, time limits and event names in the [requirements](SOFTWARE_REQUIREMENTS.md). |
| YAANIQ-202 | A | YAANIQ-201 | Expire outstanding requests and unused reservations. Reject late actions using server time. |
| YAANIQ-203 | B | YAANIQ-201 | Show expired, active and completed states using fixtures. Include the direct-payment notice and summary wording. |
| YAANIQ-204 | A | YAANIQ-202 | Add single-use check-in and retry-safe completion. Persist actual start and end times. |
| YAANIQ-205 | Both | YAANIQ-203, YAANIQ-204 | Connect the screens and run T05–T08 with separate accounts. |

**Exit check** — Participants see the same booking ID, times and estimate. Repeating checkout creates one summary. No money is requested or tracked.

## Phase 3 — Real maps and compatibility

Choose a pilot area and check map and station data coverage, attribution and usage terms. Migrate the demo schema to PostgreSQL and PostGIS using a rehearsed migration. Add charging units, connectors, schedule exceptions and optional vehicle profiles. Implement radius search, approximate private locations and verified routing for eligible bookings.

**Exit check** — T09–T11 pass on the new database. An incompatible unit is excluded. Public results protect home addresses and a provider outage still leaves a usable list.

## Phase 4 — Trust and operations

Add host and site review, reports, participant reviews after completion, notification retries, administrative audit records and support for listing or booking issues. Define account recovery, data deletion and access controls. Keep financial disputes outside platform operations.

**Exit check** — T12 passes. Reviewers can suspend a listing, trace why it changed and handle a report without requesting financial evidence.

## Phase 5 — Controlled pilot

Choose a small set of reviewed sites. Verify deployment configuration, monitoring, backup restoration, rollback, privacy and local operating requirements with appropriate reviewers. Set pilot success criteria and stop conditions before inviting participants.

**Exit check** — T13 passes and both owners record a go or defer decision in the [risk register](RISK_REGISTER.md). No public rollout follows automatically.

## Separate future decisions

Hardware integration, predictive recommendations, battery research and a native mobile app need their own scope and evidence. They are not dependencies of Phases 1–5.

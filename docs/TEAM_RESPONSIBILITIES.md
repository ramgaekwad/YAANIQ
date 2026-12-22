# Team responsibilities

[Roadmap](PRD.md#7-roadmap-and-release-acceptance) · [Requirements](PRD.md#acceptance-criteria) · [Test plan](TESTING_STRATEGY.md)

A and B are proposed roles for two contributors. Choose names and weekly capacity together. Each contributor reviews the other's changes.

| Phase | A — backend and data | B — interface and user flows | Joint checkpoint |
| --- | --- | --- | --- |
| 1 · Local demo | Reproduce reservations and conflicts in isolated tests | Walk through two browser profiles and narrow screens | Document gaps and agree on lifecycle |
| 2 · Simulated visits | YAANIQ-202 expiry and YAANIQ-204 session transactions | YAANIQ-203 timing, check-in and summary screens | YAANIQ-201 rules and YAANIQ-205 end-to-end walkthrough |
| 3 · Real maps | Schema migration, spatial queries and unit locks | Map display, connector filters, location privacy and list fallback | Validate the same stations and schedules on both surfaces |
| 4 · Trust | Role controls, moderation history and notification delivery | Host review, reports and support views | Trace one report to resolution |
| 5 · Pilot | Deployment, backups, monitoring and rollback | Browser checks, participant guidance and feedback | Record pilot go or defer decision |

## Shared scope

The driver and host arrange payment themselves outside YAANIQ. A maintains the price estimate and booking state. B labels prices as estimates and visit records as session summaries. Neither contributor builds payment collection, verification or reconciliation. Battery research remains separate.

## Working agreement

1. Choose a task from the [PRD](PRD.md), link the requirement and list its acceptance tests. Agree on any [API changes](API_CONTRACTS.md) before developing both sides.
2. Work on short branches. Keep real addresses, user databases and credentials out of version control.
3. In each pull request, show the successful path, one failure path and the test output. Include rollback steps for schema changes.
4. Review together weekly. Demonstrate the feature from a clean test database and update the phase status only after the exit check passes.

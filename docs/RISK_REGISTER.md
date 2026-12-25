# Risk register

[Phase plan](PRD.md#7-roadmap-and-release-acceptance) · [Owners](TEAM_RESPONSIBILITIES.md) · [Checks](TESTING_STRATEGY.md)

Review these open risks at each phase exit. A owns backend and data. B owns the interface and driver or host experience. Keep a risk open until evidence is recorded.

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

## Pilot decision

Record the proposed area, sites, reviewers, evidence links, outstanding risks, support owner, stop conditions, rollback contact, decision and date. Defer affected sites or features when critical evidence is missing. Direct payment does not settle questions about site permissions, local operating rules or data handling.

The [Phase 5 decision](PHASE_5_DECISION.md) keeps K10 open. See the [operating guide](PHASE_5_RUNBOOK.md#monitoring-and-support) for the response to a readiness failure, missing hold or loss of participant privacy.

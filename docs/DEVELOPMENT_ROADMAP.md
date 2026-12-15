# Development roadmap

[Vision](PROJECT_VISION.md) · [Owners](TEAM_RESPONSIBILITIES.md) · [Test plan](TESTING_STRATEGY.md) · [Risks](RISK_REGISTER.md)

Proposed sequence for two people. Week numbers assume parallel work and are estimates. M1 is in progress. VG-04 is implemented locally with a rebuilt model. VG-02 still needs saved-artifact verification. The profile UI and map fixtures remain open.

| Milestone | Weeks | Deliverable | Exit evidence |
| --- | --- | --- | --- |
| M0 | 1 | Agree on scope, roles, fixture data and API examples | Both contributors can explain the demo and identify open decisions |
| M1 | 2–3 | Health endpoint and responsive profile using the same examples | T01–T03 pass with complete, missing and unsupported inputs |
| M2 | 4–6 | Accounts, vehicle ownership, PostGIS, host listing and discovery | T04–T06 pass with seeded public and private stations |
| M3 | 7–9 | Booking, cancellation, check-in and simulated receipt | T07–T10 pass, including two simultaneous accepts |
| M4 | 10–12 | First integrated demo and failure handling | T11–T13 pass and both [walkthroughs](PROJECT_VISION.md) replay from a clean database |
| M5 | 13–16 | Optional sandbox settlement and scenario comparison | T14–T15 pass, no live charges or claimed wear savings |
| M6 | 17–24 | Contingency, accessibility, validation experiments and pilot assessment | Written go or defer decision against [pilot risks](RISK_REGISTER.md) |

## First sprint backlog

| Ticket | Owner | Depends on | Done when |
| --- | --- | --- | --- |
| VG-01 | Both | None | Choose demo area, weekly capacity and target date. Record decisions in the vision. |
| VG-02 | A | None | Verify artifact provenance, capture environment and record direct prediction fixtures or document loading blocker. |
| VG-03 | B | None | Build profile mock with the three response states in the [contract](API_CONTRACTS.md). |
| VG-04 | A | VG-02 | Add a typed prediction adapter and endpoint with explicit missing and unsupported states. |
| VG-05 | B | VG-03 | Build map and accessible list fixtures with one stale and one incompatible listing. |
| VG-06 | Both | VG-04, VG-03 | Connect the profile to the endpoint. Demonstrate model outage without blocking search. |

## If time is limited

Keep the profile, map, host listing, collision-proof booking and receipt. Defer provider imports, payments, urgent broadcasts and hardware. When a dependency is blocked, use a clearly labelled fixture and keep its integration test open.

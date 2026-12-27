# YAANIQ — Product requirements and implementation

**27 December 2026 · Local prototype · Phase 5 rehearsal**

## Product brief

YAANIQ helps EV drivers find a compatible charger and reserve time with a nearby host. Hosts can publish spare charging hours, review requests and control access. The first product is a desktop-first browser marketplace. Roadside assistance is a future product direction.

**Current milestone.** Drivers and hosts can reserve fictional Pune chargers, check in and complete a simulated visit in separate browser profiles. Staff can handle reports and review fictional listings. The [pilot decision](PILOT.md) records why real invitations remain deferred.

[Requirements](#acceptance-criteria) · [Visit workflow](#6-phase-2-visit-implementation) · [Roadmap](#7-roadmap-and-release-acceptance) · [Verification](#8-verification-record)

## 1. Product requirements

### Problem and intended outcome

Drivers need a compatible connector, a usable time window and a cost estimate before committing to a visit. Hosts need a way to offer unused capacity while deciding who can reserve it and when. YAANIQ’s first success case is a host-owned listing that a separate driver account discovers and reserves, with both participants seeing the same booking outcome.

| **User** | **Goal** | **Essential workflow** |
| --- | --- | --- |
| EV driver | Plan a charging stop. | Search by area and connector, review hours and estimate, request a slot and track the result. |
| Charger host | Offer spare capacity on their terms. | Publish a listing, set availability and price, review requests, approve or decline, pause discovery when needed. |
| Pilot reviewer | Review listings and resolve issues. | Local staff can review reports and suspend listings with an audit trail. Assigned evidence reviewers can inspect fictional submissions. |

### Acceptance criteria

| ID | Phase | Requirement | Acceptance check |
| --- | --- | --- | --- |
| R01 | 1 | Accounts and ownership | A user can host and drive. Only the owner manages a listing. Bookings are visible to participants. |
| R02 | 1 | Discovery | Area, name, station type and connector filters update both list and pins. Public fixtures cannot be reserved. |
| R03 | 1 | Host controls | Publish daily hours and an hourly price. Preview, replace or remove an optional station photo. Pause blocks new reservations and approvals. Resume restores discovery. |
| R04 | 1 | Reservations | Reject self-booking, invalid hours and overlapping confirmations. Allow adjacent slots when buffers permit. Cancellation frees the slot. |
| R05 | All | Direct payment | Show an estimate only. No financial input, transfer, confirmation, refund or receipt is part of any transition. |
| R06 | 2 | Expiry | Expire unaccepted requests at the start and unused confirmations at the end. Reject stale actions using the server clock on access. |
| R07 | 2 | Check-in | Only the assigned host can redeem the driver's short-lived, single-use arrival code within the confirmed interval. |
| R08 | 2 | Completion | Record start and end once. Both participants see the same session summary. Measured energy remains null for simulated visits. |
| R09 | 3 | Geographical discovery | Show compatible units and recent availability. Keep precise home locations private until the driver has an eligible booking. |
| R10 | 3 | Shared charging units | Connectors sharing a physical unit share its calendar. Different units may operate concurrently. |
| R11 | 4 | Trust and access | Review listings, restrict administration, allow participant reports and record moderation decisions. |
| R12 | 5 | Pilot readiness | Demonstrate restore and rollback, approve sites and define support escalation before inviting drivers. |

### Time and price rules

The current demo uses IST, whole-hour starts and one to four hours per booking. The allowed calendar runs from today through seven days ahead, inclusive. Today's start must be later than the current hour. A slot must fit within opening hours on one day. Intervals may touch after applying the 0, 15 or 30 minute turnaround buffer, including across midnight.

R01–R05 cover the local marketplace. R06–R08 have API and browser coverage. R09–R10 are in local testing, with independent charging units in the optional PostgreSQL trial. R11 has local coverage for reports, staff review, listing holds, corrections, fictional host evidence and in-app alerts. R12 has a [local rehearsal and defer decision](PILOT.md). Actual sites, support coverage and joint approval remain outstanding. The [test plan](TESTING_STRATEGY.md) uses these same IDs.

## 2. Desktop experience and pricing

### Desktop browser screens

| **Screen** | **What the user needs to do** | **Design direction** |
| --- | --- | --- |
| Explore | Search by area, filter charger and connector, compare hours and price. | Results beside a map, with equivalent list access and a clear empty state. |
| Charger details | Review connector, rated power, available windows and estimated price. | Keep the quote and request action together. Show time in IST and price in INR. |
| My bookings | See the request, result and cancellation controls. | Show the booking status as text. Keep stale or conflicting state recoverable by refreshing availability. |
| Host workspace | Publish or pause listings, set hours and handle requests. | Give the request queue and listing controls distinct sections. Keep controls focused on the selected listing. |
| Landing and sign-in | Understand the product, explore or choose to host. | Use YAANIQ branding and a direct entry into Explore or Host. The welcome page explains simulated visits and includes a booking and hosting FAQ. |
| Visit and history | Check in, see elapsed time and review the visit. | Visit cards and dialogs use server timestamps and allowed actions. |

The desktop interface adapts the YAANIQ Google Stitch designs. The current documented browser interface is HTML, CSS and JavaScript. Candidate redesign stack from Project Planning is React, TypeScript, Vite, Tailwind CSS and shadcn/ui. FastAPI remains the API layer. Confirm this stack before beginning a rewrite.

### Cost estimate and payment policy

**Current documented estimate.** Host-listed INR/hour × reserved hours. At ₹60/hour for 2 hours, the estimate is ₹120. Calculate on the server and retain the original estimate with the booking.

**Recommended MVP pricing.** Show the host’s hourly rate, booked duration and estimated total before confirmation. Use the hourly model for the initial demo and pilot evaluation. Revisit pricing only after real usage and measurement are available.

**Settlement.** Drivers and hosts arrange payment directly outside YAANIQ. Payment processing, UPI integration, payment proof, refunds, payouts, commissions and payment verification are outside scope. An estimate records the reservation quote and does not establish a transfer.

**Energy units.** Show rated power in kW. Use kWh for measured energy only when a trusted meter provides it. A booked time interval alone provides no energy measurement.

## 3. Trust, assistance and scope

### Trust and verification

Account sign-in is available. Document review and driver photo capture are proposals. Use fictional data only during development.

| **Capability** | **Proposed behavior** | **Decision or gate** |
| --- | --- | --- |
| Host verification | The demo applies a revision-specific review label after a separate reviewer checks the fictional permission and connector fixtures. | Real verification still requires agreed evidence, access and retention rules. |
| Driver live photo | Assess a consented photo captured in-app. Show only the evidence or status needed for the booking. | Choose the minimum image needed, an alternative path and a deletion policy. A photo does not verify battery health. |
| Home address | Use approximate location in discovery. Consider limited exact-address access for an eligible confirmed driver. | Define visibility window and revocation after cancellation. Exclude addresses from public listings and logs. |
| Issue reports | Allow a participant to report a listing or visit. Provide a reviewer queue and record each decision. | Define escalation ownership and minimum access rights before collecting real reports. |

### Roadside and discovery roadmap

- Roadside assistance and Smart SOS were discussed as future support for low-charge drivers. A future request could use consented location and show nearby resources or provider responses. Availability and fallback must be explicit. The current scope makes no dispatch or response-time promise.

- Range-aware search, recommended chargers, alternative stops, a minimum-charge estimate and provider reliability are concepts. Start with transparent compatibility and availability rules. Add estimates only after documenting inputs and validating output.

- Battery health prediction remains separate research from the marketplace. The current product does not depend on live battery telemetry, a trained model, an OCPP connection or charger control.

### Pilot outcome measures

Measure request-to-confirmation rate, successful cross-account walkthroughs, rejected slot conflicts, confirmation-to-check-in rate, and reserved hours per active host. Record the denominator and time window for each metric. Set targets before a real pilot and report observed values from that pilot.

## 4. Implementation status and architecture

| Component | Implemented in this checkout |
| --- | --- |
| [Browser](../web/market.js) | HTML, CSS and JavaScript. Explore, My bookings, Host space and notifications. Five seeded homes confirm immediately. Three public stations are view-only. OpenFreeMap provides real streets with fictional charger locations. Local route previews stop at fictional neighbourhood points. Directions to homes remain disabled. |
| [FastAPI](../backend/app/api/routes.py) | Cookie sessions, host schedules, blackout dates, booking requests, approval, cancellation, conflicts and expiry. |
| [Visits](../backend/app/api/visits.py) | Role-specific actions, code issue and verification, completion, reporting, history and summary. Only attended host-created homes support check-in. |
| [SQLite](DATABASE_DESIGN.md) | Accounts, listings, schedules, reservations, events, charging sessions, code digests and retry receipts. Migration 0004 adds arrival support. Migration 0008 adds optional station photos. |
| Battery research | Paused and isolated from the marketplace. |

See the [architecture](SYSTEM_ARCHITECTURE.md) for transaction boundaries and future geography work.

## 5. API, data and local handoff

Use the [README](../README.md) for installation and launch. The browser runs at [localhost](http://127.0.0.1:8010/) and [Swagger](http://127.0.0.1:8010/docs) exposes the running schema. Follow [local visit setup](API_CONTRACTS.md#local-visit-setup) before testing arrival codes. Missing keys disable issuance and redemption.

Use separate host and driver browser profiles. Publish a fictional host-owned home, request a slot as the driver and approve it as the host. Both participants should see the same booking ID and estimate after refresh. Use the booking ID for visit actions.

## 6. Phase 2 visit implementation

The [booking lifecycle](API_CONTRACTS.md#booking-lifecycle) defines allowed transitions. The [visit contract](API_CONTRACTS.md#phase-2-visit-contract) covers request bodies, retry keys and [example responses](visit_examples.json). All six routes below are available under `/api/bookings/{key}`.

| Step | Participant and result |
| --- | --- |
| `POST /code` | The confirmed driver requests a short-lived code. Only the first successful issuance response reveals its digits. |
| `POST /start` | The assigned host submits the version and code during the booking window. One charging session becomes Active. |
| `POST /complete` | The host ends the visit. A retry returns the same summary. |
| `POST /report` | The driver can report host absence. Either active participant can report interruption. A report leaves the booking state unchanged. Operator interruption is internal. |
| `GET /summary` | Both participants can read the same completed or interrupted visit with actual times, frozen quote and no measured energy. |
| `GET /history` | Participants see ordered session events for this booking. |

### Browser workflow

[Visit cards and dialogs](../web/visits.js) render controls from `visit.allowed_actions` on each private booking in `GET /api/market`. Keep codes out of logs and browser storage.

- **Explore and booking dialog** retain filters, pins, frozen estimate and direct-arrangement notice. Explain unattended examples before booking. Reflect occupancy and buffers. Keep server checks authoritative even when the tab is stale.
- **My bookings** shows Requested with cancel, Confirmed with IST window and check-in availability, then a deliberate reveal dialog with version, six digits, expiry, remaining issues and replacement warning. Explain early expiry before issuance. Offer host-absent reporting or blocked cancellation when eligible. Show distinct decline, cancellation and neutral expiry explanations.
- **Host space** keeps accept and decline. On confirmed cards show a labelled numeric-text input retaining leading zeros, issue version and Start simulated visit. Disable duplicate submissions, clear digits after submission and explain expired, locked or blocked states. Active cards offer Finish with confirmation and report interruption.
- **Both accounts** show server start, elapsed time, overdue warning and a pending-review notice for flags. Completed shows “Visit completed. This summary records your charging session only.” Interrupted shows its own outcome. Show scheduled and actual IST times, original estimate, “Energy not measured” and ordered history. Alerts link back to the authorized card.
- Preserve polling pauses during dialogs and writes. Refresh on close, reconnect, visibility return and mutations. Use server now for countdowns and hide expired digits even in an open dialog. Handle empty, loading, offline, retry and stale states. Disable writes while uncertain. Restore focus, support keyboard and live announcements, and clear private dialogs on logout or anonymous refresh.

**Exit gate.** Demonstrate expiry, check-in, rejected invalid and reused codes, one active session, reload recovery and retry after a lost completion response. Compare both summaries and verify that a third account cannot read them.

## 7. Roadmap and release acceptance

See the [architecture](SYSTEM_ARCHITECTURE.md), [test coverage](TESTING_STRATEGY.md) and [operating guide](PILOT.md) for implementation and release evidence.

| **Phase** | **Delivery focus** | **Exit gate** |
| --- | --- | --- |
| 1\. Marketplace | Stabilize the existing browser app and freeze the booking contract. | Separate host and driver complete the same reservation journey. Concurrency and permission checks pass. |
| 2\. Simulated visits | Verify expiry and complete check-in, active visit and shared summary. | State transitions and retries pass automated tests and a two-browser walkthrough. |
| 3\. Real geography | Assess PostgreSQL / PostGIS, participating inventory, mapping and connector-aware search. | Test migration, location visibility, stale data markers and a usable list during a provider outage. |
| 4\. Trust and operations | Add reviewed host evidence, reports, role-scoped support and audited actions. | Retention, review and deletion flows work. Only authorized staff see restricted evidence. |
| 5\. Controlled pilot | Decide pilot location and operating scope. Validate staging, backups, rollback and support. | Document operating review and a go/defer decision. Record baseline metrics and named owners. |

### Verification and ownership

A and B are proposed roles. Agree on names and capacity together. Each contributor reviews the other's changes.

| Phase | A — backend and data | B — interface and user flows | Joint checkpoint |
| --- | --- | --- | --- |
| 1 · Local demo | Reproduce reservations and conflicts in isolated tests | Walk through two browser profiles and narrow screens | Document gaps and agree on lifecycle |
| 2 · Simulated visits | YAANIQ-202 expiry and YAANIQ-204 session transactions | YAANIQ-203 timing, check-in and summary screens | YAANIQ-201 rules and YAANIQ-205 end-to-end walkthrough |
| 3 · Real maps | Schema migration, spatial queries and unit locks | Map display, connector filters, location privacy and list fallback | Validate the same stations and schedules on both surfaces |
| 4 · Trust | Role controls, moderation history and notification delivery | Host review, reports and support views | Trace one report to resolution |
| 5 · Pilot | Deployment, backups, monitoring and rollback | Browser checks, participant guidance and feedback | Record pilot go or defer decision |

#### Shared scope

The driver and host arrange payment themselves outside YAANIQ. A maintains the price estimate and booking state. B labels prices as estimates and visit records as session summaries. Neither contributor builds payment collection, verification or reconciliation. Battery research remains separate.

#### Working agreement

1. Choose a task from the [requirements](#acceptance-criteria), link the requirement and list its acceptance tests. Agree on any [API changes](API_CONTRACTS.md) before developing both sides.
2. Work on short branches. Keep real addresses, user databases and credentials out of version control.
3. In each pull request, show the successful path, one failure path and the test output. Include rollback steps for schema changes.
4. Review together weekly. Demonstrate the feature from a clean test database and update the phase status only after the exit check passes.

### Decisions to record

Pilot city and initial EV segment. Whether to adopt the proposed React stack. Whether to adopt “The Power of Nearby” as the tagline. How long access to a private address lasts. Host evidence and driver-photo policy. Grace windows for visits. Mapping provider and data source. SOS staffing and fallback. Who is responsible for each decision and its release gate.

## 8. Verification record

Use the [test strategy](TESTING_STRATEGY.md) for reproduction steps and [verification history](TESTING_STRATEGY.md#verification-history) for results. The [pilot guide](PILOT.md) tracks outstanding approvals, the risk register and recovery procedures.

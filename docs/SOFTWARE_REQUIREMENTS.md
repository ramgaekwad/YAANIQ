# Marketplace requirements

[Product paths](PROJECT_VISION.md) · [Phase plan](DEVELOPMENT_ROADMAP.md) · [Tests](TESTING_STRATEGY.md)

## Acceptance criteria

| ID | Phase | Requirement | Acceptance check |
| --- | --- | --- | --- |
| R01 | 1 | Accounts and ownership | A user can host and drive. Only the owner manages a listing. Bookings are visible to participants. |
| R02 | 1 | Discovery | Area, name, station type and connector filters update both list and pins. Public fixtures cannot be reserved. |
| R03 | 1 | Host controls | Publish daily hours and an hourly price. Pause blocks new reservations and approvals. Resume restores discovery. |
| R04 | 1 | Reservations | Reject self-booking, invalid hours and overlapping confirmations. Allow adjacent slots. Cancellation frees the slot. |
| R05 | All | Direct payment | Show an estimate only. No financial input, transfer, confirmation, refund or receipt is part of any transition. |
| R06 | 2 | Expiry | Expire unaccepted requests at the start and unused confirmations at the end. Reject stale actions even if the cleanup job is late. |
| R07 | 2 | Check-in | Only the assigned host can redeem the driver's short-lived, single-use arrival code within the confirmed interval. |
| R08 | 2 | Completion | Record start and end once. Both participants see the same session summary. Unknown energy remains blank. |
| R09 | 3 | Geographical discovery | Show compatible units and recent availability. Keep precise home locations private until the driver has an eligible booking. |
| R10 | 3 | Shared charging units | Connectors sharing a physical unit share its calendar. Different units may operate concurrently. |
| R11 | 4 | Trust and access | Review listings, restrict administration, allow participant reports and record moderation decisions. |
| R12 | 5 | Pilot readiness | Demonstrate restore and rollback, approve sites and define support escalation before inviting drivers. |

## Time and price rules

The current demo uses IST, whole-hour starts and one to four hours per booking. The allowed calendar runs from today through seven days ahead, inclusive. Today's start must be later than the current hour. A slot must fit within opening hours on one day. Two intervals that touch at the endpoint do not overlap.

The server calculates the estimate as listed INR per hour multiplied by reserved hours. Example: ₹60 × 2 = ₹120. The figure is a quote only. The parties decide independently how and when to pay, including whether to use UPI. The application must never request a UPI ID, payment QR, screenshot, transaction reference or payment PIN.

## Booking lifecycle

| From | Action | To | Phase |
| --- | --- | --- | --- |
| New | Request a user-hosted home | Requested | 1 |
| New | Reserve a seeded home | Confirmed | 1 |
| Requested | Host accepts | Confirmed | 1 |
| Requested | Host declines or accepts a competing request | Declined | 1 |
| Requested or Confirmed | Participant cancels | Cancelled | 1 |
| Requested or Confirmed | Relevant deadline passes without the next action | Expired | 2 |
| Confirmed | Host verifies arrival | Active | 2 |
| Active | Host ends simulated visit | Completed | 2 |

In Phase 2, reject cancellation after check-in. A late active visit must block a second start on the same unit. Arrival codes serve only to verify a visit. A cancelled visit triggers no financial action.

## Proposed interface copy

- **Booking** — “Estimated cost ₹120. Arrange payment directly with the host outside VoltGuard.”
- **Confirmation** — “Your time is reserved.”
- **Completion** — “Visit completed. This summary records your charging session only.”
- **Cancellation** — “Reservation cancelled. Contact the host about any separate arrangements.”

These are proposed labels. Phase 1 still uses demo wording. Maintain a keyboard-accessible list and test the core paths at 360 px and 1280 px.

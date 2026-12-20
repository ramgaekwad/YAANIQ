# Project vision

[Start here](../README.md) · [Phase plan](DEVELOPMENT_ROADMAP.md) · [Requirements](SOFTWARE_REQUIREMENTS.md)

## Product decision · 15 December 2026

Help drivers in India discover compatible charging facilities and reserve a time with a participating host. Give hosts a way to list availability and decide who can reserve a slot. The first demo uses fictional Pune neighbourhood listings. A real pilot city is still undecided.

**Drivers and hosts arrange payment directly outside YAANIQ.** UPI is one example they may choose. The app has no payment step, platform fee, payout or proof-of-payment process. Neither party needs to disclose financial details to YAANIQ.

## Driver path

1. Search by area or station. Filter by home or public and connector.
2. Inspect hours, power and hourly price. Public stations are view-only.
3. Sign in, choose a home charger and review a time and estimate in INR.
4. Request the slot. Check My bookings for the host's response. A seeded home confirms immediately.
5. From Phase 2, check in and finish a simulated session. The resulting summary records the visit only.

## Host path

1. Sign in with the same type of account a driver uses.
2. Publish a listing with area, connector, power, daily hours and hourly price.
3. Review requests in Host space. Accepting one reserves the time and declines overlapping requests. Pause a listing to stop new reservations.
4. From Phase 2, confirm arrival and completion. Resolve any direct payment arrangements independently.

## What each status means

| Display | Meaning |
| --- | --- |
| ₹120 estimated | Two booked hours at ₹60/hour. No transfer has occurred through the app. |
| Requested | The host can accept or decline. Other drivers may also request this time. |
| Confirmed | The time is reserved. Payment status is unknown to YAANIQ. |
| Cancelled | The reservation is released. External arrangements remain between the parties. |
| Completed, planned for Phase 2 | The visit ended. This is neither a payment confirmation nor an invoice. |

## Product boundaries

The first end-to-end milestone is a booking that two accounts can trace from request through a simulated visit. Later phases cover real geography, trust and a controlled pilot. Battery prediction remains [separate research](../ml_project/docs/ML_AUDIT.md) until representative independent data is available. No driver needs battery measurements to book.

# Software requirements

[Vision](PROJECT_VISION.md) · [Acceptance tests](TESTING_STRATEGY.md)

The first demo uses seeded accounts and fictional stations. A user may be both a host and a driver. Public listings are for discovery only. Hosts manage their own resources. Drivers manage their own vehicles and requests.

## First demo acceptance criteria

| ID | Capability | Observable result |
| --- | --- | --- |
| R01 | Profile and access | A driver saves model and connector types without entering battery measurements. Another account cannot read or change that profile. |
| R02 | Optional health estimate | Supported, complete input returns a versioned estimate. Missing or unsupported input gives a reason and leaves search usable. |
| R03 | Host listing | A host sets location, connector, price per hour and time windows, then publishes or pauses the listing. A stale listing cannot accept new bookings. |
| R04 | Discovery | Map and list show the same compatible stations, source, approximate distance, price if known and freshness. Precise home location stays hidden until acceptance. |
| R05 | Recommendation | Exclude incompatible or unavailable resources first. Rank remaining results deterministically and explain the order. Show an empty state if none qualify. |
| R06 | Reservation | Two requests may overlap. Only one overlapping interval per charging unit can be confirmed. Adjacent intervals are allowed. |
| R07 | Session | Assigned host verifies a single-use check-in code. Only one session can start, and completion produces one receipt even on retry. |
| R08 | History | Participants see booked time, actual session time, simulated amount and energy source. Unmeasured energy remains unknown. Session count stays separate from battery cycles. |
| R09 | Cancellation | Before check-in either participant can cancel a confirmed booking. The time becomes available again. A paused host can still finish existing sessions. |

## Quality targets for the prototype

- Test at 360 px and 1280 px. Provide a keyboard-accessible list, textual status and explicit timezone alongside the map.
- Use UTC timestamps, integer paise and explicit measurement units. Reject invalid intervals and non-finite measurements.
- Proposed local search budget is p95 under 1 second for 1,000 seeded listings and 10 concurrent clients, excluding map tiles. Record hardware and failures with results.
- Keep identity, exact home coordinates, codes and telemetry out of application logs. A model outage must leave discovery and booking usable.

## Later work

Low-charge mode should prefer recent, reachable, available options. Without route energy data, label distances as approximate and omit reachability claims. Add ratings only for completed bookings. Evaluate sandbox payments, host verification and live integrations separately.

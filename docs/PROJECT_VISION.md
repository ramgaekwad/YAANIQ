# VoltGuard AI project vision

**Planning draft · 15 December 2026 · Baseline aaf3b6b**

Help an EV driver find a compatible charging spot and secure a time slot with a local host. Show what is known about the vehicle, how recent the listing is and why a result appears. A driver should be able to book even when battery telemetry is missing.

## First demonstration

Use fictional locations in one Indian city. A host lists a Type 2 AC spot for 10:00–11:00 IST. A driver with a Tata Nexon EV sees that health estimation is unavailable, finds the host alongside a public station, and requests the slot. A second driver tries to book it. The host accepts one request, the other driver sees the conflict, and the first driver completes a simulated session. Both accounts see the same receipt.

Repeat with the supported BYD Atto 3 sample in [API contracts](API_CONTRACTS.md). Compare the health estimate and its limitations. The same booking rules apply in both cases.

## Scope by release

| Stage | Included | Evidence of success |
| --- | --- | --- |
| Current repository | Offline model training, saved metrics and Streamlit exploration | [Baseline audit](ML_AUDIT.md) |
| First demo | Two accounts plus a competing driver, public map fixtures, private listings, booking, simulated check-in and receipt | Both demonstration paths pass from a clean database |
| Extended prototype | Sandbox settlement, host reliability history, low-charge search, optional scenario comparison | Repeatable tests for retries, stale data and missing inputs |
| Future pilot | Consented vehicle data, provider feeds, real equipment and payments | Separate technical, privacy, commercial and field reviews recorded in the [risk register](RISK_REGISTER.md) |

Defer fleet certificates, warranty claims, automated charger control and quantified battery wear savings. A model output alone cannot establish these claims.

## Decisions for the first team meeting

| Decision | Working assumption | When to revisit |
| --- | --- | --- |
| Intended outcome | Demonstrable software prototype | Before setting public launch goals |
| Team availability | Two contributors, roles interchangeable | Before assigning dates |
| Geography | One fictional test area, INR and Asia/Kolkata | Before sourcing actual listings |
| Client | Responsive web app first | After mobile browser walkthrough |
| Telemetry | Optional with explicit source | Before collecting real vehicle data |

Record decisions here with date, owner and reason. Start with the [roadmap](DEVELOPMENT_ROADMAP.md) and [team split](TEAM_RESPONSIBILITIES.md).

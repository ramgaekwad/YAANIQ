# System architecture

[Phase plan](PRD.md#7-roadmap-and-release-acceptance) · [API contracts](API_CONTRACTS.md) · [Data model](DATABASE_DESIGN.md)

## Phase 1 — What runs today

The browser loads [HTML](../web/index.html), [JavaScript](../web/market.js), [styles](../web/style.css) and the [Pune illustration](../web/pune.svg) from one FastAPI application on port 8010. [market.py](../backend/market.py) exposes the [application factory](../backend/app/factory.py). It supplies the server clock and SQLite repository to the [routes](../backend/app/api/routes.py). Authentication and booking decisions use that clock. Transactions with expiry cleanup read it after acquiring the write lock. [Booking rules](../backend/app/services/booking_rules.py) implement interval comparisons and quotes. SQLite persists local accounts and bookings.

```mermaid
sequenceDiagram
    participant D as Driver
    participant A as Marketplace API
    participant S as SQLite
    participant H as Host
    H->>A: Publish listing
    A->>S: Save hours and hourly rate
    D->>A: Request a time
    A->>S: Check availability and save quoted request
    H->>A: Accept booking
    A->>S: Recheck and reserve in one transaction
    S-->>A: Confirmed
    D->>A: Refresh bookings
    A-->>D: Reserved time and quote
```

Direct payment is entirely outside this flow. No payment provider, UPI integration, external confirmation or fund transfer belongs in this architecture. The separate research service on port 8000 can remain stopped.

## Phase 2 — [Visit API](../backend/app/api/visits.py)

Keep a single FastAPI deployment. Separate booking transitions, clock checks and visit records into testable functions. Validate ownership and time inside each write transaction. Commit code consumption and session creation together. Repeated completion should read the original summary. Provide the browser with the server's allowed next actions.

## Phase 3 — Geospatial search

SQLite remains the default. The [PostgreSQL and PostGIS trial](DATABASE_DESIGN.md#phase-3-assessment--yaaniq-301-and-302) models stations with independently reservable units and compatible connectors. Discovery filters by compatibility, location, opening windows and occupancy. Public pins use neighbourhood points. The trial only supports fictional entrance labels. The list stays usable during map outages.

[Explore](../web/map.js) uses locally hosted MapLibre GL JS 5.24.2 with OpenFreeMap Positron. Map requests are restricted to `https://tiles.openfreemap.org` and omit credentials. The page restricts network connections and images with a content security policy. Keep the visible credits for OpenFreeMap, OpenMapTiles and OpenStreetMap. The [public service](https://openfreemap.org/) has no uptime guarantee.

FastAPI supplies synthetic public neighbourhood points for both the initial market snapshot and filtered discovery. The renderer projects longitude first, then latitude. DOM buttons share unit IDs with the list. Overlapping neighbourhoods form zoomable groups, while units sharing one point stay separately selectable. If WebGL, style or tile loading fails, the local SVG and the list remain available. [Place lookup and driving previews](../web/pune.js) load a [compressed Pune extract](../web/data/README.md) on demand. The browser finds public places and streets, looks up nearby labels and builds a directed road graph for A* routing. Endpoints snap to road vertices within 600 metres. [The UI](../web/navigation.js) uses neighbourhood centres as destinations and saves only the area index when a host chooses a pin. No search or routing API receives location queries. OpenFreeMap still receives tile requests for the viewed region. A tile outage leaves the road list and route outline available. A missing extract leaves neighbourhood selection and booking usable.

[Nearby search](../web/nearby.js) asks the browser for one location reading after an explicit click. It keeps rounded coordinates in memory on Explore and ignores callbacks after cancellation. The browser applies a Haversine distance filter to the public points returned by the marketplace or discovery API. Both pins and cards use the resulting units. Device coordinates never enter discovery parameters, map data sources or browser storage. The map fits a whole-kilometre area around a public point and draws a local position indicator. Ordinary tile requests can disclose the viewed region to OpenFreeMap. The offline illustration has no geographic projection, so it omits this indicator.

[Restricted arrivals](../backend/app/api/inventory.py) use the PostgreSQL trial's separate `arrival_details` table. The only allowed values are three fictional gate labels. The driver read authenticates the session, checks the booking participant, status and server time under the booking lock, and disables caching. A host can revoke a label from the editor. The [driver view](../web/visits.js) rechecks after two seconds, closes on a failed or stalled read and ignores responses after dismissal. Changing a gate closes the previous view at the next check. No arrival detail feeds discovery or routing.

[Listing name screening](../backend/app/services/location_privacy.py) applies on publish, edit and read. It also protects booking snapshots and linked notifications. Older stored values are not rewritten. Before real deployment, review existing data, backups, logs and provider requests. Query strings can appear in server access logs. The browser never sends device coordinates or host pin positions to the discovery endpoint.

A TypeScript client is an option if UI complexity warrants it. This phase does not require a framework rewrite.

## Phase 4 — Trust and operations

The [moderation routes](../backend/app/api/moderation.py) use the existing session and check current staff grants, assignment and participant conflicts. [Listing holds](../backend/app/repo/holds.py) run inside the same station and unit transaction as booking changes. A hold blocks public discovery and new requests independently of the host’s pause setting. The original booking alert handles each pending decline.

A decision and its pending inbox deliveries commit together. The [worker](../backend/app/repo/deliveries.py) inserts the notification and records its ID in one transaction. The browser polls for updates. The [staff view](../web/operations.js) separately rechecks access while a case is open. All delivery stays local. See the [report walkthrough](DEMO_GUIDE.md#try-the-phase-4-report-queue) for staff setup and alert recovery.

The [listing review routes](../backend/app/api/reviews.py) bind review status to a station, owner and listing revision. Only the assigned evidence reviewer can inspect the two fictional selections through the audited evidence endpoint. The [browser review view](../web/reviews.js) rechecks access while open, hides on loss of visibility and closes after at most 30 seconds. Public cards receive a review flag. Review decisions write a local host inbox entry in the same transaction. [Recovery](DATABASE_DESIGN.md#recover-a-demo-snapshot) removes all evidence before imported or restored databases are served.

## Phase 5 — Controlled deployment

The opt-in [staging process](../backend/app/staging.py) serves only HTTPS on IPv4 loopback. Every launch creates a new private SQLite directory and a process-local visit key. The [staging controls](../backend/app/core/staging.py) check origin, suppress remote map connections, restrict device features and expose aggregate readiness. The browser offers an illustrated map and temporary participant feedback. Normal demo and PostGIS startup remain separate.

The [recovery exercise](../backend/app/pilot.py) runs independently with a fixed clock, deliberate delivery pause and five fictional accounts. It compares a restored snapshot before permitting the isolated client checks. See the [pilot decision and operating guide](PILOT.md).

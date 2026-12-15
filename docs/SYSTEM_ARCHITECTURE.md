# System architecture

[Requirements](SOFTWARE_REQUIREMENTS.md) · [Data model](DATABASE_DESIGN.md) · [API](API_CONTRACTS.md)

## Proposed runtime

Deploy a responsive Next.js client and one FastAPI application backed by PostgreSQL with PostGIS. Keep the existing Streamlit dashboard available for offline analysis. Begin with a Python module for inference so the team can reuse the current pipeline without a network dependency.

```mermaid
flowchart TD
  Web[Driver and host web app] --> API[FastAPI authentication and validation]
  API --> Profiles[Profiles and access]
  API --> Search[Station search and ranking]
  API --> Booking[Booking and sessions]
  API --> Battery[Battery estimates]
  Search --> Locations[PostGIS search]
  Locations --> DB[(PostgreSQL)]
  Profiles --> DB
  Booking --> DB
  Booking --> Events[Outbox worker]
  Events --> Sandbox[Simulated settlement]
  Battery --> Model[Versioned pipeline]
  Lab[Streamlit analysis] --> Model
```

## Module boundaries

- **Profiles** resolves the signed-in user and resource ownership. Derive identity from the session. Never trust a client-supplied owner ID.
- **Stations** owns coordinates, charger inventory and schedules. Return a coarse public location and distance band for private hosts. A separate authorized detail response reveals directions for confirmed or active bookings.
- **Search** queries candidate stations by radius, checks connector, schedule and booking conflicts, then orders results. Start with distance and freshness. Keep future battery preferences optional and explainable.
- **Battery** validates a typed request against a versioned input schema and loads a trusted local artifact once per worker. Report model readiness separately. Limit concurrent predictions so search remains responsive.
- **Booking** owns transitions, price snapshots and session receipts. Check availability again inside the acceptance transaction. Persist notification events in the same transaction.
- **Integrations** processes committed events with retry and deduplication. Use local fixtures for stations and settlement. Keep network calls outside booking transactions.

## Evolution

Start with polling and revalidate when a user acts. Add WebSockets if measured delays justify them. Add Redis only for replaceable cached reads. PostgreSQL remains authoritative for reservations. Extract the battery service if model dependencies or load require separate deployment. Preserve the HTTP contract.

## Development environment proposed for milestone 1

Keep the existing Python entry points at repository root. Add `backend/`, `web/`, `tests/` and `infra/` during implementation. Use a disposable PostGIS database, migrations and deterministic fixtures. Keep secrets outside source control. The current Python requirements cover the prototype only.

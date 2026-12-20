# Anonymous Session API Boundary

## Endpoints

The versioned anonymous session boundary is:

- `POST /api/v1/sessions/anonymous` creates a session through `IdentitySessionService`.
- `GET /api/v1/sessions/current` resolves the session from the application cookie.
- `DELETE /api/v1/sessions/current` revokes the session and clears the cookie.

Routes do not contain session storage logic. They obtain the service from application state, and the service continues to depend on the `IdentitySessionStore` protocol. The current adapter is process-local `InMemoryIdentitySessionStore` and is not durable or production-ready.

## Cookie behavior

The cookie is named `profino_session`. It is configured from typed settings:

- `HttpOnly` is always enabled;
- `SameSite=Lax` is explicit by default;
- `Secure=false` in local/test environments so HTTP development works;
- `Secure=true` is required in production;
- `Path=/` is always set;
- `Max-Age` comes from `ANONYMOUS_SESSION_TTL_SECONDS`.

The raw cookie value is never returned in JSON and is never logged. Session responses expose only anonymous status and UTC lifecycle timestamps plus the request ID. The cookie is an opaque session identifier, not a provider credential or access token.

## Error mapping

The API uses the Task 5 `ErrorResponse` contract:

| Condition | HTTP status | Error code |
| --- | ---: | --- |
| Missing cookie on `GET` | 401 | `ANONYMOUS_SESSION_MISSING` |
| Unknown cookie | 401 | `ANONYMOUS_SESSION_UNKNOWN` |
| Expired session | 401 | `ANONYMOUS_SESSION_EXPIRED` |
| Revoked session | 401 | `ANONYMOUS_SESSION_REVOKED` |
| Unexpected failure | 500 | `SESSION_INTERNAL_ERROR` |

Deletion is idempotent when the cookie is already absent. A successful delete returns a safe revoked confirmation and expires the cookie; it does not expose session state.

## Isolation and limitations

Each client receives a newly generated session cookie and the service stores each session under its own session ID and principal ownership. The API does not use IP addresses or a shared guest account as identity keys. Two sessions cannot resolve each other's state.

This is a development/test boundary only. Sessions disappear on process restart, are not shared between workers, and are not backed by Supabase. A later Supabase-backed store can replace the in-memory adapter without changing these routes or the service contract. Authentication and persistent identity are not implemented.

## Hosted Supabase clarification

The current `profino_session` cookie is not the final hosted identity mechanism. The approved hosted strategy is Supabase Anonymous Auth for public demo visitors and Supabase Auth for permanent users. Hosted persistence will authorize with verified JWT claims and `auth.uid()` enforced by RLS, not with a raw application cookie. The cookie boundary remains useful for local/test behavior until the future Supabase adapter is implemented.

# Request identity context

`apps.api.app.request_identity` provides the reusable FastAPI authentication
boundary for future protected routes. It identifies the caller and returns only
safe metadata in `RequestIdentityContext`; route-specific authorization remains
a separate concern.

## Resolution modes

- `AUTH_BACKEND=memory` reads the existing `profino_session` cookie and resolves
  it through `IdentitySessionService`. A valid session produces an anonymous
  principal and preserves the session UUID as an internal context identifier.
- `AUTH_BACKEND=supabase` reads the existing HttpOnly access and refresh cookies
  through the provider-neutral `AuthGateway`. Access validation uses the
  gateway's existing token handling. An expired or invalid access token is
  refreshed when a refresh cookie is available. A successful Supabase identity
  is classified as anonymous or authenticated from the verified gateway result.

Supabase token validation and provider calls remain inside the existing gateway;
the request-identity module does not inspect JWTs or construct clients. It never
falls back from a broken Supabase configuration to memory mode.

## Safe context and errors

The context contains principal type, principal/user UUIDs, an optional memory
session UUID, anonymous status, backend, and request ID. It contains no access
token, refresh token, cookie, authorization header, provider key, or service-role
credential. It is therefore suitable for dependency injection and safe
structured logging, but it is not an authorization grant.

Missing credentials, invalid sessions, refresh failures, provider timeouts, and
provider unavailability are converted to typed safe HTTP errors. Raw provider
exceptions and credential values are discarded. Existing session endpoints keep
their established error codes and cookie behavior because they reuse the same
Supabase resolution helper.

## Future route usage

Protected routes should depend on `get_request_identity`:

```python
from fastapi import Depends

from apps.api.app.request_identity import RequestIdentityContext, get_request_identity


def protected_route(identity: RequestIdentityContext = Depends(get_request_identity)):
    # Apply route-specific authorization using identity metadata here.
    ...
```

Authentication answers “who is calling?” Authorization must separately answer
“may this caller perform this action?” Workspace, profile, document, and other
resource policies belong to those later boundaries.

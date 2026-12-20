# Supabase-backed anonymous session API

Task 11 wires the existing session routes to the provider-neutral `AuthGateway`
when `AUTH_BACKEND=supabase`. With `AUTH_BACKEND=memory`, the routes preserve the
Task 7 in-memory identity service and `profino_session` cookie behavior.

## Supabase mode

`POST /api/v1/sessions/anonymous` calls `AuthGateway.sign_in_anonymous()`, returns
only safe identity metadata and the request ID, and stores the returned access and
refresh credentials in HttpOnly cookies:

- `profino_access_token`
- `profino_refresh_token`

Both cookies use `Path=/` and the configured SameSite policy. Secure cookies are
enabled in production and disabled for local HTTP development. Access-cookie
Max-Age follows the returned access-token lifetime; refresh-cookie Max-Age uses
the configured anonymous session lifetime.

`GET /api/v1/sessions/current` resolves the access cookie through the gateway. An
expired access token can use the refresh cookie, and successful refresh rotates
both cookies. Invalid sessions never create a replacement anonymous user.

The Supabase Python SDK calls are synchronous, but the factory supplies one
explicit `httpx.Client` with the configured connect, read, write, and pool
timeouts through `SyncClientOptions.httpx_client`. Therefore anonymous sign-in,
refresh, user lookup, and sign-out cannot wait indefinitely; timeout failures
return `SUPABASE_PROVIDER_TIMEOUT` with HTTP 504.

`DELETE /api/v1/sessions/current` calls gateway sign-out with the gateway's local
scope behavior and clears both cookies. Repeated deletion is safe.

Tokens, cookies, authorization headers, provider exceptions, and service-role
credentials are never returned in JSON or logged. Stable error codes identify
missing cookies, invalid/expired access, refresh failures, provider outages, and
sign-out failures.

## Manual real-Supabase verification

1. Enable Anonymous Sign-ins in the Supabase project Auth settings.
2. Copy `apps/api/.env.example` to a local, untracked `.env` file.
3. Set `AUTH_BACKEND=supabase`.
4. Set the project URL and publishable/anonymous key.
5. Start the API using the documented command.
6. Call `POST /api/v1/sessions/anonymous`.
7. Inspect only safe JSON metadata and cookie attributes.
8. Call `GET /api/v1/sessions/current`.
9. Call `DELETE /api/v1/sessions/current`.
10. Confirm tokens are never printed or returned.

This task does not perform those real-provider calls, enable Auth settings, or
modify the Supabase project.

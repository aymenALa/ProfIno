# Supabase Auth adapter boundary

Phase 1 Task 9 defines a provider-neutral `AuthGateway` protocol in
`packages/auth/gateway.py`. `SupabaseAuthGateway` is the Supabase-specific adapter;
`FakeAuthGateway` is the deterministic no-network adapter used by contract tests.
Application routes are not wired to this boundary yet, and the existing Task 7
`profino_session` cookie is unchanged.

## Verified Supabase Python API

The adapter follows the current official Python SDK/reference methods:

- [`sign_in_anonymously()`](https://supabase.com/docs/reference/python/auth-signinanonymously)
  (with the documented options mapping when a CAPTCHA token is supplied);
- [`refresh_session(refresh_token)`](https://supabase.com/docs/reference/python/auth-refreshsession);
- [`get_user(jwt)`](https://supabase.com/docs/reference/python/auth-getuser), which is
  used for server-side user validation rather than trusting local session data;
- [`sign_out(options)`](https://supabase.com/docs/reference/python/auth-signout). The
  adapter explicitly sends `{"scope": "local"}` so one session is revoked instead
  of the Python SDK's default global scope. Supabase notes that an already issued
  access JWT remains valid until expiry; sign-out revokes the refresh token.

The SDK client is now constructed by the Task 10 lazy factory with the typed
project URL and publishable/anonymous key. Anonymous sign-in does not require the
service-role key. The service-role key remains backend-only and is not read by
this adapter or factory.

## Boundary and safety rules

`AuthIdentity` contains only a UUID, anonymous status, and optional role. Tokens
are held as `SecretStr` in the internal `AuthTokenSession`; `safe_metadata()` and
future API contracts never return them. `redact_token()` and
`redact_sensitive_mapping()` provide fixed-marker redaction for logging and error
contexts. Provider errors become fixed safe exceptions without embedding provider
messages or token values.

Refresh results replace both access and refresh tokens. Future cookie/session
middleware must persist the rotated pair together using secure server-managed
cookies, with expiration and refresh failure handling. The adapter itself has no
cookie or public API behavior.

Identity linking is an explicit capability placeholder. A later approved flow must
refresh the session after linking so the anonymous claim is not retained in a stale
token, and must define how anonymous data is safely retained or merged.

## Testing and limitations

Tests use injected fake clients/builders and never contact Supabase. The gateway
and factory do not create users in the hosted project, apply RLS, persist
identities, or replace the Task 7 application cookie. Timeout and provider errors
are represented by safe typed exceptions. The current fake adapter is for tests
only and has no durable state.

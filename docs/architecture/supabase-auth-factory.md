# Supabase Auth client factory

Task 10 adds explicit authentication-provider selection and a lazy Supabase
client factory. The setting is `AUTH_BACKEND=memory|supabase`.

## Provider selection

- `memory` is the default for local and test environments. It returns the
  deterministic `FakeAuthGateway` and constructs no Supabase client.
- `supabase` requires `SUPABASE_URL` and `SUPABASE_ANON_KEY` (the publishable
  or anonymous key). Missing values fail closed with safe configuration errors.
- Unknown values fail validation; production never silently falls back to
  memory.

The service-role key is not used by normal anonymous sign-in. It remains a
backend-only setting for future explicitly authorized administrative operations.
The frontend never receives it.

## Lazy SDK construction

`create_auth_gateway()` returns the provider-neutral `AuthGateway` protocol from
Task 9. Supabase mode returns `LazySupabaseAuthGateway`; the official
`supabase.create_client()` call occurs only on the first auth operation. Client
options disable session persistence and automatic refresh so the future backend
composition remains stateless. No factory construction performs a network call.

The official stable Python package is bounded to `supabase>=2.34.3,<3.0`.
The factory uses the SDK's sync-specific `SyncClientOptions`, not the base
`ClientOptions` class. In supabase-py 2.34.3, `SyncClientOptions` supplies the
sync storage and HTTP-client fields required by Auth initialization. The typed
`SUPABASE_AUTH_TIMEOUT_SECONDS` setting is retained as the common timeout input;
the SDK version does not expose a separate Auth-only timeout constructor
parameter. The factory therefore supplies an explicit shared `httpx.Client` with
bounded connect, read, write, and pool timeouts through the supported
`httpx_client` option. This client is created lazily and makes no request during
construction.

## Boundaries and limitations

This task does not wire Supabase into the public session routes, call
`sign_in_anonymously()`, enable Anonymous Auth in the dashboard, or modify the
local Supabase configuration. Anonymous sign-in must be enabled explicitly in
Supabase Auth settings before a future integration task uses the provider.

All tests inject fake builders/clients and make no Supabase network calls.

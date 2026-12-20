# Protected profile API

Task 14 adds `GET /api/v1/profile` and `PATCH /api/v1/profile`. Both routes
depend on `get_request_identity`, so the caller is identified before profile
logic runs. Routes delegate validation and persistence to `ProfileService` and
never access Supabase tables directly.

## Ownership and anonymous users

The service always uses the authenticated caller UUID from the request identity
context. The client cannot supply an owner or profile ID. Anonymous identities
are rejected with `PROFILE_ANONYMOUS_FORBIDDEN`, matching the Task 12 RLS
decision that anonymous JWTs have no profile read or write policy. Profiles are
never silently created, merged, or reassigned.

## Persistence boundary

`packages.domain.profile.ProfileRepository` is the provider-neutral port.
`InMemoryProfileRepository` provides deterministic tests and local composition.
`SupabaseProfileRepository` uses the official `supabase==2.34.3` client with the
publishable key plus the current caller access token in the PostgREST
`Authorization` header. This makes PostgreSQL evaluate `auth.uid()` and RLS for
the caller. It never uses the service-role key and never falls back to memory
when Supabase mode is selected.

The Supabase client is created only when a profile operation executes. Provider
timeouts and unavailable-provider failures are mapped to safe typed HTTP errors.
Raw provider exceptions and credentials are not returned or logged.

## Contract behavior

`GET` returns only `id`, `display_name`, `avatar_url`, `created_at`, and
`updated_at`. `PATCH` accepts only `display_name` and `avatar_url`; unknown
fields, empty names, credential-bearing URLs, and non-HTTP(S) avatar URLs are
rejected. IDs, ownership, timestamps, and security fields are not editable.
Missing profiles return `PROFILE_NOT_FOUND`.

Neither responses nor errors contain access tokens, refresh tokens, cookies,
authorization headers, provider keys, or service-role credentials. Request IDs
are included in safe error responses.

## Future extensions

Future profile fields, workspace membership, administrative access, and profile
creation workflows should extend the domain service and repository contract,
while retaining route-level authentication and separate authorization policies.

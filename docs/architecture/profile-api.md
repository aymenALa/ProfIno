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

`GET` returns only safe display and learner-preference fields plus timestamps;
it never returns the internal profile/user ID. `POST` creates a profile for the
authenticated caller and `PATCH` updates only the declared display and learner
preference fields. Unknown fields, empty names, credential-bearing URLs, and
non-HTTP(S) avatar URLs are rejected. Ownership, timestamps, and security
fields are not editable. Missing profiles return `PROFILE_NOT_FOUND`.

Neither responses nor errors contain access tokens, refresh tokens, cookies,
authorization headers, provider keys, or service-role credentials. Request IDs
are included in safe error responses.

## Future extensions

## Learner onboarding

Phase 3 Task 29 adds bounded learner preferences to the same caller-owned
profile boundary. `POST /api/v1/profile` creates an authenticated caller
profile when needed, `PATCH` updates it, and `GET` returns the safe onboarding
status and preferences. Anonymous sessions remain forbidden. The response does
not expose the internal profile/user ID.

Learner values are normalized preferences only: they are never executable
instructions, never accepted as credentials, and never allowed to override
grounding, ownership, citation, quota, or privacy rules. Educational consumers
must use the bounded `LearnerProfileContext` projection.

Future user-provided API keys require a separate BYOK design with backend-only
handling, encrypted storage or a secret manager, caller-scoped access, masked
frontend status, no logging/return of secrets, and no ability to override
educational safety rules. BYOK is not implemented here.

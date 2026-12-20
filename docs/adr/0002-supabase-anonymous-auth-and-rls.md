# ADR 0002: Supabase Anonymous Auth and RLS Identity Strategy

- **Status:** Accepted
- **Date:** 2026-12-20
- **Scope:** Phase 1, Task 8

## Decision

ProfIno will use Supabase Auth as the hosted identity mechanism. Public/demo visitors will use Supabase Anonymous Auth behind the scenes, without a visible login. Each browser/demo session will receive a distinct Supabase Auth user with a stable UUID and an authenticated JWT. Anonymous users therefore use the `authenticated` database role, while the JWT `is_anonymous` claim distinguishes them from permanent users.

Supabase `auth.uid()` is the authoritative user identity for hosted persistence and Row-Level Security. A client-provided user ID, the current `profino_session` application cookie, an IP address, or a shared guest account is never an authorization authority.

## Public demo identity

- The public demo has no visible login requirement.
- The future hosted flow creates one Supabase Anonymous Auth user per browser/demo session.
- Anonymous records are scoped to that Supabase user UUID and use the authenticated role.
- `auth.jwt()` / a narrowly scoped helper may inspect `is_anonymous` for anonymous-specific limits.
- Anonymous data is temporary and subject to TTL cleanup, quotas, abuse controls, and deletion.
- Anonymous limitations must not be bypassed by broad or permissive policies.

The current Task 7 in-memory session is not yet connected to Supabase Anonymous Auth. It remains a local development/test boundary.

## Permanent identity and workspaces

Permanent users will authenticate through Supabase Auth using an approved sign-in method. Their stable identity is `auth.uid()`, and personal records are scoped to that UUID. Workspace membership is a separate domain relationship: a user may belong to many workspaces, and workspace roles are not encoded by changing the authentication identity.

## Token and cookie handling

The future server-managed Supabase integration will keep access and refresh tokens in secure HttpOnly cookies or an equivalent server-managed session mechanism. It will never expose service-role keys in browser code, and it will never log access tokens, refresh tokens, raw cookie values, or provider credentials.

- Production cookies use `Secure` and an explicit `SameSite` policy.
- Local HTTP development may use `Secure=false` only for local/test configuration.
- Cookie `Path` and lifetime are explicit and environment-configured.
- The publishable/anonymous Supabase key may be public where the client architecture requires it; it is not an authorization secret.
- The service-role key remains backend-only and is never sent to the browser.

The application cookie `profino_session` currently identifies only an in-memory development session. It is useful for local isolation and tests, but it is not sufficient for final Supabase authorization. A future Supabase adapter must bind application behavior to the verified Supabase JWT identity and use RLS as the database enforcement boundary.

## Anonymous-to-permanent upgrade

The future upgrade flow will:

1. Authenticate or link the anonymous user to a permanent identity through Supabase Auth.
2. Verify the current anonymous identity server-side before transferring anything.
3. Transfer or retain records under the correct authenticated `auth.uid()` only after ownership checks.
4. Keep RLS active for both the source and destination records.
5. Refresh or replace stale anonymous access/refresh tokens after identity linking.
6. Reject ambiguous ownership and never perform a silent cross-user merge.

The upgrade must be explicit, auditable, idempotent, and safe to retry. This ADR does not implement linking or data transfer.

## RLS principles

Future policies will follow these rules:

- Explicitly target the database role, normally `to authenticated`.
- Compare ownership with `(select auth.uid())`, not a client-provided ID.
- Use `auth.jwt()` or a secure database helper to distinguish `is_anonymous` users.
- Avoid unsafe branches such as `auth.uid() is null` that accidentally grant access.
- Use restrictive policies where anonymous quotas, retention, or capabilities must remain limited.
- Index columns used by RLS predicates, especially user and workspace ownership columns.
- Add policy tests for anonymous users, permanent users, workspace members, unauthorized users, and service/operator paths.

Representative future policy shape, not migration SQL for this task:

```sql
create policy "users read own records"
on public.some_table
for select to authenticated
using ((select auth.uid()) = user_id);
```

Anonymous-specific policy logic must be layered deliberately and must not weaken the ownership predicate. Service-role access is restricted to trusted backend operations and bypasses RLS only where explicitly justified and audited.

## Consequences

- Hosted demo data gets a real, stable Supabase Auth identity without visible login.
- RLS can enforce ownership at the database boundary rather than trusting application cookies.
- Anonymous cleanup and quotas can be keyed by stable UUIDs.
- Local Task 7 behavior remains useful for tests but is not presented as hosted persistence.
- Supabase Auth, token exchange, adapter persistence, policies, and migrations remain future implementation work.

# ProfIno

ProfIno is a production-oriented foundation for a multilingual AI learning, research, and continuous topic-monitoring companion. The approved architecture is documented in [PHASE_0_ARCHITECTURE_REPORT.md](PHASE_0_ARCHITECTURE_REPORT.md).

## Repository layout

- `apps/web/` — Next.js App Router frontend foundation.
- `apps/api/` — Python 3.12/FastAPI backend foundation.
- `apps/worker/` — reserved background-worker application boundary.
- `packages/` — domain, contracts, configuration, persistence, RAG, graph, provider, tool, skill, voice, observability, and UI boundaries.
- `supabase/` — existing Supabase CLI local configuration; preserve it and do not treat it as the hosted project.
- `infra/` — local Docker and future deployment boundaries.
- `docs/` — architecture, security, operations, and ADR documentation.
- `tests/` — contract, integration, security, and end-to-end test boundaries.

## Development commands

The frontend will run from `apps/web/` with pnpm:

```text
pnpm install
pnpm dev:web
```

The backend will run from `apps/api/` with uv after the Phase 1 Python environment is installed:

```text
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

The API application has not been implemented in Task 1; the command documents the intended foundation entry point only.

The local Supabase stack runs through the existing Supabase CLI configuration and Docker:

```text
supabase start
supabase status
supabase stop
```

Do not run `supabase db reset`, relink, or push commands as part of this task. No hosted Supabase project was modified.

## Task 2 runnable shell commands

Install frontend dependencies from the repository root:

```powershell
pnpm install
```

Start the web shell from the repository root:

```powershell
pnpm dev:web
```

Sync Python dependencies:

```powershell
uv sync --directory apps/api
```

Start the FastAPI shell from the repository root:

```powershell
uv run --directory apps/api uvicorn --app-dir ../.. apps.api.app.main:app --reload --port 8000
```

Check the shell endpoints:

```powershell
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

Run the API tests:

```powershell
uv run --directory apps/api pytest ../../tests/integration/test_api.py
```

The API currently exposes only health/readiness responses. It does not connect to Supabase or expose product features.

## Task 3 configuration

Copy the examples before local development:

```powershell
Copy-Item apps/api/.env.example apps/api/.env
Copy-Item apps/web/.env.example apps/web/.env.local
```

Do not commit those copied files. They are covered by `.gitignore`. Use secret-manager or deployment-environment injection for production values; never place backend secrets in frontend files.

Backend configuration is typed and validated by `apps/api/app/config.py`. It supports `APP_ENV=local`, `APP_ENV=test`, and `APP_ENV=production`.

- Public/browser-safe frontend variables are limited to `NEXT_PUBLIC_APP_URL`, `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`. The frontend does not connect to Supabase yet.
- Backend-only variables include `SUPABASE_SERVICE_ROLE_KEY` and `LLM_PROVIDER_API_KEY`; they must never be exposed to browser code.
- Local and test environments use safe loopback defaults and do not contact Supabase or providers while loading configuration.
- Production configuration requires an API host, non-local CORS origins, Supabase URL, publishable key, and server-side secret key. If LLM configuration is enabled, its provider key is also required.
- Invalid environments, ports, quotas, and missing production values fail during settings construction. Validation messages do not include secret values.

Configuration loading is deterministic and side-effect free. `get_settings()` caches one validated process configuration; tests can call `get_settings.cache_clear()` when they need a fresh environment.

### Future Supabase Auth settings

The hosted identity strategy is locked to Supabase Anonymous Auth for public demo visitors and Supabase Auth for permanent users. Future implementation work will introduce settings for the Supabase Auth issuer/JWKS validation, auth cookie name and lifetime, secure-cookie policy, and anonymous cleanup/quota policy. These settings are documented here now but are not implemented or loaded by the current API.

Supabase access and refresh tokens will be server-managed in secure HttpOnly cookies with explicit SameSite behavior. `auth.uid()` and the JWT `is_anonymous` claim will drive hosted authorization and RLS; `profino_session` remains only an in-memory local/test cookie until the Supabase adapter is wired into a later approved route boundary.

Task 9 adds the provider-neutral `AuthGateway` boundary and a no-network `SupabaseAuthGateway` adapter under `packages/auth/`. It consumes the typed Supabase URL and publishable/anonymous key from backend configuration, never requires the service-role key for anonymous sign-in, and is not wired into public routes yet. Authentication tokens remain internal `SecretStr` values; use the adapter's safe metadata and redaction helpers for logs or future contracts.

Task 10 adds `AUTH_BACKEND=memory|supabase` and a lazy client factory. Memory remains the default for local/test work. Supabase mode requires `SUPABASE_URL` and `SUPABASE_ANON_KEY`, constructs the official client only on first auth use, and fails closed when required values are missing. Public session routes still use the existing in-memory boundary until a later approved task.

Task 11 wires the existing session routes to that provider boundary. Memory mode preserves the `profino_session` cookie. Supabase mode uses HttpOnly `profino_access_token` and `profino_refresh_token` cookies, returns safe identity metadata only, refreshes expired access tokens when possible, and clears credentials on deletion. Automated tests use fake gateways and do not contact Supabase.

## Local-only versus hosted data

Local Supabase containers, local database contents, local storage objects, local CLI state, `.env` files, build output, and test artifacts are local-only. They are not production data and must not be committed.

### Task 12 profile migration

The first durable profile schema is in `supabase/migrations/20261220120000_create_profiles.sql`. Apply it to the local Supabase Docker stack only with `npx supabase db reset` after reviewing the local impact. This task does not push migrations or modify the hosted project.

Later phases will define additional migrations, seed data, application records, vectors, auth records, and storage objects that can be deployed to hosted Supabase PostgreSQL, pgvector, Auth, and Storage under RLS and database policies. Task 12 creates only the local profile migration described above and pushes no data.

## Production constraint

The backend must remain stateless in production. Critical data must live in hosted Supabase or other managed durable services, never on container disk. Configuration and credentials must be supplied through the deployment environment.

## Scope of Task 2

This task creates runnable web and API shells only. Authentication, database access, chat, RAG, agents, voice, monitoring, Graphify installation, 3D visualization, migrations, and deployment are intentionally postponed.

---
trigger: model_decision
description: "Apply whenever designing database schemas, writing SQL migrations, configuring PostgreSQL/pgvector, Supabase Auth, Storage buckets, or Row-Level Security (RLS)."
---

# Supabase & PostgreSQL Database Rules

## 1. Mandatory Row-Level Security (RLS)

- **Enable RLS on every multi-tenant table immediately upon creation** (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY;`).
- Enforce explicit tenant/user isolation policies using `auth.uid() = user_id` (or workspace membership join checks) for `SELECT`, `INSERT`, `UPDATE`, and `DELETE`.
- Never leave user-owned tables unguarded or rely solely on frontend filtering for access control.
- Use `WITH CHECK` on `INSERT`/`UPDATE` policies so callers cannot reassign `user_id` or `workspace_id` to another tenant.
- Configure **Storage bucket RLS policies** explicitly (path-scoped to `{user_id}/...` or `{workspace_id}/...`)—never make private user uploads public by default.
- Restrict `service_role` usage strictly to trusted backend code; never expose it to browsers or unauthenticated routes.

## 2. Schema Design & Versioned Migrations

- Keep schemas **minimal and normalized**; avoid speculative tables, unused columns, or premature multi-region sharding.
- Author all DDL changes as **ordered, versioned SQL migrations** (`001_init.sql`, `002_add_workspaces.sql`, etc.); never mutate live schemas via ad-hoc dashboard edits alone.
- Use **expand-and-contract** for breaking column or type changes:
  1. Add new column/table (nullable or with safe default).
  2. Dual-write / backfill and switch application reads.
  3. Drop legacy column/table in a later migration after verification.
- Create indexes on live tables with **`CREATE INDEX CONCURRENTLY`** (outside explicit transactions where required) to avoid blocking writes.
- Use explicit foreign keys with intentional `ON DELETE` behavior (`CASCADE`, `RESTRICT`, or `SET NULL`), plus `created_at` / `updated_at` timestamps (`timestamptz`).

## 3. Binary & Vector Storage Discipline

- **Never store large binaries** (PDFs, audio/video, images, serialized `graph.json`) inside Postgres `bytea`, `text`, or `jsonb` columns.
- Store binaries in **Supabase Storage** (or S3-compatible object storage) and persist only the storage path, MIME type, byte size, and **SHA-256 content hash** in Postgres.
- Use the SHA-256 hash to deduplicate re-uploads and skip redundant chunking/embedding work.
- For `pgvector`, size embedding columns to match the configured embedding model dimension (driven by config/env, never hardcoded in rules) and create an appropriate index (e.g., HNSW/IVFFlat) once row counts justify it.

## 4. Workspace Scoping & Portfolio Demo Auth

- Enforce **strict workspace/memory scoping** on every table and vector/hybrid search RPC: always filter by `user_id` and `workspace_id` so context never leaks across workspaces.
- For public portfolio demos on free tiers (where built-in SMTP has strict rate limits), provide **seeded demo accounts or clean one-click demo auth** with isolated, resettable demo workspaces and tight per-demo quotas.
- Keep seed scripts idempotent and credential-free in version control (read demo passwords/keys from env or runtime generation).

## 5. Verification Before Applying

- Review every migration for missing `ENABLE ROW LEVEL SECURITY`, missing `WITH CHECK`, destructive `DROP` statements, and unindexed foreign keys.
- Test cross-user access denial (User A cannot read, update, delete, or download User B's rows or Storage objects).
- **Never apply remote/production migrations** without explicit user approval in the current turn.

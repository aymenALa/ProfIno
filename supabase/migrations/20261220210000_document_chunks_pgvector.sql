-- ProfIno document chunk and embedding persistence foundation.
-- The initial vector dimension is fixed at 32; application configuration must match it.
-- This migration is intentionally local/development-only until separately authorized for hosted deployment.

create extension if not exists vector with schema extensions;

-- Required by the composite foreign key below: a chunk owner must be the document owner.
alter table public.documents
  add constraint documents_id_owner_key unique (id, owner_id);

create table if not exists public.document_chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null,
  owner_id uuid not null references auth.users(id) on delete cascade,
  chunk_key text not null,
  ordinal integer not null,
  content text not null,
  content_hash text not null,
  page_number integer,
  section_heading text,
  start_offset integer,
  end_offset integer,
  source_format text,
  embedding_model text,
  embedding_dimension integer,
  embedding extensions.vector(32),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint document_chunks_document_owner_fkey
    foreign key (document_id, owner_id)
    references public.documents(id, owner_id)
    on delete cascade,
  constraint document_chunks_key_check
    check (char_length(btrim(chunk_key)) between 1 and 128),
  constraint document_chunks_ordinal_check
    check (ordinal >= 0),
  constraint document_chunks_content_check
    check (char_length(content) between 1 and 4000),
  constraint document_chunks_hash_check
    check (content_hash ~ '^[0-9a-f]{64}$'),
  constraint document_chunks_page_check
    check (page_number is null or page_number >= 1),
  constraint document_chunks_offsets_check
    check (
      (start_offset is null and end_offset is null)
      or (
        start_offset is not null
        and end_offset is not null
        and start_offset >= 0
        and end_offset >= start_offset
      )
    ),
  constraint document_chunks_section_check
    check (section_heading is null or char_length(section_heading) between 1 and 512),
  constraint document_chunks_metadata_object_check
    check (jsonb_typeof(metadata) = 'object'),
  constraint document_chunks_embedding_consistency_check
    check (
      (embedding is null and embedding_model is null and embedding_dimension is null)
      or (
        embedding is not null
        and embedding_model is not null
        and char_length(btrim(embedding_model)) between 1 and 128
        and embedding_dimension = 32
      )
    ),
  constraint document_chunks_embedding_dimension_check
    check (embedding is null or embedding_dimension = 32),
  constraint document_chunks_document_ordinal_key unique (document_id, ordinal),
  constraint document_chunks_document_hash_key unique (document_id, content_hash)
);

comment on table public.document_chunks is
  'User-owned extracted document chunks and optional fixed-dimension embeddings.';
comment on column public.document_chunks.embedding is
  'Optional pgvector value with the fixed initial dimension of 32; no provider credential material is stored.';
comment on column public.document_chunks.owner_id is
  'Must match the parent document owner through the composite foreign key.';

create index if not exists document_chunks_owner_document_ordinal_idx
  on public.document_chunks (owner_id, document_id, ordinal);

create index if not exists document_chunks_content_hash_idx
  on public.document_chunks (content_hash);

create index if not exists document_chunks_source_page_idx
  on public.document_chunks (source_format, page_number)
  where page_number is not null;

create index if not exists document_chunks_embedding_cosine_idx
  on public.document_chunks using hnsw (embedding extensions.vector_cosine_ops)
  where embedding is not null;

create or replace function public.set_document_chunks_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists document_chunks_set_updated_at on public.document_chunks;
create trigger document_chunks_set_updated_at
  before update on public.document_chunks
  for each row execute function public.set_document_chunks_updated_at();

alter table public.document_chunks enable row level security;

drop policy if exists document_chunks_select_own on public.document_chunks;
create policy document_chunks_select_own
  on public.document_chunks
  for select
  to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists document_chunks_insert_own on public.document_chunks;
create policy document_chunks_insert_own
  on public.document_chunks
  for insert
  to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists document_chunks_update_own on public.document_chunks;
create policy document_chunks_update_own
  on public.document_chunks
  for update
  to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists document_chunks_delete_own on public.document_chunks;
create policy document_chunks_delete_own
  on public.document_chunks
  for delete
  to authenticated
  using ((select auth.uid()) = owner_id);

grant select, insert, update, delete
on table public.document_chunks
to authenticated;

-- Supabase local auto-exposure can pre-grant public tables; make the intended
-- boundary explicit even when auto_expose_new_tables is enabled.
revoke all on table public.document_chunks from anon;
revoke all on table public.document_chunks from public;

-- ProfIno document metadata and ownership foundation.
-- Raw document content belongs in a future storage integration, not this table.

create table if not exists public.documents (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  conversation_id uuid references public.conversations(id) on delete set null,
  original_filename text not null,
  storage_path text,
  content_type text not null,
  size_bytes bigint not null,
  checksum_sha256 text,
  status text not null default 'uploaded',
  source_type text not null default 'upload',
  page_count integer,
  error_code text,
  error_message text,
  expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  metadata jsonb not null default '{}'::jsonb,
  constraint documents_filename_check
    check (char_length(btrim(original_filename)) between 1 and 255),
  constraint documents_content_type_check
    check (char_length(btrim(content_type)) between 1 and 255),
  constraint documents_size_check
    check (size_bytes between 0 and 104857600),
  constraint documents_checksum_sha256_check
    check (checksum_sha256 is null or checksum_sha256 ~ '^[0-9a-fA-F]{64}$'),
  constraint documents_status_check
    check (status in ('uploaded', 'processing', 'ready', 'failed', 'deleted')),
  constraint documents_source_type_check
    check (source_type in ('upload', 'import')),
  constraint documents_page_count_check
    check (page_count is null or page_count between 1 and 100000),
  constraint documents_error_code_check
    check (error_code is null or char_length(error_code) between 1 and 128),
  constraint documents_error_message_check
    check (error_message is null or char_length(error_message) between 1 and 2000),
  constraint documents_metadata_object_check
    check (jsonb_typeof(metadata) = 'object'),
  constraint documents_storage_path_check
    check (
      storage_path is null
      or (
        char_length(storage_path) between 1 and 1024
        and storage_path !~ '(^|/)\.\.(/|$)'
        and storage_path !~ '(^/|^[A-Za-z]:[\\/])'
      )
    )
);

comment on table public.documents is
  'User-owned document metadata and lifecycle state; raw content is stored elsewhere.';
comment on column public.documents.owner_id is
  'Supabase Auth user ID from auth.uid(); ownership is enforced by RLS.';
comment on column public.documents.storage_path is
  'Future storage object path; it is metadata only and is not document content.';
comment on column public.documents.expires_at is
  'Optional retention boundary for future cleanup; no automatic cleanup runs yet.';
comment on column public.documents.status is
  'Lifecycle state: uploaded, processing, ready, failed, or deleted.';
comment on column public.documents.source_type is
  'Ingestion origin: upload or import.';

create index if not exists documents_owner_created_at_idx
  on public.documents (owner_id, created_at desc);

create index if not exists documents_owner_status_idx
  on public.documents (owner_id, status);

create index if not exists documents_conversation_created_at_idx
  on public.documents (conversation_id, created_at desc)
  where conversation_id is not null;

create index if not exists documents_checksum_sha256_idx
  on public.documents (checksum_sha256)
  where checksum_sha256 is not null;

create or replace function public.set_documents_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists documents_set_updated_at on public.documents;
create trigger documents_set_updated_at
  before update on public.documents
  for each row execute function public.set_documents_updated_at();

alter table public.documents enable row level security;

drop policy if exists documents_select_own on public.documents;
create policy documents_select_own
  on public.documents
  for select
  to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists documents_insert_own on public.documents;
create policy documents_insert_own
  on public.documents
  for insert
  to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists documents_update_own on public.documents;
create policy documents_update_own
  on public.documents
  for update
  to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists documents_delete_own on public.documents;
create policy documents_delete_own
  on public.documents
  for delete
  to authenticated
  using ((select auth.uid()) = owner_id);

grant select, insert, update, delete
on table public.documents
to authenticated;

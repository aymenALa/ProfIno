-- ProfIno local-only hybrid retrieval support.
-- This migration is not authorized for hosted deployment by Task 10.

alter table public.document_chunks
  add column if not exists search_vector tsvector
  generated always as (to_tsvector('simple'::regconfig, content)) stored;

create index if not exists document_chunks_search_vector_idx
  on public.document_chunks using gin (search_vector);

create or replace function public.search_document_chunks_keyword(
  query_text text,
  match_owner_id uuid,
  match_count integer default 10,
  match_document_ids uuid[] default '{}',
  match_conversation_id uuid default null,
  match_status text default null,
  match_source_type text default null
)
returns table (
  id uuid,
  document_id uuid,
  chunk_key text,
  ordinal integer,
  content text,
  content_hash text,
  page_number integer,
  section_heading text,
  start_offset integer,
  end_offset integer,
  source_format text,
  keyword_score real
)
language sql
stable
security invoker
set search_path = public
as $$
  select
    chunks.id,
    chunks.document_id,
    chunks.chunk_key,
    chunks.ordinal,
    chunks.content,
    chunks.content_hash,
    chunks.page_number,
    chunks.section_heading,
    chunks.start_offset,
    chunks.end_offset,
    chunks.source_format,
    ts_rank(chunks.search_vector, websearch_to_tsquery('simple'::regconfig, query_text))::real as keyword_score
  from public.document_chunks as chunks
  join public.documents as documents on documents.id = chunks.document_id
  where chunks.owner_id = match_owner_id
    and chunks.search_vector @@ websearch_to_tsquery('simple'::regconfig, query_text)
    and (cardinality(match_document_ids) = 0 or chunks.document_id = any(match_document_ids))
    and (match_conversation_id is null or documents.conversation_id = match_conversation_id)
    and (match_status is null or documents.status = match_status)
    and (match_source_type is null or documents.source_type = match_source_type)
  order by keyword_score desc, chunks.document_id, chunks.ordinal
  limit least(greatest(match_count, 1), 50);
$$;

create or replace function public.match_document_chunks(
  query_embedding extensions.vector(32),
  match_owner_id uuid,
  match_count integer default 10,
  match_document_ids uuid[] default '{}',
  match_conversation_id uuid default null,
  match_status text default null,
  match_source_type text default null
)
returns table (
  id uuid,
  document_id uuid,
  chunk_key text,
  ordinal integer,
  content text,
  content_hash text,
  page_number integer,
  section_heading text,
  start_offset integer,
  end_offset integer,
  source_format text,
  similarity real
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
  select
    chunks.id,
    chunks.document_id,
    chunks.chunk_key,
    chunks.ordinal,
    chunks.content,
    chunks.content_hash,
    chunks.page_number,
    chunks.section_heading,
    chunks.start_offset,
    chunks.end_offset,
    chunks.source_format,
    (1 - (chunks.embedding <=> query_embedding))::real as similarity
  from public.document_chunks as chunks
  join public.documents as documents on documents.id = chunks.document_id
  where chunks.owner_id = match_owner_id
    and chunks.embedding is not null
    and (cardinality(match_document_ids) = 0 or chunks.document_id = any(match_document_ids))
    and (match_conversation_id is null or documents.conversation_id = match_conversation_id)
    and (match_status is null or documents.status = match_status)
    and (match_source_type is null or documents.source_type = match_source_type)
  order by chunks.embedding <=> query_embedding, chunks.document_id, chunks.ordinal
  limit least(greatest(match_count, 1), 50);
$$;

revoke all on function public.search_document_chunks_keyword(text, uuid, integer, uuid[], uuid, text, text) from public;
revoke all on function public.search_document_chunks_keyword(text, uuid, integer, uuid[], uuid, text, text) from anon;
grant execute on function public.search_document_chunks_keyword(text, uuid, integer, uuid[], uuid, text, text) to authenticated;
revoke all on function public.match_document_chunks(extensions.vector, uuid, integer, uuid[], uuid, text, text) from public;
revoke all on function public.match_document_chunks(extensions.vector, uuid, integer, uuid[], uuid, text, text) from anon;
grant execute on function public.match_document_chunks(extensions.vector, uuid, integer, uuid[], uuid, text, text) to authenticated;

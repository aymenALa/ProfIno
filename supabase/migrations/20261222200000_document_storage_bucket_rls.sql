-- ProfIno private document storage bucket and caller-scoped Storage RLS.
-- Raw document objects use: documents/{owner-auth-uuid}/{document-uuid}.{extension}

insert into storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
values (
  'profino-local',
  'profino-local',
  false,
  104857600,
  array[
    'application/pdf',
    'text/plain',
    'text/markdown',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
  ]::text[]
)
on conflict (id) do update set
  name = excluded.name,
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists profino_documents_storage_insert on storage.objects;
create policy profino_documents_storage_insert
  on storage.objects
  for insert
  to authenticated
  with check (
    bucket_id = 'profino-local'
    and array_length(storage.foldername(name), 1) = 2
    and (storage.foldername(name))[1] = 'documents'
    and (storage.foldername(name))[2] = (select auth.uid()::text)
    and storage.filename(name) <> ''
    and name !~ '(^|/)\.\.(/|$)'
  );

drop policy if exists profino_documents_storage_select on storage.objects;
create policy profino_documents_storage_select
  on storage.objects
  for select
  to authenticated
  using (
    bucket_id = 'profino-local'
    and array_length(storage.foldername(name), 1) = 2
    and (storage.foldername(name))[1] = 'documents'
    and (storage.foldername(name))[2] = (select auth.uid()::text)
    and storage.filename(name) <> ''
    and name !~ '(^|/)\.\.(/|$)'
  );

drop policy if exists profino_documents_storage_delete on storage.objects;
create policy profino_documents_storage_delete
  on storage.objects
  for delete
  to authenticated
  using (
    bucket_id = 'profino-local'
    and array_length(storage.foldername(name), 1) = 2
    and (storage.foldername(name))[1] = 'documents'
    and (storage.foldername(name))[2] = (select auth.uid()::text)
    and storage.filename(name) <> ''
    and name !~ '(^|/)\.\.(/|$)'
  );

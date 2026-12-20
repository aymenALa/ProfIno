grant usage on schema public to authenticated;

grant select, update
on table public.profiles
to authenticated;

grant select, insert, update, delete
on table public.conversations
to authenticated;

grant select, insert
on table public.messages
to authenticated;

-- Teacher rows are created only when an administrator approves a request (017).
-- Without this, any signed-in user could insert their own teacher row through
-- PostgREST and skip that check. Deploy the API first.
begin;

revoke insert on table public.teachers from public, anon, authenticated;

commit;

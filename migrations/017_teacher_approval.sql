-- New teachers wait in teacher_requests until an administrator approves them.
-- They get no row in public.teachers before that, so every existing policy and
-- function that checks for a teacher keeps refusing them.
begin;

create table if not exists public.teacher_requests (
  auth_user_id uuid primary key references auth.users(id) on delete cascade,
  email text not null,
  username text not null unique,
  password text not null, -- Argon2id hash
  name text not null,
  requested_at timestamptz not null default now()
);

-- No policies: only the API's service role can read or write requests.
alter table public.teacher_requests enable row level security;
revoke all on table public.teacher_requests from public, anon, authenticated;
grant select, insert, update, delete on table public.teacher_requests to service_role;

alter table public.teachers add column if not exists email text;

-- One statement, so a failed insert (such as a taken username) keeps the request.
create or replace function public.approve_teacher(p_auth_user_id uuid)
returns text
language sql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
  with approved as (
    delete from public.teacher_requests
     where auth_user_id = p_auth_user_id
    returning auth_user_id, email, username, password, name
  )
  insert into public.teachers (auth_user_id, email, username, password, name)
  select auth_user_id, email, username, password, name from approved
  returning email;
$$;

revoke all on function public.approve_teacher(uuid) from public, anon, authenticated;
grant execute on function public.approve_teacher(uuid) to service_role;

commit;

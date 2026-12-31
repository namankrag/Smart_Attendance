-- 1. Teachers can create subjects. The old rule looked the new row up in
--    subjects before it existed, so every insert was refused.
-- 2. Signed-in users can add audit_log rows about their own actions. The table
--    had row level security but no insert rule, so every row was lost.
-- 3. Reading face templates for a class scan is recorded in audit_log.
-- 4. Saving the same attendance report twice stores one class, not two.
-- Requires migrations 008, 018 and 019. The app version before this one keeps
-- working after it is applied, so apply it before deploying.
begin;

-- Same rule as teacher_owns_subject (MFA session and ownership), but read from
-- the row itself. RLS on teachers limits the subquery to the caller's own row.
drop policy if exists subjects_teacher_own on public.subjects;
create policy subjects_teacher_own on public.subjects
  for all to authenticated
  using (
    (select auth.jwt()->>'aal') = 'aal2'
    and teacher_id in (
      select t.teacher_id from public.teachers t where t.auth_user_id = (select auth.uid())
    )
  );

-- Insert only: nobody signed in can read, change or delete audit rows.
drop policy if exists audit_log_own_insert on public.audit_log;
create policy audit_log_own_insert on public.audit_log
  for insert to authenticated
  with check (
    actor_id in (
      select s.student_id from public.students s where s.auth_user_id = (select auth.uid())
    )
    or actor_id in (
      select t.teacher_id from public.teachers t where t.auth_user_id = (select auth.uid())
    )
  );

-- As in 019, plus the audit rows. Written here so that no caller can skip them.
create or replace function public.get_class_face_templates(p_student_ids uuid[])
returns table (student_id uuid, face_embedding jsonb)
language sql
volatile
security definer
set search_path = pg_catalog, public, pg_temp
as $$
  with templates as (
    select s.student_id, to_jsonb(s.face_embedding) as face_embedding
      from public.students s
     where s.student_id = any(p_student_ids)
       and public.teacher_teaches_student(s.student_id)
  ), logged as (
    insert into public.audit_log (actor_id, action, table_name, record_id, details)
    select t.teacher_id, 'template_access', 'students', x.student_id,
           '{"template_kind": "face", "access": "class_scan_load"}'::jsonb
      from templates x
      join public.teachers t on t.auth_user_id = auth.uid()
     where jsonb_typeof(x.face_embedding) = 'array'
  )
  select x.student_id, x.face_embedding from templates x;
$$;

-- As in 018, plus p_session_id. Dropped first: a second version with another
-- argument list would leave the API unable to tell the two apart.
drop function if exists public.save_attendance_session(uuid, text, jsonb);
create or replace function public.save_attendance_session(
  p_subject_id uuid,
  p_method text,
  p_records jsonb,
  p_session_id uuid default null
)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public, pg_temp
as $$
declare
  v_session public.attendance_sessions%rowtype;
begin
  if not public.teacher_owns_subject(p_subject_id) then
    raise exception 'not authorized for this subject' using errcode = '42501';
  end if;
  if coalesce(jsonb_array_length(p_records), 0) = 0 then
    raise exception 'attendance records are required' using errcode = '22023';
  end if;

  insert into public.attendance_sessions (session_id, subject_id, teacher_id, method)
  select coalesce(p_session_id, gen_random_uuid()), s.subject_id, s.teacher_id, p_method
    from public.subjects s
   where s.subject_id = p_subject_id
  on conflict (session_id) do nothing
  returning * into v_session;

  if not found then
    -- This report was saved before and only the reply was lost.
    select * into v_session
      from public.attendance_sessions
     where session_id = p_session_id and subject_id = p_subject_id;
    if not found then
      raise exception 'not authorized for this session' using errcode = '42501';
    end if;
    return to_jsonb(v_session);
  end if;

  insert into public.attendance_logs
    (session_id, student_id, subject_id, "timestamp", is_present, method, confidence)
  select v_session.session_id, r.student_id, p_subject_id, v_session.started_at,
         r.is_present, p_method, r.confidence
    from jsonb_to_recordset(p_records)
      as r(student_id uuid, is_present boolean, confidence double precision);

  return to_jsonb(v_session);
end;
$$;

revoke all on function public.save_attendance_session(uuid, text, jsonb, uuid) from public, anon;
grant execute on function public.save_attendance_session(uuid, text, jsonb, uuid) to authenticated;

commit;

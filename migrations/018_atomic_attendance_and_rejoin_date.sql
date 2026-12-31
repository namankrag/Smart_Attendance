-- 1. Save a class session and its records together, or not at all. As two
--    calls, a failed second write left an empty session that marked the whole
--    class absent.
-- 2. A student who leaves a subject and joins again keeps the original start
--    date. The new date hid every earlier absence from v_attendance_percentages.
-- Additive: apply it before deploying the app version that calls it.
begin;

-- Security invoker: the caller's own RLS policies still apply to both inserts.
create or replace function public.save_attendance_session(
  p_subject_id uuid,
  p_method text,
  p_records jsonb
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

  insert into public.attendance_sessions (subject_id, teacher_id, method)
  select s.subject_id, s.teacher_id, p_method
    from public.subjects s
   where s.subject_id = p_subject_id
  returning * into v_session;

  insert into public.attendance_logs
    (session_id, student_id, subject_id, "timestamp", is_present, method, confidence)
  select v_session.session_id, r.student_id, p_subject_id, v_session.started_at,
         r.is_present, p_method, r.confidence
    from jsonb_to_recordset(p_records)
      as r(student_id uuid, is_present boolean, confidence double precision);

  return to_jsonb(v_session);
end;
$$;

revoke all on function public.save_attendance_session(uuid, text, jsonb) from public, anon;
grant execute on function public.save_attendance_session(uuid, text, jsonb) to authenticated;

-- A trigger, so every way of enrolling (join code, USN, teacher) is covered.
create or replace function public.keep_first_enrollment_date()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
  select least(new.enrolled_at, min(s.started_at)) into new.enrolled_at
    from public.attendance_logs al
    join public.attendance_sessions s on s.session_id = al.session_id
   where al.student_id = new.student_id
     and al.subject_id = new.subject_id;
  return new;
end;
$$;

drop trigger if exists keep_first_enrollment_date on public.subject_students;
create trigger keep_first_enrollment_date
  before insert on public.subject_students
  for each row execute function public.keep_first_enrollment_date();

-- Repair students who already left and rejoined (same rule as migration 006).
update public.subject_students ss
   set enrolled_at = history.first_session_at
  from (
    select al.student_id, al.subject_id, min(s.started_at) as first_session_at
      from public.attendance_logs al
      join public.attendance_sessions s on s.session_id = al.session_id
     group by al.student_id, al.subject_id
  ) history
 where ss.student_id = history.student_id
   and ss.subject_id = history.subject_id
   and history.first_session_at < ss.enrolled_at;

commit;

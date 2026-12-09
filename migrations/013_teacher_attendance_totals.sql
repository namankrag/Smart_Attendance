-- Records page totals in one round trip.
--
-- The Records page used to make 2 + N calls for its summary tiles: two
-- attendance_logs counts (all, present) and one v_session_counts lookup per
-- subject. This function returns all three totals from one query.
--
-- SECURITY INVOKER: the caller's RLS applies exactly as it did to those
-- direct queries, so a teacher still only counts rows they can already read
-- (and teacher reads still require aal2, migration 008). No new access.
begin;

create or replace function public.teacher_attendance_totals(
  p_teacher_id uuid,
  p_subject_id uuid default null
)
returns table (
  total_logs bigint,
  total_present bigint,
  total_sessions bigint
)
language sql
stable
security invoker
set search_path = pg_catalog, public, pg_temp
as $$
  select
    (select count(*)
       from public.attendance_logs a
       join public.subjects s on s.subject_id = a.subject_id
      where s.teacher_id = p_teacher_id
        and (p_subject_id is null or a.subject_id = p_subject_id)),
    (select count(*)
       from public.attendance_logs a
       join public.subjects s on s.subject_id = a.subject_id
      where s.teacher_id = p_teacher_id
        and a.is_present
        and (p_subject_id is null or a.subject_id = p_subject_id)),
    (select count(*)
       from public.attendance_sessions x
       join public.subjects s on s.subject_id = x.subject_id
      where s.teacher_id = p_teacher_id
        and (p_subject_id is null or x.subject_id = p_subject_id));
$$;

revoke all on function public.teacher_attendance_totals(uuid, uuid) from public, anon;
grant execute on function public.teacher_attendance_totals(uuid, uuid) to authenticated;

commit;

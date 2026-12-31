-- Low-attendance emails and the admin dashboard.
--
-- Both functions are SECURITY DEFINER and read across RLS (student emails,
-- school-wide totals), so only service_role may run them. The API checks the
-- caller first: subject ownership + MFA, or ADMIN_EMAILS + MFA.
begin;

create or replace function public.low_attendance_recipients(
  p_subject_id uuid,
  p_threshold numeric
)
returns table (
  student_id uuid,
  student_name text,
  email text,
  present_classes bigint,
  total_classes bigint,
  attendance_pct numeric,
  recently_emailed boolean
)
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
  select v.student_id, s.name::text, u.email::text,
         v.present_classes, v.total_classes, v.attendance_pct,
         exists (
           select 1 from public.audit_log a
            where a.action = 'low_attendance_email'
              and a.record_id = v.student_id
              and a.details->>'subject_id' = p_subject_id::text
              and a.created_at > now() - interval '24 hours'
         )
    from public.v_attendance_percentages v
    join public.students s on s.student_id = v.student_id
    left join auth.users u on u.id = s.auth_user_id
   where v.subject_id = p_subject_id
     and v.attendance_pct < p_threshold
   order by v.student_id;
$$;

create index if not exists idx_audit_log_low_attendance_email
  on public.audit_log (record_id, created_at desc)
  where action = 'low_attendance_email';

-- Totals only: no student is named or identifiable in the result.
create or replace function public.admin_analytics(p_threshold numeric)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
  with enrolled as (
    select subject_id, count(*) as students,
           count(*) filter (where attendance_pct < p_threshold) as low
      from public.v_attendance_percentages group by subject_id
  ), held as (
    select subject_id, count(*) as classes
      from public.attendance_sessions group by subject_id
  ), marked as (
    select subject_id, count(*) as total, count(*) filter (where is_present) as present
      from public.attendance_logs group by subject_id
  ), weekly as (
    -- Monday-start weeks in UTC. Empty weeks stay as null, not 0%.
    select w.week::date as week,
           round(100.0 * count(*) filter (where a.is_present) / nullif(count(a.id), 0), 1) as pct,
           count(distinct a.session_id) as classes
      from generate_series(
             date_trunc('week', now() at time zone 'utc') - interval '11 weeks',
             date_trunc('week', now() at time zone 'utc'),
             interval '1 week') as w(week)
      left join public.attendance_logs a
        on a.timestamp >= w.week at time zone 'utc'
       and a.timestamp < (w.week + interval '1 week') at time zone 'utc'
     group by w.week
  )
  select jsonb_build_object(
    'students', (select count(*) from public.students),
    'teachers', (select count(*) from public.teachers),
    'classes', (select count(*) from public.attendance_sessions),
    'attendance_pct', (select round(100.0 * sum(present) / nullif(sum(total), 0), 1) from marked),
    'weekly', (select jsonb_agg(to_jsonb(weekly) order by week) from weekly),
    'subjects', (
      select coalesce(jsonb_agg(jsonb_build_object(
               'code', s.subject_code,
               'name', s.name,
               'section', s.section,
               'teacher', t.name,
               'students', coalesce(e.students, 0),
               'classes', coalesce(h.classes, 0),
               'attendance_pct', round(100.0 * m.present / nullif(m.total, 0), 1),
               'low_students', coalesce(e.low, 0)
             ) order by s.subject_code, s.section), '[]'::jsonb)
        from public.subjects s
        left join public.teachers t on t.teacher_id = s.teacher_id
        left join enrolled e on e.subject_id = s.subject_id
        left join held h on h.subject_id = s.subject_id
        left join marked m on m.subject_id = s.subject_id)
  );
$$;

revoke all on function public.low_attendance_recipients(uuid, numeric)
  from public, anon, authenticated;
revoke all on function public.admin_analytics(numeric) from public, anon, authenticated;
grant execute on function public.low_attendance_recipients(uuid, numeric) to service_role;
grant execute on function public.admin_analytics(numeric) to service_role;

commit;

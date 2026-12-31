-- SECURITY DEFINER with no caller check: it returned any student's attendance
-- to anyone holding the anon key. Nothing calls it; the app reads the
-- v_attendance_percentages view, where the caller's RLS applies.
begin;

drop function if exists public.attendance_percentage(uuid, uuid);

commit;

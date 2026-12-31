-- Face templates for a whole class in one call. Scanning a class photo made one
-- get_authorized_student_profile call per student.
-- Requires migrations 007 and 008. Same rule as 007 for teachers: an MFA (aal2)
-- session, and only students enrolled in a subject the teacher owns
-- (teacher_teaches_student checks both). Other ids are left out of the result.
begin;

create or replace function public.get_class_face_templates(p_student_ids uuid[])
returns table (student_id uuid, face_embedding jsonb)
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
  select s.student_id, to_jsonb(s.face_embedding)
    from public.students s
   where s.student_id = any(p_student_ids)
     and public.teacher_teaches_student(s.student_id);
$$;

revoke all on function public.get_class_face_templates(uuid[]) from public, anon;
grant execute on function public.get_class_face_templates(uuid[]) to authenticated;

commit;

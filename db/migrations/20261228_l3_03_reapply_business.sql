begin;

create function public.nook_reapply_business(
  p_business_id bigint,
  p_owner_id uuid,
  p_business_number text,
  p_representative_name text,
  p_opening_date date default null
)
returns jsonb
language plpgsql
security invoker
set search_path to ''
as $function$
declare
  v_owner uuid;
  v_status text;
  v_attempt integer;
begin
  select owner_id, verification_status into v_owner, v_status
    from public.business_profiles
   where id = p_business_id
     for update;
  if not found then
    return jsonb_build_object('result', 'not_found');
  end if;
  if v_owner is distinct from p_owner_id then
    return jsonb_build_object('result', 'forbidden');
  end if;
  if v_status is distinct from 'rejected' then
    return jsonb_build_object('result', 'invalid_state');
  end if;

  update public.business_profiles
     set business_number = p_business_number,
         representative_name = p_representative_name,
         opening_date = coalesce(p_opening_date, opening_date),
         verification_status = 'pending',
         verified_at = null,
         updated_at = now()
   where id = p_business_id;

  select coalesce(max(attempt_no), 0) + 1 into v_attempt
    from public.business_verifications
   where business_id = p_business_id;

  insert into public.business_verifications (business_id, attempt_no)
  values (p_business_id, v_attempt);

  return jsonb_build_object('result', 'ok');
end;
$function$;

revoke all on function public.nook_reapply_business(bigint, uuid, text, text, date)
  from public, anon, authenticated;
grant execute on function public.nook_reapply_business(bigint, uuid, text, text, date)
  to service_role;

commit;

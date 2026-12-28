begin;

create function public.nook_decide_business_verification(
  p_business_id bigint,
  p_admin_id uuid,
  p_decision text,
  p_reason text default null
)
returns jsonb
language plpgsql
security invoker
set search_path to ''
as $function$
declare
  v_status text;
  v_row_id bigint;
  v_now timestamptz := now();
begin
  if p_decision is null or p_decision not in ('approved', 'rejected') then
    raise exception 'invalid decision';
  end if;

  select verification_status into v_status
    from public.business_profiles
   where id = p_business_id
     for update;
  if not found then
    return jsonb_build_object('result', 'not_found');
  end if;
  if v_status is distinct from 'pending' then
    return jsonb_build_object('result', 'invalid_state');
  end if;

  select id into v_row_id
    from public.business_verifications
   where business_id = p_business_id and decision is null
   order by attempt_no desc
   limit 1;
  if not found then
    return jsonb_build_object('result', 'invalid_state');
  end if;

  update public.business_verifications
     set decision = p_decision,
         decided_by = p_admin_id,
         decided_at = v_now,
         reject_reason = case when p_decision = 'rejected' then p_reason end
   where id = v_row_id;

  update public.business_profiles
     set verification_status = case when p_decision = 'approved' then 'verified' else 'rejected' end,
         verified_at = case when p_decision = 'approved' then v_now end,
         updated_at = v_now
   where id = p_business_id;

  return jsonb_build_object('result', 'ok', 'decided_at', v_now);
end;
$function$;

revoke all on function public.nook_decide_business_verification(bigint, uuid, text, text)
  from public, anon, authenticated;
grant execute on function public.nook_decide_business_verification(bigint, uuid, text, text)
  to service_role;

commit;

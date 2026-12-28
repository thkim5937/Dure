-- L3-01: atomic business application (business row + first verification row)
begin;

create function public.nook_register_business(
  p_owner_id uuid,
  p_business_number text,
  p_representative_name text,
  p_business_name text,
  p_category text,
  p_opening_date date default null
)
returns bigint
language plpgsql
security invoker
set search_path to ''
as $function$
declare
  v_business_id bigint;
begin
  insert into public.business_profiles
    (owner_id, business_number, representative_name, business_name, category, opening_date, verification_status)
  values
    (p_owner_id, p_business_number, p_representative_name, p_business_name, p_category, p_opening_date, 'pending')
  returning id into v_business_id;

  insert into public.business_verifications (business_id, attempt_no)
  values (v_business_id, 1);

  return v_business_id;
end;
$function$;

revoke all on function public.nook_register_business(uuid, text, text, text, text, date)
  from public, anon, authenticated;
grant execute on function public.nook_register_business(uuid, text, text, text, text, date)
  to service_role;

commit;

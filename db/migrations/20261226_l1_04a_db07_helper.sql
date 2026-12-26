-- L1-04 step 2: helper for "my businesses", storage policies without owner_id, DB-07
begin;

create function public.my_business_ids()
returns setof bigint
language sql stable security definer set search_path to ''
as $function$
  select id from public.business_profiles where owner_id = auth.uid() order by id;
$function$;

revoke all on function public.my_business_ids() from public, anon, authenticated, service_role;
grant execute on function public.my_business_ids() to authenticated;

alter policy nook_business_photo_storage_select on storage.objects
  using (
    bucket_id = 'business-photos'
    and case when name ~ '^[0-9]+/[^/]+$' and (storage.foldername(name))[1] ~ '^[0-9]{1,18}$'
             then public.user_owns_business(((storage.foldername(name))[1])::bigint)
             else false end
  );

alter policy nook_business_photo_storage_insert on storage.objects
  with check (
    bucket_id = 'business-photos'
    and case when name ~ '^[0-9]+/[^/]+$' and (storage.foldername(name))[1] ~ '^[0-9]{1,18}$'
             then public.user_owns_business(((storage.foldername(name))[1])::bigint)
             else false end
  );

alter policy nook_business_photo_storage_update on storage.objects
  using (
    bucket_id = 'business-photos'
    and case when name ~ '^[0-9]+/[^/]+$' and (storage.foldername(name))[1] ~ '^[0-9]{1,18}$'
             then public.user_owns_business(((storage.foldername(name))[1])::bigint)
             else false end
  )
  with check (
    bucket_id = 'business-photos'
    and case when name ~ '^[0-9]+/[^/]+$' and (storage.foldername(name))[1] ~ '^[0-9]{1,18}$'
             then public.user_owns_business(((storage.foldername(name))[1])::bigint)
             else false end
  );

alter policy nook_business_photo_storage_delete on storage.objects
  using (
    bucket_id = 'business-photos'
    and case when name ~ '^[0-9]+/[^/]+$' and (storage.foldername(name))[1] ~ '^[0-9]{1,18}$'
             then public.user_owns_business(((storage.foldername(name))[1])::bigint)
             else false end
  );

-- DB-07: clients no longer read recommendation rows
drop policy "Owners can view their AI matches" on public.collab_matches;
revoke select on public.collab_matches from authenticated;

commit;

-- NOOK seed cleanup (L5-05). DESTRUCTIVE. Run only right before the contest submission.
-- Run seed_cleanup_count.sql before and after. Aborts without deleting if a guard fails.
begin;

do $$
declare
  owners uuid[] := array['2160b5c2-15cc-4d40-9854-9822f1037d34',
                         'a64b5e1e-71c4-4a55-8c2e-b93d978c043c',
                         'c6695ecb-b9b5-42e8-b310-67cf24dec007']::uuid[];
begin
  if exists (select 1 from public.business_profiles
              where id between 101 and 110
                and (coalesce(business_number, '') not like 'DEMO-SEED-%'
                     or owner_id is null or owner_id <> all (owners))) then
    raise exception 'abort: ids 101-110 hold a row that is not the expected seed shop';
  end if;
  if exists (select 1 from public.business_profiles
              where id not between 101 and 110 and owner_id = any (owners)) then
    raise exception 'abort: a seed owner account also owns a non-seed shop';
  end if;
  if exists (select 1 from public.collab_requests
              where (sender_business_id between 101 and 110)
                 <> (receiver_business_id between 101 and 110)) then
    raise exception 'abort: a non-seed shop has a request with a seed shop';
  end if;

  delete from public.collab_requests
   where sender_business_id between 101 and 110
     and receiver_business_id between 101 and 110;
  delete from public.collab_matches
   where business_a_id between 101 and 110 or business_b_id between 101 and 110;
  delete from public.business_phone_verifications
   where user_id = any (owners) or business_id between 101 and 110;
  delete from public.business_profiles
   where id between 101 and 110 and business_number like 'DEMO-SEED-%';
  delete from public.account_phone_verifications where user_id = any (owners);
  delete from auth.users where id = any (owners);
  delete from public.external_events where source_url like 'nook-demo-seed://%';
end $$;

commit;

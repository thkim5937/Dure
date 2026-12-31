-- NOOK seed cleanup, row counts (L5-05). Read-only. Run before and after seed_cleanup.sql.
-- After cleanup every value must be 0.
with owners(id) as (
  values ('2160b5c2-15cc-4d40-9854-9822f1037d34'::uuid),
         ('a64b5e1e-71c4-4a55-8c2e-b93d978c043c'::uuid),
         ('c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid)
),
reqs as (
  select id, sender_business_id as s, receiver_business_id as r
    from public.collab_requests
   where sender_business_id between 101 and 110 or receiver_business_id between 101 and 110
)
select '01 seed_shops' as item, count(*) as n from public.business_profiles where id between 101 and 110
union all select '02 non_seed_rows_in_101_110', count(*) from public.business_profiles
  where id between 101 and 110 and coalesce(business_number, '') not like 'DEMO-SEED-%'
union all select '03 owner_accounts', count(*) from auth.users where id in (select id from owners)
union all select '04 owner_other_shops', count(*) from public.business_profiles
  where id not between 101 and 110 and owner_id in (select id from owners)
union all select '05 requests', count(*) from reqs
union all select '06 mixed_requests', count(*) from reqs
  where (s between 101 and 110) <> (r between 101 and 110)
union all select '07 projects', count(*) from public.collab_projects where request_id in (select id from reqs)
union all select '08 contents', count(*) from public.collab_contents where collab_request_id in (select id from reqs)
union all select '09 sales_metrics', count(*) from public.collab_sales_metrics where business_id between 101 and 110
union all select '10 matches', count(*) from public.collab_matches
  where business_a_id between 101 and 110 or business_b_id between 101 and 110
union all select '11 matches_of_non_seed_searchers', count(*) from public.collab_matches
  where business_b_id between 101 and 110 and business_a_id not between 101 and 110
union all select '12 photos', count(*) from public.business_photos where business_id between 101 and 110
union all select '13 account_phone_rows', count(*) from public.account_phone_verifications
  where user_id in (select id from owners)
union all select '14 business_phone_rows', count(*) from public.business_phone_verifications
  where user_id in (select id from owners) or business_id between 101 and 110
union all select '15 events', count(*) from public.external_events where source_url like 'nook-demo-seed://%'
order by 1;

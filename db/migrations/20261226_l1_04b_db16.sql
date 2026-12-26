-- L1-04 step 4: DB-16, logged-in users read public business columns only
begin;

revoke select on public.business_profiles from authenticated;

grant select (
  id, business_name, category, target_customers, slow_times, mood_tags, ai_intro, instagram_url,
  district, address, verification_status, created_at, updated_at, verified_at, operating_days,
  opening_time, closing_time, reservation_only, holiday_closed, biweekly_closed, custom_category,
  custom_target_customers, hot_times, wanted_collaboration_types
) on public.business_profiles to authenticated;

commit;

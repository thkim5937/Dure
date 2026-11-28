-- Demo DB changes for the 2026-12-04 demo (TRD §6.1, TD-06).
-- Order: service_role grants -> DB-01 -> DB-02 -> DB-19. Applied manually in the Supabase SQL Editor.
-- Pre-check (2026-11-28): latest migration 20261123222531; service_role had no grants on the five tables below;
-- helper functions not executable by authenticated; business_profiles.hot_times absent; user_profiles.full_name NOT NULL.
begin;

-- 1) service_role table grants (no new DELETE)
grant select, insert, update on table public.collab_requests to service_role;
grant select, insert on table public.collab_matches to service_role;
grant select, insert, update on table public.collab_contents to service_role;
grant select on table public.collab_posts to service_role;
grant select on table public.business_photos to service_role;

-- 2) DB-01: let RLS helper functions run for signed-in users
grant execute on function public.user_owns_business(bigint) to authenticated;
grant execute on function public.user_in_collab_request(bigint) to authenticated;

-- 3) DB-02: hot_times (six values, same shape as slow_times) and service_role UPDATE on it
alter table public.business_profiles
  add column if not exists hot_times text[] default '{}'::text[];
alter table public.business_profiles
  add constraint nook_business_hot_times_values
  check (hot_times <@ array['weekday_morning','weekday_afternoon','weekday_evening',
                            'weekend_morning','weekend_afternoon','weekend_evening']::text[]);
grant update (hot_times) on table public.business_profiles to service_role;

-- 4) DB-19: phone OTP sign-up has no name metadata; create an empty-name profile instead of failing.
--    Upper bound of 100 characters is kept. All other behaviour is unchanged.
create or replace function public.nook_create_signup_profile()
 returns trigger
 language plpgsql
 security definer
 set search_path to ''
as $function$
declare legal_name text := coalesce(btrim(new.raw_user_meta_data ->> 'full_name'), '');
begin
  if length(legal_name) > 100 then
    raise exception 'A legal name of at most 100 characters is allowed';
  end if;
  insert into public.user_profiles (id, full_name) values (new.id, legal_name);
  return new;
end;
$function$;

commit;

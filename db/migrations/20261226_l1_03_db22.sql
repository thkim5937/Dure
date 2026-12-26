-- L1-03: DB-22, wanted collaboration types
begin;

alter table public.business_profiles
  add column wanted_collaboration_types text[] not null default '{}';

alter table public.business_profiles
  add constraint nook_business_wanted_collab_values check (
    wanted_collaboration_types <@ array['mutual_promotion', 'joint_product', 'pop_up', 'joint_event', 'other']::text[]
    and cardinality(wanted_collaboration_types) <= 5
  );

commit;

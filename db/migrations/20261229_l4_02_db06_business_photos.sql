-- L4-02 (DB-06): server-only photo mood columns and column-level privileges on business_photos
begin;

alter table public.business_photos
  add column mood_scores jsonb,
  add column mood_confidence real,
  add constraint business_photos_mood_scores_object
    check (mood_scores is null or jsonb_typeof(mood_scores) = 'object'),
  add constraint business_photos_mood_confidence_range
    check (mood_confidence is null or mood_confidence between 0 and 1);

revoke select, insert, update on public.business_photos from authenticated;

grant select (id, business_id, image_url, ai_tags, created_at, display_order)
  on public.business_photos to authenticated;
grant insert (business_id, image_url, display_order)
  on public.business_photos to authenticated;
grant update (display_order)
  on public.business_photos to authenticated;
grant update (mood_scores, mood_confidence)
  on public.business_photos to service_role;

commit;

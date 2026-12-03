-- NOOK demo reset (roadmap M7-02): return the DB to the exact post-seed start state (acceptance criterion 8).
-- Run in the Supabase SQL Editor as postgres. NOT executed by any test or script in this repo.
-- Idempotent: safe to run any number of times, before or after rehearsals.
-- Scope: only demo shops 101..110. Real shop id 2 and its rows are never deleted or updated.
-- No shop is ever un-verified: E-11 would 500 on a snapshot entry whose shop is no longer a verified candidate.
-- Strategy: delete everything rehearsals create for the demo shops, then re-run the seed body (copied from demo_seed.sql;
-- tests/test_demo_reset_sql.py keeps the two copies identical).

BEGIN;

DELETE FROM public.collab_matches WHERE business_a_id BETWEEN 101 AND 110;

-- Every FK into collab_requests / collab_projects is ON DELETE CASCADE (verified read-only):
-- collab_projects, collab_contents, collab_performance_events, collab_ai_insights, collab_metrics_daily,
-- collab_customer_sources_daily, coupons, and via projects collab_activity_events, collab_agreement_items,
-- collab_sales_metrics. collab_requests.match_id is SET NULL. No DELETE triggers exist on these tables.
DELETE FROM public.collab_requests WHERE sender_business_id BETWEEN 101 AND 110 OR receiver_business_id BETWEEN 101 AND 110;

-- >>> SEED BODY START

-- Guard: refuse to run if ids 101..110 already hold real (non-seed) businesses.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM public.business_profiles
    WHERE id BETWEEN 101 AND 110 AND business_number NOT LIKE 'DEMO-SEED-%'
  ) THEN
    RAISE EXCEPTION 'business_profiles ids 101..110 contain non-seed rows; aborting seed';
  END IF;
END $$;

-- 1) Shops 101..110. The AFTER INSERT phone-snapshot trigger needs service_role + a Firebase phone row, so bypass it here only.
ALTER TABLE public.business_profiles DISABLE TRIGGER nook_business_phone_snapshot;

INSERT INTO public.business_profiles
  (id, owner_id, business_number, business_name, category, district,
   target_customers, mood_tags, hot_times, verification_status, verified_at, custom_category)
OVERRIDING SYSTEM VALUE
SELECT v.*, 'verified', TIMESTAMPTZ '2026-11-01 09:00:00+09', NULL
FROM (VALUES
  (101, '2160b5c2-15cc-4d40-9854-9822f1037d34'::uuid, 'DEMO-SEED-0101', '온기 베이커리', 'bakery', '성수동',
   ARRAY['20s', '30s', 'couples']::text[],
   ARRAY['warm', 'cozy']::text[],
   ARRAY['weekend_morning', 'weekend_afternoon']::text[]),
  (102, 'a64b5e1e-71c4-4a55-8c2e-b93d978c043c'::uuid, 'DEMO-SEED-0102', '들꽃 플라워', 'flower', '성수동',
   ARRAY['20s', 'couples']::text[],
   ARRAY['warm', 'minimal']::text[],
   ARRAY['weekend_afternoon']::text[]),
  (103, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0103', '모퉁이 카페', 'cafe', '성수동',
   ARRAY['20s', '30s']::text[],
   ARRAY['cozy']::text[],
   ARRAY['weekend_morning', 'weekend_afternoon']::text[]),
  (104, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0104', '결 공방', 'pottery', '성수동',
   ARRAY['couples', 'families']::text[],
   ARRAY['warm', 'artistic']::text[],
   ARRAY['weekend_afternoon', 'weekend_evening']::text[]),
  (105, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0105', '오후 갤러리', 'gallery', '망원동',
   ARRAY['20s', 'students']::text[],
   ARRAY['cozy', 'quiet']::text[],
   ARRAY['weekday_evening']::text[]),
  (106, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0106', '소요 카페', 'cafe', '망원동',
   ARRAY['20s', '30s']::text[],
   ARRAY['trendy']::text[],
   ARRAY['weekend_afternoon', 'weekend_evening']::text[]),
  (107, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0107', '밀물 베이커리', 'bakery', '망원동',
   ARRAY['30s', 'office_workers']::text[],
   ARRAY['lively']::text[],
   ARRAY['weekend_evening', 'weekday_evening']::text[]),
  (108, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0108', '바람 꽃방', 'flower', '망원동',
   ARRAY['30s', 'office_workers']::text[],
   ARRAY['minimal']::text[],
   ARRAY['weekday_morning', 'weekday_evening']::text[]),
  (109, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0109', '한올 공방', 'pottery', '성수동',
   ARRAY['families', '40s_plus']::text[],
   ARRAY['casual']::text[],
   ARRAY['weekday_afternoon']::text[]),
  (110, 'c6695ecb-b9b5-42e8-b310-67cf24dec007'::uuid, 'DEMO-SEED-0110', '틈 갤러리', 'gallery', '성수동',
   ARRAY['couples', 'tourists']::text[],
   ARRAY['quiet', 'artistic']::text[],
   ARRAY['weekend_afternoon']::text[])
) AS v(id, owner_id, business_number, business_name, category, district, target_customers, mood_tags, hot_times)
ON CONFLICT (id) DO UPDATE SET
  owner_id            = EXCLUDED.owner_id,
  business_number     = EXCLUDED.business_number,
  business_name       = EXCLUDED.business_name,
  category            = EXCLUDED.category,
  district            = EXCLUDED.district,
  target_customers    = EXCLUDED.target_customers,
  mood_tags           = EXCLUDED.mood_tags,
  hot_times           = EXCLUDED.hot_times,
  verification_status = EXCLUDED.verification_status,
  verified_at         = EXCLUDED.verified_at,
  custom_category     = EXCLUDED.custom_category;

ALTER TABLE public.business_profiles ENABLE TRIGGER nook_business_phone_snapshot;

-- 2) In-progress collaboration 101 <-> 103 (fixture: shop 1 / shop 3, accepted + in_progress).
INSERT INTO public.collab_requests
  (sender_business_id, receiver_business_id, match_id, post_id, source, collaboration_types, status, created_at, responded_at)
SELECT 101, 103, NULL, NULL, 'profile', '{joint_event}'::text[], 'accepted',
       TIMESTAMPTZ '2026-11-15 10:00:00+09', TIMESTAMPTZ '2026-11-15 15:00:00+09'
WHERE NOT EXISTS (
  SELECT 1 FROM public.collab_requests
  WHERE (sender_business_id = 101 AND receiver_business_id = 103)
     OR (sender_business_id = 103 AND receiver_business_id = 101)
);

-- The acceptance trigger fires only on UPDATE, so the project row is inserted explicitly.
INSERT INTO public.collab_projects (request_id, status, stage)
SELECT r.id, 'in_progress', 'content_ready'
FROM (
  SELECT id FROM public.collab_requests
  WHERE (sender_business_id = 101 AND receiver_business_id = 103)
     OR (sender_business_id = 103 AND receiver_business_id = 101)
  ORDER BY id LIMIT 1
) AS r
ON CONFLICT (request_id) DO NOTHING;

-- 3) Contents: 3 ideas (exactly one selected) + 1 post, only if the request has none yet.
INSERT INTO public.collab_contents
  (collab_request_id, content_type, asset_format, creation_mode, title, idea_text, marketing_copy, hashtags,
   is_selected, ai_metadata, editable_payload)
SELECT r.id, v.content_type, v.asset_format, 'ai', v.title, v.idea_text, v.marketing_copy, COALESCE(v.hashtags, '{}'::text[]),
       v.is_selected, '{"seed": "nook-demo"}'::jsonb, '{}'::jsonb
FROM (
  SELECT id FROM public.collab_requests
  WHERE (sender_business_id = 101 AND receiver_business_id = 103)
     OR (sender_business_id = 103 AND receiver_business_id = 101)
  ORDER BY id LIMIT 1
) AS r
CROSS JOIN (VALUES
  ('collab_idea', NULL::text, '성수동 빵과 커피 페어링 데이', '온기 베이커리의 갓 구운 빵과 모퉁이 카페의 시그니처 커피를 묶어 주말 오후에 페어링 세트를 선보입니다.', NULL::text, NULL::text[], false),
  ('collab_idea', NULL::text, '주말 팝업 브런치 테이블', '카페 앞 테라스에 작은 브런치 테이블을 열고 두 가게의 메뉴를 함께 맛볼 수 있게 합니다.', NULL::text, NULL::text[], true),
  ('collab_idea', NULL::text, '이웃 스탬프 투어', '두 가게를 모두 들르면 스탬프를 찍어 작은 선물을 드리는 동네 투어를 진행합니다.', NULL::text, NULL::text[], false),
  ('instagram', 'post', '이번 주말, 빵 한 입 커피 한 모금', NULL::text, '성수동 골목에서 만나는 따뜻한 한 상. 온기 베이커리와 모퉁이 카페가 함께합니다.', ARRAY['성수동', '브런치', '주말팝업']::text[], false)
) AS v(content_type, asset_format, title, idea_text, marketing_copy, hashtags, is_selected)
WHERE NOT EXISTS (SELECT 1 FROM public.collab_contents c WHERE c.collab_request_id = r.id);

-- 4) Sales metrics (fictional): 7-day baseline 11/16-11/22, then 7-day collaboration 11/23-11/29.
INSERT INTO public.collab_sales_metrics
  (collab_project_id, business_id, provider, metric_status,
   baseline_start_date, baseline_end_date, collaboration_start_date, collaboration_end_date,
   baseline_net_sales, collaboration_net_sales, baseline_order_count, collaboration_order_count, calculated_at)
SELECT p.id, v.business_id, 'tossplace', 'preliminary',
       DATE '2026-11-16', DATE '2026-11-22', DATE '2026-11-23', DATE '2026-11-29',
       v.baseline_net_sales, v.collaboration_net_sales, v.baseline_order_count, v.collaboration_order_count,
       TIMESTAMPTZ '2026-11-30 09:00:00+09'
FROM public.collab_projects p
JOIN (
  SELECT id FROM public.collab_requests
  WHERE (sender_business_id = 101 AND receiver_business_id = 103)
     OR (sender_business_id = 103 AND receiver_business_id = 101)
  ORDER BY id LIMIT 1
) AS r ON p.request_id = r.id
CROSS JOIN (VALUES
  (101, 1850000::numeric, 2310000::numeric, 148, 181),
  (103, 1420000::numeric, 1690000::numeric, 203, 236)
) AS v(business_id, baseline_net_sales, collaboration_net_sales, baseline_order_count, collaboration_order_count)
ON CONFLICT (collab_project_id, business_id, provider) DO NOTHING;

-- 5) Fictional neighbourhood events, marked by source_url 'nook-demo-seed://event/N'.
INSERT INTO public.external_events (event_name, district, event_type, description, start_date, end_date, source_url)
SELECT v.*
FROM (VALUES
  ('성수 골목 빵 축제', '성수동', 'festival', '성수동 골목 빵집이 함께하는 주말 시식 행사입니다.', DATE '2026-12-05', DATE '2026-12-06', 'nook-demo-seed://event/1'),
  ('망원 플리마켓', '망원동', 'market', '망원동 시장 앞 소규모 플리마켓입니다.', DATE '2026-12-12', DATE '2026-12-13', 'nook-demo-seed://event/2'),
  ('성수 연말 공방 클래스', '성수동', 'workshop', '도자기와 꽃 공방이 여는 연말 원데이 클래스입니다.', DATE '2026-12-19', DATE '2026-12-20', 'nook-demo-seed://event/3')
) AS v(event_name, district, event_type, description, start_date, end_date, source_url)
WHERE NOT EXISTS (SELECT 1 FROM public.external_events e WHERE e.source_url = v.source_url);

-- 6) Pending request 106 -> 101 for the demo: 101 accepts it in the app and the acceptance trigger creates the project.
INSERT INTO public.collab_requests
  (sender_business_id, receiver_business_id, match_id, post_id, source, collaboration_types, status, message, created_at, responded_at)
SELECT 106, 101, NULL, NULL, 'profile', '{pop_up}'::text[], 'pending',
       '안녕하세요, 망원동 소요 카페입니다. 온기 베이커리의 빵과 저희 커피를 함께 선보이는 주말 오후 팝업을 같이 해보고 싶어 요청드려요.',
       TIMESTAMPTZ '2026-12-01 11:00:00+09', NULL
WHERE NOT EXISTS (
  SELECT 1 FROM public.collab_requests
  WHERE (sender_business_id = 106 AND receiver_business_id = 101)
     OR (sender_business_id = 101 AND receiver_business_id = 106)
);

-- <<< SEED BODY END
COMMIT;


-- Checks (read-only). Expected:
--   seed_shops 10 / verified_shops 10
--   collab_matches_seed 0
--   collab_requests_seed 2
--   collab_contents_101_103 4 (selected_ideas 1)
--   collab_sales_metrics_101_103 2
--   seeded_external_events 3
SELECT count(*) AS seed_shops, count(*) FILTER (WHERE verification_status = 'verified') AS verified_shops
FROM public.business_profiles WHERE id BETWEEN 101 AND 110;

SELECT count(*) AS collab_matches_seed FROM public.collab_matches WHERE business_a_id BETWEEN 101 AND 110;

SELECT count(*) AS collab_requests_seed FROM public.collab_requests
WHERE sender_business_id BETWEEN 101 AND 110 OR receiver_business_id BETWEEN 101 AND 110;

SELECT count(*) AS collab_contents_101_103, count(*) FILTER (WHERE c.is_selected) AS selected_ideas
FROM public.collab_contents c JOIN public.collab_requests r ON r.id = c.collab_request_id
WHERE (r.sender_business_id = 101 AND r.receiver_business_id = 103)
   OR (r.sender_business_id = 103 AND r.receiver_business_id = 101);

SELECT count(*) AS collab_sales_metrics_101_103 FROM public.collab_sales_metrics m
JOIN public.collab_projects p ON p.id = m.collab_project_id
JOIN public.collab_requests r ON r.id = p.request_id
WHERE (r.sender_business_id = 101 AND r.receiver_business_id = 103)
   OR (r.sender_business_id = 103 AND r.receiver_business_id = 101);

SELECT count(*) AS seeded_external_events FROM public.external_events WHERE source_url LIKE 'nook-demo-seed://event/%';

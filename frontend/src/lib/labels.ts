// 서버가 주는 코드값의 한국어 표시. 코드는 계약/백엔드에 실제 있는 것만 넣고, 모르는 코드는 원문 그대로 보여줘요.
import type { CollaborationType } from '@/lib/endpoints';

// category: api/openapi.yaml:1542-1552 (BusinessProfile.category enum, PROVISIONAL)
// + app/domain/recommendation_v12_rules.py:32-35 (CATEGORIES, 데모 시드가 쓰는 코드: flower·pottery 등)
const CATEGORY_KO: Record<string, string> = {
  cafe: '카페', // openapi
  bakery: '베이커리', // openapi, v12
  restaurant: '식당', // openapi, v12
  bookstore: '서점', // openapi, v12
  flower_shop: '꽃집', // openapi
  gallery: '갤러리', // openapi, v12
  fitness_studio: '피트니스', // openapi
  pottery_workshop: '공방', // openapi
  vintage_shop: '빈티지숍', // openapi
  bar: '바', // openapi, v12
  flower: '꽃집', // v12
  pottery: '공방', // v12
  fitness: '피트니스', // v12
  vintage: '빈티지숍', // v12
  activity: '액티비티', // v12
  other: '기타', // v12
};

// reason_codes: api/openapi.yaml:270-271 (예시), app/domain/recommendation_v12.py:180-187 (실제 생성 코드)
const REASON_KO: Record<string, string> = {
  slow_time_overlap: '한가한 시간이 겹쳐요', // openapi 예시
  complementary_customers: '고객층이 서로 잘 맞아요', // openapi 예시
  category_fit: '업종 궁합이 좋아요', // v12:180
  customer_overlap: '고객층이 겹쳐요', // v12:181
  mood_similar: '분위기가 비슷해요', // v12:182
  hot_time_overlap: '붐비는 시간이 겹쳐요', // v12:183
  same_district: '같은 동네예요', // v12:184
  general_fit: '전반적으로 잘 맞아요', // v12:187
};

// collaboration_types: 요청 화면(08)의 칩 이름이에요
export const COLLAB_TYPE_CODE: Record<string, CollaborationType> = {
  '한정 상품': 'joint_product',
  팝업: 'pop_up',
  '공동 이벤트': 'joint_event',
  'SNS 협업': 'mutual_promotion',
};

export const collabTypeLabel = (code: string) =>
  Object.keys(COLLAB_TYPE_CODE).find((k) => COLLAB_TYPE_CODE[k] === code) ?? code;
export const categoryLabel = (code: string) => CATEGORY_KO[code] ?? code;
export const reasonLabel = (code: string) => REASON_KO[code] ?? code;

/** 카드마다 대표 이유 하나. 앞 카드에서 덜 쓴 이유를 먼저 고르고, 같으면 서버가 준 순서를 따라요. */
export function pickCardReasons(lists: string[][]): (string | undefined)[] {
  const used: Record<string, number> = {};
  return lists.map((codes) => {
    const [pick] = [...codes].sort((a, b) => (used[a] ?? 0) - (used[b] ?? 0));
    if (pick) used[pick] = (used[pick] ?? 0) + 1;
    return pick;
  });
}

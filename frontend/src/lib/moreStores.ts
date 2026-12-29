// 추천 3곳 밖의 가게. 가게 목록은 Supabase에서 읽고, 이유는 서버(E-12 match-reasons)가 계산한 값만 써요.
import { supabase } from '@/lib/supabase';
import { ApiError } from '@/lib/api';
import { getMatchReasons, type RecommendationItem } from '@/lib/endpoints';

/** 추천 목록 밖의 가게는 match_id가 없어요 (요청은 source 'profile'로 보내요). */
export type StoreItem = Omit<RecommendationItem, 'rank' | 'match_id' | 'has_open_post'> & { match_id: number | null };

/** 예시 가게(시드) 규칙. 서버의 app/domain/example_shop.py 와 같은 101~110 이에요. */
const isExampleShop = (id: number) => id >= 101 && id <= 110;

// 구체적인 이유가 많은 가게를 먼저, '전반적으로'만 있는 가게는 마지막에 (서버는 점수를 주지 않아요)
const weight = (codes: string[]) => codes.filter((c) => c !== 'general_fit').length;

/** 요청이 대기 중이거나 수락된 상대 가게 id (보낸 것과 받은 것 모두). */
export async function loadRequestedIds(businessId: number): Promise<Set<number>> {
  const { data, error } = await supabase
    .from('collab_requests')
    .select('sender_business_id,receiver_business_id')
    .in('status', ['pending', 'accepted'])
    .or(`sender_business_id.eq.${businessId},receiver_business_id.eq.${businessId}`);
  if (error) throw error;
  return new Set(data.map((r) => (r.sender_business_id === businessId ? r.receiver_business_id : r.sender_business_id)));
}

export async function loadMoreStores(businessId: number, shownIds: number[]): Promise<StoreItem[]> {
  const stores = await supabase
    .from('business_profiles')
    .select('id,business_name,category,district')
    .eq('verification_status', 'verified')
    .neq('id', businessId)
    .order('id');
  if (stores.error) throw stores.error;
  // 대기 중이거나 이미 수락한 상대는 추천처럼 빼요.
  const skip = new Set<number>([...shownIds, ...(await loadRequestedIds(businessId))]);

  // 목록 가게들의 첫 사진(display_order, id 순). 실패해도 목록은 사진 없이 보여요.
  const photoOf = new Map<number, string>();
  const ids = stores.data.filter((s) => !skip.has(s.id)).map((s) => s.id);
  if (ids.length) {
    const ph = await supabase
      .from('business_photos')
      .select('business_id,image_url')
      .in('business_id', ids)
      .order('display_order', { ascending: true })
      .order('id', { ascending: true });
    if (!ph.error && ph.data) for (const p of ph.data) if (!photoOf.has(p.business_id)) photoOf.set(p.business_id, p.image_url);
  }

  const items = await Promise.all(
    stores.data
      .filter((s) => !skip.has(s.id))
      .map(async (s): Promise<StoreItem | null> => {
        try {
          const { reason_codes } = await getMatchReasons(s.id, businessId);
          return {
            business_id: s.id,
            business_name: s.business_name,
            category: s.category,
            district: s.district,
            photo_url: photoOf.get(s.id) ?? null,
            reason_codes,
            past_collaboration: false,
            match_id: null,
            is_example: isExampleShop(s.id),
          };
        } catch (e) {
          if (e instanceof ApiError && e.status === 404) return null; // 추천할 수 없는 가게
          throw e;
        }
      }),
  );
  return items.filter((i) => i !== null).sort((a, b) => weight(b.reason_codes) - weight(a.reason_codes));
}

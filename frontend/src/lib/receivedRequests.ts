// 내 가게가 받은 대기 중 협업 요청. RLS "Participants can view collab requests"로 읽어요.
import { supabase } from '@/lib/supabase';

export type ReceivedRequest = {
  id: number;
  senderBusinessId: number;
  senderName: string;
  senderCategory: string;
  message: string;
  collaborationTypes: string[];
  createdAt: string;
};

/** 최신순. 실패하면 로그만 남기고 빈 배열을 돌려줘요 (화면에는 예시 카드가 남아요). */
export async function loadReceivedRequests(businessId: number): Promise<ReceivedRequest[]> {
  try {
    const requests = await supabase
      .from('collab_requests')
      .select('id,sender_business_id,message,collaboration_types,created_at')
      .eq('receiver_business_id', businessId)
      .eq('status', 'pending')
      .order('created_at', { ascending: false });
    if (requests.error) throw requests.error;
    if (!requests.data.length) return [];

    const senders = await supabase
      .from('business_profiles')
      .select('id,business_name,category')
      .in(
        'id',
        requests.data.map((r) => r.sender_business_id),
      );
    if (senders.error) throw senders.error;
    const byId = new Map(senders.data.map((s) => [s.id, s]));

    return requests.data.map((r) => ({
      id: r.id,
      senderBusinessId: r.sender_business_id,
      senderName: byId.get(r.sender_business_id)?.business_name ?? '이름 없는 가게',
      senderCategory: byId.get(r.sender_business_id)?.category ?? '',
      message: r.message ?? '',
      collaborationTypes: r.collaboration_types ?? [],
      createdAt: r.created_at,
    }));
  } catch (e) {
    if (__DEV__) console.log(`[received] load failed: ${(e as { message?: string }).message ?? String(e)}`);
    return [];
  }
}

/** 없거나 읽기에 실패하면 null (DB 초기화 뒤에는 id가 바뀌어요). */
export const findReceivedRequest = async (businessId: number, id: number) =>
  (await loadReceivedRequests(businessId)).find((r) => r.id === id) ?? null;

/** 이 요청이 DB에서 수락 상태인지. 읽기에 실패하면 undefined (이전에 확인한 값을 그대로 둬요). */
export async function loadRequestAccepted(requestId: number, partnerId: number): Promise<boolean | undefined> {
  const { data, error } = await supabase
    .from('collab_requests')
    .select('sender_business_id,receiver_business_id,status')
    .eq('id', requestId)
    .maybeSingle();
  if (error) return undefined;
  // DB 초기화 뒤에는 같은 id가 다른 요청일 수 있어서 상대 가게도 맞춰 봐요
  return !!data && data.status === 'accepted' && [data.sender_business_id, data.receiver_business_id].includes(partnerId);
}

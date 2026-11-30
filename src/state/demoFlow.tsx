// 데모 흐름의 서버 상태 (AppContext와 별개). 내 가게, AI 추천 목록, 이후 단계가 채울 요청/프로젝트 id.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { supabase } from '@/lib/supabase';
import { ApiError, lastRequestId } from '@/lib/api';
import { createRecommendations, getLatestRecommendations, type RecommendationSnapshot } from '@/lib/endpoints';
import { useSession } from '@/state/session';

type MyBusiness = { id: number; name: string };

// 상세 화면에서 고른 협업 대상. match_id는 E-13(source ai_recommendation)에 필요해요.
export type RequestTarget = { businessId: number; matchId: number; businessName: string };

type DemoFlowValue = {
  myBusiness: MyBusiness | null;
  myBusinessLoading: boolean;
  myBusinessError: string | null;
  recommendations: RecommendationSnapshot | null; // E-11/E-10 응답 data 그대로 (match_id는 이후 E-13에 써요)
  recommendationsLoading: boolean;
  recommendationsError: ApiError | null;
  loadRecommendations: () => Promise<void>;
  requestTarget: RequestTarget | null;
  setRequestTarget: (t: RequestTarget | null) => void;
  // 이후 단계(요청 보내기/수락)에서 채울 자리예요. 지금은 쓰지 않아요.
  currentRequestId: number | null;
  currentProjectId: number | null;
};

const DemoFlowContext = createContext<DemoFlowValue | null>(null);

export function DemoFlowProvider({ children }: { children: ReactNode }) {
  const { session } = useSession();
  const userId = session?.user.id ?? null;
  const [myBusiness, setMyBusiness] = useState<MyBusiness | null>(null);
  const [myBusinessLoading, setMyBusinessLoading] = useState(false);
  const [myBusinessError, setMyBusinessError] = useState<string | null>(null);
  const [recommendations, setRecommendations] = useState<RecommendationSnapshot | null>(null);
  const [recommendationsLoading, setRecommendationsLoading] = useState(false);
  const [recommendationsError, setRecommendationsError] = useState<ApiError | null>(null);
  const [requestTarget, setRequestTarget] = useState<RequestTarget | null>(null);
  const inflight = useRef(false);

  // 로그인하면 내 가게를 읽고, 로그아웃(또는 계정 변경)하면 전부 비워요.
  // RLS가 모든 business_profiles SELECT를 허용하므로 owner_id로 꼭 걸러요.
  // 계정이 바뀌면 렌더 중에 바로 비워요 (effect 안에서 동기 setState를 하지 않으려고)
  const [prevUserId, setPrevUserId] = useState(userId);
  if (prevUserId !== userId) {
    setPrevUserId(userId);
    setMyBusiness(null);
    setMyBusinessError(null);
    setMyBusinessLoading(userId !== null);
    setRecommendations(null);
    setRecommendationsError(null);
    setRequestTarget(null);
  }
  useEffect(() => {
    if (!userId) return;
    let alive = true;
    supabase
      .from('business_profiles')
      .select('id,business_name')
      .eq('owner_id', userId)
      .order('id')
      .limit(1)
      .then(({ data, error }) => {
        if (!alive) return;
        setMyBusinessLoading(false);
        if (error) setMyBusinessError('내 가게 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
        else if (!data?.length) setMyBusinessError('이 계정에 등록된 가게가 없어요.');
        else setMyBusiness({ id: data[0].id, name: data[0].business_name });
      });
    return () => {
      alive = false;
    };
  }, [userId]);

  const bizId = myBusiness?.id;
  const loadRecommendations = useCallback(async () => {
    if (bizId === undefined || inflight.current) return;
    inflight.current = true;
    setRecommendationsLoading(true);
    setRecommendationsError(null);
    try {
      let source: 'E-11' | 'E-10' = 'E-11';
      let data = await getLatestRecommendations(bizId);
      if (data.empty_reason === 'no_list_yet') {
        // snapshot_id는 보지 않고 empty_reason만 봐요. 한 번만 만들어요.
        source = 'E-10';
        data = await createRecommendations(bizId);
      }
      if (__DEV__) {
        console.log(
          `[explore] source=${source} items=${data.items.length} empty_reason=${data.empty_reason ?? 'none'} requestId=${lastRequestId}`,
        );
      }
      setRecommendations({ ...data, items: [...data.items].sort((a, b) => a.rank - b.rank) });
    } catch (e) {
      setRecommendationsError(e instanceof ApiError ? e : new ApiError(0, 'NETWORK_ERROR', String(e)));
    } finally {
      inflight.current = false;
      setRecommendationsLoading(false);
    }
  }, [bizId]);

  const value = useMemo<DemoFlowValue>(
    () => ({
      myBusiness,
      myBusinessLoading,
      myBusinessError,
      recommendations,
      recommendationsLoading,
      recommendationsError,
      loadRecommendations,
      requestTarget,
      setRequestTarget,
      currentRequestId: null,
      currentProjectId: null,
    }),
    [myBusiness, myBusinessLoading, myBusinessError, recommendations, recommendationsLoading, recommendationsError, loadRecommendations, requestTarget],
  );
  return <DemoFlowContext.Provider value={value}>{children}</DemoFlowContext.Provider>;
}

export function useDemoFlow() {
  const ctx = useContext(DemoFlowContext);
  if (!ctx) throw new Error('useDemoFlow는 DemoFlowProvider 안에서만 쓸 수 있어요');
  return ctx;
}

// 데모 흐름의 서버 상태 (AppContext와 별개). 내 가게, AI 추천 목록, 이후 단계가 채울 요청/프로젝트 id.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { supabase } from '@/lib/supabase';
import { ApiError, lastRequestId } from '@/lib/api';
import {
  createRecommendations,
  getLatestRecommendations,
  type GeneratedContent,
  type Ideas,
  type RecommendationSnapshot,
} from '@/lib/endpoints';
import { useSession } from '@/state/session';
import type { StoreItem } from '@/lib/moreStores';

type MyBusiness = { id: number; name: string };

// 상세 화면에서 고른 협업 대상. match_id는 E-13(source ai_recommendation)에 필요해요.
export type RequestTarget = { businessId: number; matchId: number | null; businessName: string };

// E-18 초안은 대상 가게별로 한 번만 받아요 (AI 호출 한도: 사용자당 하루 20회).
export type RequestDraft = { draft: string; disclosure: string };

// E-13 성공 후 요청 완료 화면이 보여줄 값
export type CurrentRequest = {
  requestId: number;
  status: 'pending';
  businessId: number;
  businessName: string;
  collaborationTypeLabel: string;
};

// E-21 성공 결과. stage는 서버가 돌려준 값 그대로예요.
export type SelectedIdea = { ideaId: number; stage: string };

type DemoFlowValue = {
  myBusiness: MyBusiness | null;
  myBusinessLoading: boolean;
  myBusinessError: string | null;
  reloadMyBusiness: () => Promise<void>; // 심사 결과(승인)를 앱 재시작 없이 다시 읽어요
  recommendations: RecommendationSnapshot | null; // E-11/E-10 응답 data 그대로 (match_id는 이후 E-13에 써요)
  recommendationsLoading: boolean;
  recommendationsError: ApiError | null;
  loadRecommendations: () => Promise<void>;
  refreshRecommendations: (requestedIds: Set<number>) => Promise<void>; // 요청한 가게가 섞였으면 새 목록으로 교체
  moreStores: StoreItem[] | null; // 추천 3곳 밖의 가게 ('더 보기')
  setMoreStores: (items: StoreItem[] | null) => void;
  flowRestored: boolean; // 저장된 흐름 상태를 읽어 온 뒤 true (로그아웃이면 false)
  requestTarget: RequestTarget | null;
  setRequestTarget: (t: RequestTarget | null) => void;
  drafts: Record<number, RequestDraft>; // key: 받는 가게 businessId
  setDraft: (businessId: number, d: RequestDraft) => void;
  currentRequest: CurrentRequest | null;
  setCurrentRequest: (r: CurrentRequest | null) => void;
  // E-19 응답은 요청별로 한 번만 받아 보관해요 (AI 호출 한도: 사용자당 하루 20회).
  ideasByRequest: Record<number, Ideas>;
  setIdeas: (requestId: number, ideas: Ideas) => void;
  selectedIdeas: Record<number, SelectedIdea>;
  setSelectedIdea: (requestId: number, s: SelectedIdea) => void;
  // E-22 응답(post)도 요청별로 한 번만 받아 보관해요 (AI 호출 한도).
  contentByRequest: Record<number, GeneratedContent>;
  setContent: (requestId: number, c: GeneratedContent) => void;
  // 이후 단계(요청 보내기/수락)에서 채울 자리예요. 지금은 쓰지 않아요.
  currentRequestId: number | null;
  currentProjectId: number | null;
};

// 새로고침해도 요청/초안/아이디어가 남도록 사용자별로 저장해요. 추천 목록과 세션 값은 저장하지 않아요.
const FLOW_VERSION = 1;
const flowKey = (userId: string) => `nook.demoFlow.v1.${userId}`;
type SavedFlow = {
  v: number;
  requestTarget: RequestTarget | null;
  currentRequest: CurrentRequest | null;
  drafts: Record<number, RequestDraft>;
  ideasByRequest: Record<number, Ideas>;
  selectedIdeas: Record<number, SelectedIdea>;
  contentByRequest?: Record<number, GeneratedContent>; // 이전 저장본에는 없어요
};

// 인증이 끝난(verified) 가게만 내 가게로 써요. 'none'은 가게가 없고, 'unverified'는 심사 중이거나 반려예요.
async function findMyBusiness() {
  const mine = await supabase.rpc('my_business_ids');
  if (mine.error) return { data: null, none: 'none' as const, error: mine.error };
  const ids = (mine.data ?? []) as number[];
  if (!ids.length) return { data: [], none: 'none' as const, error: null };
  const rows = await supabase
    .from('business_profiles')
    .select('id,business_name,verification_status')
    .in('id', ids)
    .eq('verification_status', 'verified')
    .order('id', { ascending: true });
  return { data: rows.data, none: 'unverified' as const, error: rows.error };
}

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
  const [moreStores, setMoreStores] = useState<StoreItem[] | null>(null);
  const [drafts, setDrafts] = useState<Record<number, RequestDraft>>({});
  const [currentRequest, setCurrentRequest] = useState<CurrentRequest | null>(null);
  const [ideasByRequest, setIdeasByRequest] = useState<Record<number, Ideas>>({});
  const [selectedIdeas, setSelectedIdeas] = useState<Record<number, SelectedIdea>>({});
  const [contentByRequest, setContentByRequest] = useState<Record<number, GeneratedContent>>({});
  const setContent = useCallback(
    (id: number, v: GeneratedContent) => setContentByRequest((m) => ({ ...m, [id]: v })),
    [],
  );
  const setIdeas = useCallback((id: number, v: Ideas) => setIdeasByRequest((m) => ({ ...m, [id]: v })), []);
  const setSelectedIdea = useCallback(
    (id: number, v: SelectedIdea) => setSelectedIdeas((m) => ({ ...m, [id]: v })),
    [],
  );
  const setDraft = useCallback(
    (businessId: number, d: RequestDraft) => setDrafts((m) => ({ ...m, [businessId]: d })),
    [],
  );
  const inflight = useRef(false);
  const [flowRestored, setFlowRestored] = useState(false);

  // 로그인하면 내 가게를 읽고, 로그아웃(또는 계정 변경)하면 전부 비워요.
  // 내 가게 id는 my_business_ids() RPC로 가져와요.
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
    setMoreStores(null);
    setDrafts({});
    setCurrentRequest(null);
    setIdeasByRequest({});
    setSelectedIdeas({});
    setContentByRequest({});
    setFlowRestored(false);
  }
  // 로그아웃/계정 변경 시 이전 사용자의 저장본을 지워요.
  const savedUserId = useRef<string | null>(null);
  useEffect(() => {
    const prev = savedUserId.current;
    savedUserId.current = userId;
    if (prev && prev !== userId) void AsyncStorage.removeItem(flowKey(prev)).catch(() => {});
  }, [userId]);

  // 세션이 생기면 그 사용자의 저장본을 한 번에 복원해요 (화면이 캐시와 대상을 함께 보도록).
  useEffect(() => {
    if (!userId) return;
    let alive = true;
    (async () => {
      let saved: SavedFlow | null = null;
      try {
        const raw = await AsyncStorage.getItem(flowKey(userId));
        if (raw !== null) {
          const parsed = JSON.parse(raw) as SavedFlow | null;
          if (parsed && typeof parsed === 'object' && parsed.v === FLOW_VERSION) saved = parsed;
          else await AsyncStorage.removeItem(flowKey(userId));
        }
      } catch {
        await AsyncStorage.removeItem(flowKey(userId)).catch(() => {}); // 깨진 값은 버려요
      }
      if (!alive) return;
      if (saved) {
        setRequestTarget(saved.requestTarget ?? null);
        setCurrentRequest(saved.currentRequest ?? null);
        setDrafts(saved.drafts ?? {});
        setIdeasByRequest(saved.ideasByRequest ?? {});
        setSelectedIdeas(saved.selectedIdeas ?? {});
        setContentByRequest(saved.contentByRequest ?? {});
      }
      if (__DEV__) {
        console.log(
          `[flow] restored currentRequest=${saved?.currentRequest?.requestId ?? '-'} ideasCached=${Object.keys(saved?.ideasByRequest ?? {}).length} target=${saved?.requestTarget?.businessId ?? '-'}`,
        );
      }
      setFlowRestored(true);
    })();
    return () => {
      alive = false;
    };
  }, [userId]);

  // 복원이 끝난 뒤에만, 바뀔 때마다 저장해요.
  useEffect(() => {
    if (!userId || !flowRestored) return;
    const data: SavedFlow = {
      v: FLOW_VERSION,
      requestTarget,
      currentRequest,
      drafts,
      ideasByRequest,
      selectedIdeas,
      contentByRequest,
    };
    void AsyncStorage.setItem(flowKey(userId), JSON.stringify(data)).catch(() => {});
  }, [userId, flowRestored, requestTarget, currentRequest, drafts, ideasByRequest, selectedIdeas, contentByRequest]);

  const applyMine = useCallback((r: Awaited<ReturnType<typeof findMyBusiness>>) => {
    setMyBusinessLoading(false);
    if (r.error) setMyBusinessError('내 가게 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    else if (!r.data?.length)
      setMyBusinessError(r.none === 'unverified' ? '사업자 인증이 끝나면 이용할 수 있어요.' : '이 계정에 등록된 가게가 없어요.');
    else {
      setMyBusinessError(null);
      setMyBusiness({ id: r.data[0].id, name: r.data[0].business_name });
    }
  }, []);
  useEffect(() => {
    if (!userId) return;
    let alive = true;
    void findMyBusiness().then((r) => {
      if (alive) applyMine(r);
    });
    return () => {
      alive = false;
    };
  }, [userId, applyMine]);
  const reloadMyBusiness = useCallback(async () => {
    setMyBusinessLoading(true);
    setMyBusinessError(null);
    applyMine(await findMyBusiness());
  }, [applyMine]);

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

  // 목록에 이미 요청한 가게가 있으면 서버에 새 목록(E-10)을 만들어 빈 자리를 채워요. 서버가 그 가게들을 빼고 골라요.
  const refreshed = useRef('');
  const refreshRecommendations = useCallback(
    async (requestedIds: Set<number>) => {
      if (bizId === undefined || !recommendations || inflight.current) return;
      const keyOf = (s: RecommendationSnapshot) => {
        const taken = s.items.filter((i) => requestedIds.has(i.business_id)).map((i) => i.business_id);
        return taken.length ? `${s.snapshot_id}|${taken.join(',')}` : '';
      };
      const key = keyOf(recommendations);
      if (!key || refreshed.current === key) return; // 같은 목록으로는 한 번만 시도해요
      refreshed.current = key;
      inflight.current = true;
      setRecommendationsLoading(true);
      try {
        const data = await createRecommendations(bizId);
        refreshed.current = keyOf(data) || key;
        setRecommendations({ ...data, items: [...data.items].sort((a, b) => a.rank - b.rank) });
        setMoreStores(null); // '더 보기' 목록은 새 추천 기준으로 다시 받아요
      } catch {
        refreshed.current = ''; // 실패하면 기존 목록을 두고, 다음에 화면에 들어올 때 다시 시도해요
      } finally {
        inflight.current = false;
        setRecommendationsLoading(false);
      }
    },
    [bizId, recommendations],
  );

  const value = useMemo<DemoFlowValue>(
    () => ({
      myBusiness,
      myBusinessLoading,
      myBusinessError,
      reloadMyBusiness,
      recommendations,
      recommendationsLoading,
      recommendationsError,
      loadRecommendations,
      refreshRecommendations,
      moreStores,
      setMoreStores,
      flowRestored,
      requestTarget,
      setRequestTarget,
      drafts,
      setDraft,
      currentRequest,
      setCurrentRequest,
      ideasByRequest,
      setIdeas,
      selectedIdeas,
      setSelectedIdea,
      contentByRequest,
      setContent,
      currentRequestId: currentRequest?.requestId ?? null,
      currentProjectId: null,
    }),
    [
      myBusiness,
      myBusinessLoading,
      myBusinessError,
      reloadMyBusiness,
      recommendations,
      recommendationsLoading,
      recommendationsError,
      loadRecommendations,
      refreshRecommendations,
      moreStores,
      flowRestored,
      requestTarget,
      drafts,
      setDraft,
      currentRequest,
      ideasByRequest,
      setIdeas,
      selectedIdeas,
      setSelectedIdea,
      contentByRequest,
      setContent,
    ],
  );
  return <DemoFlowContext.Provider value={value}>{children}</DemoFlowContext.Provider>;
}

export function useDemoFlow() {
  const ctx = useContext(DemoFlowContext);
  if (!ctx) throw new Error('useDemoFlow는 DemoFlowProvider 안에서만 쓸 수 있어요');
  return ctx;
}

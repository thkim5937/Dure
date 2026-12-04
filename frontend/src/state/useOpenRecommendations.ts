// 홈·탐색이 함께 쓰는 추천 목록. 이미 요청이 오간 가게는 빼고, 빠진 자리는 새 목록으로 채워요.
import { useCallback, useEffect, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { useDemoFlow } from '@/state/demoFlow';
import { loadRequestedIds } from '@/lib/moreStores';

export function useOpenRecommendations() {
  const { myBusiness, recommendations, loadRecommendations, refreshRecommendations } = useDemoFlow();
  const loaded = recommendations !== null;
  // 탭에 들어올 때마다 확인하되, 이미 받았으면 다시 부르지 않아요. (오류 후에는 다시 시도 버튼으로만)
  useFocusEffect(
    useCallback(() => {
      if (myBusiness && !loaded) loadRecommendations();
    }, [myBusiness, loaded, loadRecommendations]),
  );

  // 추천 목록은 캐시라서, 요청이 오간 가게는 탭에 들어올 때마다 다시 확인해요.
  const bizId = myBusiness?.id;
  const [requested, setRequested] = useState<{ bizId: number; ids: Set<number> }>();
  const [focused, setFocused] = useState(false);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      let alive = true;
      if (bizId !== undefined) {
        loadRequestedIds(bizId).then(
          (ids) => alive && setRequested({ bizId, ids }),
          // 읽기에 실패하면 이전 값을 두고, 처음이면 아무것도 빼지 않아요
          () => alive && setRequested((prev) => (prev?.bizId === bizId ? prev : { bizId, ids: new Set() })),
        );
      }
      return () => {
        alive = false;
        setFocused(false);
      };
    }, [bizId]),
  );
  const requestedIds = requested && requested.bizId === bizId ? requested.ids : undefined;

  // 보고 있는 화면에서만 교체해요 (요청 중인 가게 화면이 위에 쌓여 있을 때는 목록을 바꾸지 않아요)
  useEffect(() => {
    if (focused && requestedIds) void refreshRecommendations(requestedIds);
  }, [focused, requestedIds, refreshRecommendations]);

  const items = requestedIds ? (recommendations?.items ?? []).filter((i) => !requestedIds.has(i.business_id)) : [];
  return { requestedIds, items };
}

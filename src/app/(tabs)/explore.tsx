// 06 AI 추천 파트너 · 17 모집 게시판 (탐색 탭 안에서 위쪽 세그먼트로 전환)
import { useCallback, useEffect, type ReactNode } from 'react';
import { Image, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useApp, type ExploreMode } from '@/state/AppContext';
import { CAT_TO_STORE, POSTS, STORES } from '@/data';
import { useDemoFlow } from '@/state/demoFlow';
import { categoryLabel, reasonLabel } from '@/lib/labels';
import { userMessage } from '@/lib/api';
import { Button, Card, ChipGroup, Placeholder, Screen, Segmented, Txt } from '@/components/ui';
import { C } from '@/lib/colors';

const WANT_CATS = ['공방', '꽃집', '빵집', '파티룸', '서점', '카페', '트렌드'];
const BOARD_CATS = ['전체', '공방', '꽃집', '서점', '카페'];
// E-10/E-11 empty_reason (no_list_yet은 E-10으로 만들어서 여기 오지 않아요)
const EMPTY_MSG = {
  no_list_yet: '추천 목록을 아직 만들지 못했어요. 잠시 후 다시 확인해 주세요',
  profile_incomplete: '가게 프로필을 모두 채우면 추천을 받을 수 있어요',
  no_eligible_candidates: '지금은 추천할 만한 가게가 없어요',
} as const;
const MODES: readonly ExploreMode[] = ['AI 추천', '모집 게시판'];

function Recommendations() {
  const { state, toggle, toast } = useApp();
  const { myBusiness, myBusinessLoading, myBusinessError, recommendations, recommendationsLoading, recommendationsError, loadRecommendations } =
    useDemoFlow();
  const loaded = recommendations !== null;
  // 탭에 들어올 때마다 확인하되, 이미 받았으면 다시 부르지 않아요. (오류 후에는 다시 시도 버튼으로만)
  useFocusEffect(
    useCallback(() => {
      if (myBusiness && !loaded) loadRecommendations();
    }, [myBusiness, loaded, loadRecommendations]),
  );
  useEffect(() => {
    if (recommendationsError) toast(userMessage(recommendationsError));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 오류가 바뀔 때만 알려요
  }, [recommendationsError]);

  const emptyMsg = recommendations?.empty_reason ? EMPTY_MSG[recommendations.empty_reason] : null;
  let body: ReactNode;
  if (myBusinessError) body = <Txt tone="sub">{myBusinessError}</Txt>;
  else if (myBusinessLoading || recommendationsLoading || (!loaded && !recommendationsError)) {
    body = <Txt tone="sub">추천 파트너를 찾고 있어요. 처음에는 30초 정도 걸릴 수 있어요</Txt>;
  } else if (recommendationsError) {
    body = (
      <>
        <Txt tone="sub">추천을 불러오지 못했어요</Txt>
        <Button label="다시 시도" variant="ghost" onPress={loadRecommendations} />
      </>
    );
  } else if (emptyMsg) body = <Txt tone="sub">{emptyMsg}</Txt>;
  else {
    body = recommendations?.items.map((it) => (
      <Card
        key={it.business_id}
        pad="md"
        row
        gap={12}
        onPress={() => router.push(`/store/${it.business_id}`)}
        accessibilityLabel={`${it.business_name} 가게 프로필`}
      >
        {it.photo_url ? (
          <Image source={{ uri: it.photo_url }} style={{ width: 56, height: 56, borderRadius: 8 }} />
        ) : (
          <Placeholder label="사진" width={56} height={56} />
        )}
        <View className="flex-1">
          <Txt v="bold">{it.business_name}</Txt>
          <Txt v="sm" tone="sub">
            {categoryLabel(it.category)}
            {it.district ? ` · ${it.district}` : ''}
          </Txt>
          {it.reason_codes[0] ? <Txt v="sm">{reasonLabel(it.reason_codes[0])}</Txt> : null}
        </View>
        <Ionicons name="chevron-forward" size={20} color={C.sub} />
      </Card>
    ));
  }
  return (
    <>
      <Card>
        <Txt v="bold">어떤 업종과 협업하고 싶으세요?</Txt>
        <ChipGroup options={WANT_CATS} value={state.wantCats} onChange={(c) => toggle('wantCats', c)} />
      </Card>
      <Txt v="xs" tone="sub">
        업종이 다르고, 고객층이 겹치고, 분위기가 맞는 가게를 추천해요
      </Txt>
      {body}
    </>
  );
}

function RecruitBoard() {
  const { state, update, toast } = useApp();
  const posts = POSTS.map((p, i) => ({ ...p, i })).filter(
    (p) => state.boardCat === '전체' || CAT_TO_STORE[state.boardCat] === p.store,
  );
  const notReady = () => toast('모집글 작성 화면은 다음 버전에서 열려요');
  return (
    <>
      <ChipGroup options={BOARD_CATS} value={state.boardCat} onChange={(c) => update({ boardCat: c })} />
      <Button label="모집글 쓰기" size="md" onPress={notReady} />
      {posts.length ? (
        posts.map((p) => (
          <Card key={p.i} pad="row" gap={4} onPress={() => router.push(`/post/${p.i}`)}>
            <View className="flex-row justify-between">
              <Txt tone="sub">{STORES[p.store].name}</Txt>
              <Txt tone="sub">러브콜 {p.calls}개</Txt>
            </View>
            <Txt v="bold">{p.title}</Txt>
          </Card>
        ))
      ) : (
        <Card>
          <Txt tone="sub" className="text-center">
            이 업종의 모집글이 아직 없어요
          </Txt>
          <Button label="첫 모집글 쓰기" variant="ghost" onPress={notReady} />
        </Card>
      )}
    </>
  );
}

export default function Explore() {
  const { state, update } = useApp();
  return (
    <Screen
      title="탐색"
      back={false}
      big
      inTab
      below={
        <View className="px-3 pt-3">
          <Segmented options={MODES} value={state.exploreMode} onChange={(m) => update({ exploreMode: m })} />
        </View>
      }
    >
      {state.exploreMode === 'AI 추천' ? <Recommendations /> : <RecruitBoard />}
    </Screen>
  );
}

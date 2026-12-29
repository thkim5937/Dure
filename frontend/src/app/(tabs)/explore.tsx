// 06 맞춤 추천 · 17 모집 게시판 (탐색 탭 안에서 위쪽 밑줄 탭으로 전환) — live Figma 기준
import { useEffect, useState, type ReactNode } from 'react';
import { Image, Keyboard, Pressable, ScrollView, TextInput, View } from 'react-native';
import { router } from 'expo-router';
import { useApp, type ExploreMode } from '@/state/AppContext';
import { POSTS, STORES } from '@/data';
import { useDemoFlow } from '@/state/demoFlow';
import { useOpenRecommendations } from '@/state/useOpenRecommendations';
import { categoryLabel, pickCardReasons, reasonLabel } from '@/lib/labels';
import { loadMoreStores, type StoreItem } from '@/lib/moreStores';
import { userMessage } from '@/lib/api';
import { C } from '@/lib/colors';
import { Button, Card, Chip, Screen, Tag, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';

const CHIPS = ['전체', '베이커리', '바', '서점', '카페', '피트니스', '꽃집', '갤러리', '공방', '식당', '편집샵', '체험관광', '시장'];
// E-10/E-11 empty_reason (no_list_yet은 E-10으로 만들어서 여기 오지 않아요)
const EMPTY_MSG = {
  no_list_yet: '추천 목록을 아직 만들지 못했어요. 잠시 후 다시 확인해 주세요',
  profile_incomplete: '가게 프로필을 모두 채우면 추천을 받을 수 있어요',
  no_eligible_candidates: '지금은 추천할 만한 가게가 없어요',
} as const;
// 화면 라벨 ↔ 저장되는 ExploreMode 값
const TABS: readonly { label: string; mode: ExploreMode }[] = [
  { label: '맞춤 추천', mode: 'AI 추천' },
  { label: '모집 게시판', mode: '모집 게시판' },
];

function Recommendations() {
  const { toast } = useApp();
  const { myBusiness, myBusinessLoading, myBusinessError, recommendations, recommendationsLoading, recommendationsError, loadRecommendations } =
    useDemoFlow();
  const { moreStores, setMoreStores } = useDemoFlow();
  const [moreLoading, setMoreLoading] = useState(false);
  const [chip, setChip] = useState('전체');
  const [query, setQuery] = useState('');
  const [more, setMore] = useState(false);
  const loaded = recommendations !== null;
  const { requestedIds, items: openItems } = useOpenRecommendations();
  useEffect(() => {
    if (recommendationsError) toast(userMessage(recommendationsError));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 오류가 바뀔 때만 알려요
  }, [recommendationsError]);

  const showMore = async () => {
    setMore(true);
    if (!myBusiness || moreStores || moreLoading) return;
    setMoreLoading(true);
    try {
      const shown = (recommendations?.items ?? []).map((i) => i.business_id);
      setMoreStores(await loadMoreStores(myBusiness.id, shown));
    } catch (e) {
      setMore(false); // 버튼을 다시 보여줘서 재시도할 수 있게
      toast(userMessage(e));
    } finally {
      setMoreLoading(false);
    }
  };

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
  else if (!requestedIds) body = <Txt tone="sub">추천 파트너를 찾고 있어요</Txt>;
  else {
    const q = query.trim().toLowerCase();
    const matches = (cat: string, fields: (string | null | undefined)[]) =>
      (chip === '전체' || cat === chip) && (!q || fields.some((v) => v?.toLowerCase().includes(q)));
    // 이유는 검색·업종 필터 전의 전체 순서로 골라서, 필터를 바꿔도 같은 가게는 같은 이유예요.
    const all: StoreItem[] = [
      ...openItems,
      ...(more ? (moreStores ?? []).filter((it) => !requestedIds.has(it.business_id)) : []),
    ];
    const picked = pickCardReasons(all.map((it) => it.reason_codes));
    const cards = all
      .map((it, i) => ({ it, reason: picked[i] }))
      .filter(({ it }) => matches(categoryLabel(it.category), [it.business_name, categoryLabel(it.category), it.district]));
    body = (
      <View className="gap-3">
        {cards.length ? null : (
          <Txt tone="sub">{q ? '검색 결과가 없어요' : '이 업종의 추천 가게가 아직 없어요'}</Txt>
        )}
        {cards.map(({ it, reason }) => (
          <Card
            key={it.business_id}
            row
            gap={12}
            onPress={() => router.push(`/store/${it.business_id}`)}
            accessibilityLabel={`${it.business_name} 가게 프로필`}
          >
            {it.photo_url ? (
              <Image source={{ uri: it.photo_url }} style={{ width: 44, height: 44, borderRadius: 22 }} />
            ) : (
              <View className="h-11 w-11 rounded-full bg-sand" />
            )}
            <View className="flex-1 gap-1">
              <View className="flex-row flex-wrap items-center gap-2">
                <Txt v="bold">{it.business_name}</Txt>
                {it.is_example ? <Tag label="예시" /> : null}
              </View>
              <Txt tone="sub">
                {categoryLabel(it.category)}
                {it.district ? ` · ${it.district}` : ''}
              </Txt>
              {reason ? <Tag label={reasonLabel(reason)} /> : null}
            </View>
            <Icon name="icon-chevron-right" size={24} />
          </Card>
        ))}
        {!moreLoading && (!more || !moreStores) ? (
          <Button label="추천 파트너 더 보기" variant="ghost" onPress={() => void showMore()} />
        ) : moreLoading ? (
          <Txt tone="sub">더 찾고 있어요…</Txt>
        ) : moreStores?.length === 0 ? (
          <Txt tone="sub">더 추천할 가게가 없어요</Txt>
        ) : null}
      </View>
    );
  }
  return (
    <>
      <View className="h-12 flex-row items-center gap-2 rounded-lg border border-outline bg-white px-3">
        <TextInput
          value={query}
          onChangeText={setQuery}
          placeholder="어떤 업종을 찾고 계신가요?"
          placeholderTextColor={C.textSub}
          returnKeyType="search"
          autoCorrect={false}
          autoCapitalize="none"
          accessibilityLabel="가게 검색"
          className="h-full flex-1 text-[15px] text-ink"
          style={{ fontFamily: 'NotoSansKR_400Regular' }} // ui.tsx의 FONT_REGULAR (export 안 돼 있어요)
        />
        <Icon name="icon-search" size={24} />
      </View>
      {/* 화면 가장자리까지 스크롤되게 좌우 여백(20)을 상쇄해요 */}
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        keyboardShouldPersistTaps="handled" // 키보드가 열려 있어도 칩이 한 번에 눌려요
        style={{ marginHorizontal: -20, flexGrow: 0 }}
        contentContainerStyle={{ paddingHorizontal: 20, gap: 8 }}
      >
        {CHIPS.map((c) => (
          <Chip
            key={c}
            label={c}
            on={chip === c}
            onPress={() => {
              Keyboard.dismiss();
              setChip(c);
            }}
          />
        ))}
      </ScrollView>
      {body}
    </>
  );
}

function RecruitBoard() {
  const { toast } = useApp();
  const notReady = () => toast('(구현 예정)');
  return (
    <>
      <Pressable onPress={notReady} accessibilityRole="button" className="h-[30px] flex-row items-center justify-between">
        <Txt v="bold">새로운 협업 모집</Txt>
        <View className="flex-row items-center gap-0.5">
          <Txt tone="sub">최신순</Txt>
          <Icon name="icon-chevron-down" size={24} />
        </View>
      </Pressable>
      <View className="gap-3">
        {POSTS.map((p, i) => (
          <Card key={i} gap={4} onPress={() => router.push(`/post/${i}`)}>
            <Txt v="bold">{p.title}</Txt>
            <Txt tone="sub">
              {STORES[p.store].name} · 러브콜 {p.calls}개
            </Txt>
          </Card>
        ))}
      </View>
      {/* 떠 있는 버튼에 마지막 카드가 가려지지 않게 */}
      <View className="h-14" />
    </>
  );
}

export default function Explore() {
  const { state, update, toast } = useApp();
  return (
    <View className="flex-1">
      <Screen
        title="탐색"
        back={false}
        big
        inTab
        gap={20}
        right={
          <Pressable
            onPress={() => toast('(구현 예정)')}
            accessibilityRole="button"
            accessibilityLabel="필터"
            className="h-7 w-7 items-center justify-center"
          >
            <Icon name="icon-filter" size={24} />
          </Pressable>
        }
        below={
          <View className="h-[50px] flex-row items-start gap-7 bg-white px-5" accessibilityRole="tablist">
            {TABS.map((t) => {
              const on = state.exploreMode === t.mode;
              return (
                <Pressable
                  key={t.mode}
                  onPress={() => update({ exploreMode: t.mode })}
                  accessibilityRole="tab"
                  accessibilityState={{ selected: on }}
                  className={on ? 'border-b-2 border-charcoal pb-2.5 pt-3' : 'py-3'}
                >
                  {on ? (
                    <Txt v="bold">{t.label}</Txt>
                  ) : (
                    <Txt tone="sub" style={{ fontSize: 16, lineHeight: 22 }}>
                      {t.label}
                    </Txt>
                  )}
                </Pressable>
              );
            })}
          </View>
        }
      >
        {state.exploreMode === 'AI 추천' ? <Recommendations /> : <RecruitBoard />}
      </Screen>
      {state.exploreMode === '모집 게시판' && (
        <Pressable
          onPress={() => toast('모집글 작성 화면은 다음 버전에서 열려요')}
          accessibilityRole="button"
          className="absolute bottom-4 right-5 flex-row items-center gap-1 rounded-full bg-charcoal py-3 pl-4 pr-5 active:opacity-80"
        >
          <Icon name="icon-plus" size={24} />
          <Txt v="bold" tone="white">
            모집글 쓰기
          </Txt>
        </Pressable>
      )}
    </View>
  );
}

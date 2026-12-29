// 05 홈 — live Figma 기준
import { Image, View } from 'react-native';
import { router } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { STORES, type StoreId } from '@/data';
import { useDemoFlow } from '@/state/demoFlow';
import { useOpenRecommendations } from '@/state/useOpenRecommendations';
import { categoryLabel, reasonLabel } from '@/lib/labels';
import { C } from '@/lib/colors';
import { Button, Card, Screen, Tag, Txt } from '@/components/ui';

// Figma 사진 자리: #F2F2F2 + #BFBFBF 테두리 (공통 Placeholder는 색이 달라서 여기서 그려요)
function Photo({ width, height, uri }: { width?: number; height: number; uri?: string | null }) {
  return (
    <View
      className="items-center justify-center overflow-hidden rounded-lg border border-outline"
      style={{ width, height, backgroundColor: '#F2F2F2' }}
    >
      {uri ? <Image source={{ uri }} style={{ width: '100%', height: '100%' }} resizeMode="cover" /> : <Txt tone="sub">사진</Txt>}
    </View>
  );
}

const OUTLINE = { borderColor: C.outline };

export default function Home() {
  const { state, update } = useApp();
  const { myBusiness } = useDemoFlow();
  // 탐색 탭과 같은 목록: 이미 요청이 오간 가게는 빼요.
  const { items } = useOpenRecommendations();

  const firstCode = items[0]?.reason_codes[0];
  const firstNote = firstCode ? reasonLabel(firstCode) : null;
  // 두 번째 카드는 첫 카드와 다른 이유를 먼저 보여주고, 없으면 자기 첫 이유를 써요.
  const noteFor = (codes: string[], i: number) => {
    const labels = codes.map(reasonLabel);
    return (i === 1 ? labels.find((l) => l !== firstNote) : undefined) ?? labels[0] ?? null;
  };
  // 불러오는 중·오류·빈 목록이면 고정 예시 카드를 보여줘서 화면이 비지 않게 해요.
  const partners = items.length
    ? items.slice(0, 2).map((it, i) => ({
        id: String(it.business_id),
        name: it.business_name,
        meta: [categoryLabel(it.category), it.district].filter(Boolean).join(' · '),
        note: noteFor(it.reason_codes, i),
        photo: it.photo_url,
        example: it.is_example === true,
      }))
    : (['gyeol', 'moa'] as StoreId[]).map((id) => ({
        id,
        name: STORES[id].name,
        meta: STORES[id].cat,
        note: id === 'moa' ? '지난 수락 이력' : STORES[id].badge,
        photo: null as string | null,
        example: false,
      }));

  return (
    <Screen title="홈" back={false} big inTab gap={20}>
      <View className="gap-0.5">
        <Txt v="bold">{myBusiness?.name ?? (state.form.storeName || '성수 봄빵 베이커리')} 사장님</Txt>
        <Txt tone="sub">오늘 추천 협업 파트너가 {items.length || 3}곳 있어요</Txt>
      </View>

      <Txt v="bold">AI 추천 협업 파트너</Txt>
      <View className="flex-row gap-3">
        {partners.map((p) => (
          <View key={p.id} className="flex-1">
            <Card
              pad="md"
              gap={6}
              style={[OUTLINE, { flexGrow: 1 }]}
              onPress={() => router.push(`/store/${p.id}`)}
              accessibilityLabel={`${p.name} 가게 프로필`}
            >
              <Photo height={72} uri={p.photo} />
              <View className="flex-row flex-wrap items-center gap-2">
                <Txt v="bold">{p.name}</Txt>
                {p.example ? <Tag label="예시" /> : null}
              </View>
              <Txt tone="sub">{p.meta}</Txt>
              {p.note ? <Txt>{p.note}</Txt> : null}
            </Card>
          </View>
        ))}
        {/* 추천이 1곳뿐이어도 카드 폭은 절반으로 */}
        {partners.length === 1 && <View className="flex-1" />}
      </View>
      <Button
        label="AI 추천 파트너 전체 보기"
        onPress={() => {
          update({ exploreMode: 'AI 추천' });
          router.navigate('/explore');
        }}
      />

      <Txt v="bold">새로운 협업 기회</Txt>
      <Card pad="md" row gap={12} style={OUTLINE} onPress={() => router.push('/post/0')}>
        <Photo width={48} height={48} />
        <View className="flex-1">
          <Txt v="bold">봄 한정 상품 같이 만들 가게 구해요</Txt>
          <Txt tone="sub">가죽공방 결 · 러브콜 3개</Txt>
        </View>
      </Card>
      <Card pad="md" gap={2} style={OUTLINE}>
        <Txt v="bold">이번 주 동네 소식</Txt>
        <Txt tone="sub">성수 플리마켓 4월 12일 · 봄 시즌 협업 적기</Txt>
      </Card>
    </Screen>
  );
}

// 07 가게 프로필
import { useCallback, useState } from 'react';
import { Image, Pressable, View } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { REQUEST_MESSAGES, STORES, type StoreId } from '@/data';
import { ApiError, lastRequestId, userMessage } from '@/lib/api';
import { getMatchReasons } from '@/lib/endpoints';
import type { StoreItem } from '@/lib/moreStores';
import { categoryLabel, reasonLabel } from '@/lib/labels';
import { Icon } from '@/components/icons';
import { CtaBar, Screen, Tag, Txt } from '@/components/ui';

// README(FD-03) 고정 문구: 코드별 설명
const REASON_DESC: Record<string, string> = {
  category_fit: '서로 다른 업종이라 함께 상품이나 프로모션을 기획해 볼 수 있어요.',
  complementary_customers: '서로의 고객에게 새로 소개하기 좋은 조합이에요.',
  customer_overlap: '두 가게가 입력한 주요 고객층이 비슷해요.',
  mood_similar: '두 가게가 고른 가게 분위기가 비슷해요.',
  hot_time_overlap: '손님이 많은 시간대가 겹쳐 함께 이벤트를 열기 좋아요.',
  slow_time_overlap: '한가한 시간대가 겹쳐 그 시간을 함께 채워 볼 수 있어요.',
  general_fit: '여러 조건이 고르게 잘 맞아요.',
};
const reasonDesc = (code: string, district: string | null) =>
  code === 'same_district'
    ? `${district ? `두 가게 모두 ${district}에` : '두 가게가 같은 동네에'} 있어 함께 방문하는 이벤트를 고려할 수 있어요.`
    : REASON_DESC[code];

// 마지막 글자가 받침 있는 한글이면 '과', 아니면 '와'
const wa = (name: string) => {
  const c = name.trim().charCodeAt(name.trim().length - 1) - 0xac00;
  return c >= 0 && c <= 11171 && c % 28 !== 0 ? '과' : '와';
};

const Divider = () => <View className="h-px bg-divider" />;

function BookmarkButton({ onPress }: { onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      hitSlop={12}
      accessibilityRole="button"
      accessibilityLabel="저장"
      className="h-7 w-7 items-center justify-center"
    >
      <Icon name="icon-bookmark" />
    </Pressable>
  );
}

function ImageArea({ uri, empty = '가게가 직접 등록한 대표 이미지' }: { uri?: string | null; empty?: string }) {
  if (uri) return <Image source={{ uri }} style={{ height: 140, borderRadius: 8 }} resizeMode="cover" />;
  return (
    <View className="h-[140px] items-center justify-center gap-2 rounded-lg border border-outline bg-[#f2f2f2]">
      <Icon name="icon-image" />
      <Txt tone="sub">{empty}</Txt>
    </View>
  );
}

function Intro({ name, sub, example }: { name: string; sub: string; example?: boolean }) {
  return (
    <View className="flex-row items-center justify-between gap-3">
      <View className="flex-shrink flex-row flex-wrap items-center gap-2">
        <Txt v="h24" className="flex-shrink">
          {name}
        </Txt>
        {example ? <Tag label="예시" /> : null}
      </View>
      <Txt tone="sub">{sub}</Txt>
    </View>
  );
}

function Why({ myName, items }: { myName: string; items: { title: string; desc?: string }[] }) {
  return (
    <View className="gap-4">
      <View className="flex-row items-center gap-2">
        <Icon name="icon-ai" size={20} />
        <Txt v="bold" className="flex-1">{`${myName}${wa(myName)} 잘 맞는 이유`}</Txt>
      </View>
      {items.map((it, i) => (
        <View key={it.title} className="gap-4">
          {i > 0 && <Divider />}
          <View className="flex-row items-start gap-3">
            <Icon name="icon-check-circle" size={20} />
            <View className="flex-1 gap-1">
              <Txt v="bold">{it.title}</Txt>
              {it.desc ? <Txt tone="sub">{it.desc}</Txt> : null}
            </View>
          </View>
        </View>
      ))}
    </View>
  );
}

function Info({ rows }: { rows: [string, string][] }) {
  return (
    <View className="gap-3">
      <Txt v="bold">가게 정보</Txt>
      {rows.map(([k, v]) => (
        <View key={k} className="flex-row justify-between gap-3">
          <Txt tone="sub">{k}</Txt>
          <Txt className="flex-shrink text-right">{v}</Txt>
        </View>
      ))}
    </View>
  );
}

export default function StoreProfile() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { recommendations, moreStores } = useDemoFlow();
  // 숫자 id이고 추천 목록에 있으면 서버 모드, 아니면 기존 고정 데이터 (home.tsx는 'gyeol' 같은 StoreId로 와요)
  const found: StoreItem | undefined = /^\d+$/.test(id ?? '')
    ? [...(recommendations?.items ?? []), ...(moreStores ?? [])].find((it) => it.business_id === Number(id))
    : undefined;
  // 보는 동안 추천 목록이 새로 바뀌어도 이 화면은 처음 찾은 가게를 계속 보여줘요
  const [kept, setKept] = useState(found);
  if (found && !kept) setKept(found);
  const item = found ?? kept;
  return item ? <ServerStore item={item} /> : <FixedStore id={id as StoreId} />;
}

function ServerStore({ item }: { item: StoreItem }) {
  const { toast } = useApp();
  const { myBusiness, setRequestTarget } = useDemoFlow();
  const [codes, setCodes] = useState<string[] | null>(null); // null = 불러오는 중
  const myId = myBusiness?.id;

  useFocusEffect(
    useCallback(() => {
      if (myId === undefined) return;
      let alive = true;
      const done = (reasons: string[], status: number, fallback: boolean) => {
        if (__DEV__) {
          console.log(
            `[store] E-12 id=${item.business_id} status=${status} reasons=${reasons.length} fallback=${fallback ? 'yes' : 'no'} requestId=${lastRequestId}`,
          );
        }
        setCodes(reasons);
      };
      getMatchReasons(item.business_id, myId).then(
        (r) => alive && done(r.reason_codes, 200, false),
        (e) => {
          if (!alive) return;
          const status = e instanceof ApiError ? e.status : 0;
          // 대기 중인 요청이 있는 쌍은 404예요. 조용히 추천 스냅샷의 이유를 써요.
          if (status !== 404) toast(userMessage(e));
          done(item.reason_codes, status, true);
        },
      );
      return () => {
        alive = false;
      };
    }, [item, myId, toast]),
  );

  const request = () => {
    setRequestTarget({ businessId: item.business_id, matchId: item.match_id, businessName: item.business_name });
    router.push('/request');
  };

  const cat = categoryLabel(item.category);
  return (
    <Screen
      title="가게 프로필"
      gap={20}
      right={<BookmarkButton onPress={() => toast('(구현 예정)')} />}
      footer={<CtaBar primary={{ label: '협업 제안하기', onPress: request }} />}
    >
      <ImageArea uri={item.photo_url} empty="아직 등록한 사진이 없어요" />
      <Intro name={item.business_name} sub={item.district ? `${cat} · ${item.district}` : cat} example={item.is_example === true} />
      <Divider />
      {codes === null ? (
        <Txt tone="sub">추천 이유를 불러오고 있어요</Txt>
      ) : (
        <Why
          myName={myBusiness?.name ?? '내 가게'}
          items={codes.slice(0, 3).map((c) => ({ title: reasonLabel(c), desc: reasonDesc(c, item.district) }))}
        />
      )}
      <Divider />
      <Info rows={[['업종', cat], ...(item.district ? ([['위치', item.district]] as [string, string][]) : [])]} />
      <Divider />
      <View className="gap-3">
        <Txt v="bold">협업 이력</Txt>
        <Txt tone="sub">
          {item.past_collaboration ? '이 가게와 협업한 이력이 있어요.' : '등록된 협업 이력이 아직 없어요.'}
        </Txt>
      </View>
    </Screen>
  );
}

function FixedStore({ id }: { id: StoreId }) {
  const { state, update, toggle, toast } = useApp();
  const s = STORES[id] ?? STORES.gyeol;
  const key = `store:${s.id}`;
  const saved = state.saved.includes(key);

  const request = () => {
    update((st) => ({
      storeId: s.id,
      msgIdx: 0,
      reqType: '한정 상품',
      form: { ...st.form, message: REQUEST_MESSAGES[0](s) },
    }));
    router.push('/request');
  };
  const save = () => {
    toggle('saved', key);
    toast(saved ? '저장을 취소했어요' : '내 가게에 저장했어요');
  };

  const { myBusiness } = useDemoFlow();

  return (
    <Screen
      title="가게 프로필"
      gap={20}
      right={<BookmarkButton onPress={save} />}
      footer={<CtaBar primary={{ label: '협업 제안하기', onPress: request }} />}
    >
      <ImageArea />
      <Intro name={s.name} sub={`${s.cat} · 성수동`} />
      <Divider />
      <Why myName={myBusiness?.name ?? '내 가게'} items={s.reasons.slice(0, 3).map((title) => ({ title }))} />
      <Divider />
      <Info
        rows={[
          ['업종', s.cat],
          ['위치', '성수동'],
        ]}
      />
    </Screen>
  );
}

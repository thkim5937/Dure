// 07 가게 프로필
import { useCallback, useState } from 'react';
import { Image } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { REQUEST_MESSAGES, STORES, type StoreId } from '@/data';
import { ApiError, lastRequestId, userMessage } from '@/lib/api';
import { getMatchReasons, type RecommendationItem } from '@/lib/endpoints';
import { categoryLabel, reasonLabel } from '@/lib/labels';
import { Card, CtaBar, Placeholder, Screen, StaticChips, StoreHead, Txt } from '@/components/ui';

export default function StoreProfile() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { recommendations } = useDemoFlow();
  // 숫자 id이고 추천 목록에 있으면 서버 모드, 아니면 기존 고정 데이터 (home.tsx는 'gyeol' 같은 StoreId로 와요)
  const item = /^\d+$/.test(id ?? '') ? recommendations?.items.find((it) => it.business_id === Number(id)) : undefined;
  return item ? <ServerStore item={item} /> : <FixedStore id={id as StoreId} />;
}

function ServerStore({ item }: { item: RecommendationItem }) {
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

  return (
    <Screen title="가게 프로필" gap={12} footer={<CtaBar primary={{ label: '협업 요청 보내기', onPress: request }} />}>
      {item.photo_url ? (
        <Image source={{ uri: item.photo_url }} style={{ height: 100, borderRadius: 8 }} />
      ) : (
        <Placeholder label="가게 대표 사진" height={100} />
      )}
      <StoreHead name={item.business_name} sub={`${categoryLabel(item.category)}${item.district ? ` · ${item.district}` : ''}`} />
      <Card gap={2}>
        <Txt v="bold">AI 추천 이유</Txt>
        {codes === null ? (
          <Txt tone="sub">추천 이유를 불러오고 있어요</Txt>
        ) : (
          codes.map((c) => <Txt key={c}>{reasonLabel(c)}</Txt>)
        )}
      </Card>
      <StaticChips items={[categoryLabel(item.category), ...(item.district ? [item.district] : [])]} />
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

  return (
    <Screen
      title="가게 프로필"
      gap={12}
      footer={
        <CtaBar
          primary={{ label: '협업 요청 보내기', onPress: request }}
          secondary={{ label: saved ? '저장됨' : '저장하기', onPress: save }}
        />
      }
    >
      <Placeholder label="가게 대표 사진" height={100} />
      <StoreHead name={s.name} sub={`${s.cat} · 성수동 · ${s.walk}`} />
      <Card gap={2}>
        <Txt v="bold">AI 추천 이유</Txt>
        {s.reasons.map((r) => (
          <Txt key={r}>{r}</Txt>
        ))}
      </Card>
      <Txt>{s.desc}</Txt>
      <StaticChips items={s.tags} />
    </Screen>
  );
}

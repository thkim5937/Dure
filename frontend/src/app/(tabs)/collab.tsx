// 20 협업 탭: 받은 요청 · 보낸 요청 · 진행 · 지난 협업
import { View } from 'react-native';
import { router } from 'expo-router';
import { useApp, type CollabFilter } from '@/state/AppContext';
import { IN_PROGRESS, MATCHES, PAST_COLLABS, RECEIVED_REQUESTS, SAMPLE_SENT, STORES } from '@/data';
import { Card, Chip, Screen, Tag, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { useDemoFlow } from '@/state/demoFlow';

const FILTERS: [CollabFilter, string][] = [
  ['recv', '받은 요청'],
  ['sent', '보낸 요청'],
  ['doing', '진행'],
  ['past', '지난 협업'],
];

/** 왼쪽 원, 가게 이름과 설명, 오른쪽에 아이콘이나 태그가 있는 목록 카드 */
function ListCard({
  title,
  detail,
  right,
  onPress,
}: {
  title: string;
  detail: string;
  right?: React.ReactNode;
  onPress?: () => void;
}) {
  return (
    <Card pad="md" row gap={12} onPress={onPress} style={{ minHeight: 70 }}>
      <View className="h-11 w-11 rounded-full bg-sand" />
      <View className="flex-1 gap-0.5">
        <Txt v="bold">{title}</Txt>
        <Txt tone="sub">{detail}</Txt>
      </View>
      {right}
    </Card>
  );
}

export default function CollabTab() {
  const { state, update } = useApp();
  const { currentRequest } = useDemoFlow();
  const f = state.collabFilter;

  // 방금 서버로 보낸 요청, 앱에서 보낸 요청, 예시 요청 순서예요
  const sent = [
    ...(currentRequest
      ? [{ name: currentRequest.businessName, detail: currentRequest.collaborationTypeLabel }]
      : []),
    ...[...state.sentList]
      .reverse()
      .map((r) => ({ name: STORES[r.storeId].name, detail: `${r.type} · ${r.when || '미정'}` })),
    ...SAMPLE_SENT,
  ];

  return (
    <Screen title="협업" back={false} big inTab gap={20}>
      {/* 네 칩을 한 줄에 똑같이 나눠 담아요 (좁은 폰에서도 줄바꿈 없이) */}
      <View className="h-[76px] flex-row items-center gap-2">
        {FILTERS.map(([k, label]) => (
          <Chip
            key={k}
            label={label}
            fill
            on={f === k}
            badge={k === 'doing' && f !== 'doing' ? '1' : undefined}
            onPress={() => update({ collabFilter: k })}
          />
        ))}
      </View>

      {f === 'recv' && (
        <>
          <Txt v="bold">받은 요청 {RECEIVED_REQUESTS.filter((r) => r.isNew).length}건</Txt>
          {RECEIVED_REQUESTS.map((r, i) => (
            <ListCard
              key={r.storeId}
              title={STORES[r.storeId].name}
              detail={r.detail}
              right={<Icon name="icon-plane" />}
              onPress={() => router.push(`/received/${i}`)}
            />
          ))}
        </>
      )}

      {f === 'sent' && (
        <>
          <Txt v="bold">보낸 요청</Txt>
          {sent.map((r, i) => (
            <ListCard key={i} title={r.name} detail={r.detail} right={<Icon name="icon-plane" />} />
          ))}
        </>
      )}

      {f === 'doing' && (
        <>
          <Txt v="bold">매치</Txt>
          {currentRequest && (
            <ListCard
              title={currentRequest.businessName}
              detail={currentRequest.collaborationTypeLabel}
              onPress={() => router.push('/ideas')}
            />
          )}
          {MATCHES.map((m) => (
            <ListCard
              key={m.storeId}
              title={STORES[m.storeId].name}
              detail={m.detail}
              onPress={() => {
                update({ storeId: m.storeId, activeCollab: null });
                router.push('/ideas');
              }}
            />
          ))}
          <Txt v="bold" className="mt-11">
            진행 중
          </Txt>
          {IN_PROGRESS.map((c) => (
            <ListCard
              key={c.name}
              title={c.name}
              detail={c.detail ?? ''}
              right={
                <View>
                  <Tag label="확인함" />
                </View>
              }
              onPress={() => {
                update({ activeCollab: c });
                router.push('/collab-detail');
              }}
            />
          ))}
        </>
      )}

      {f === 'past' && (
        <>
          <Txt v="bold">지난 협업 {PAST_COLLABS.length}건</Txt>
          {PAST_COLLABS.map((c) => (
            <ListCard
              key={c.name}
              title={c.name}
              detail={c.detail ?? ''}
              right={
                <Txt v="bold">성과 보기</Txt>
              }
              onPress={() => {
                update({ activeCollab: c });
                router.push('/results');
              }}
            />
          ))}
        </>
      )}
    </Screen>
  );
}

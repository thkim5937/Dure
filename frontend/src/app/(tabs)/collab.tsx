// 20 협업 탭: 받은 요청 · 보낸 요청 · 진행 · 지난 협업
import { useCallback, useState } from 'react';
import { View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { useApp, type CollabFilter } from '@/state/AppContext';
import { IN_PROGRESS, MATCHES, PAST_COLLABS, RECEIVED_REQUESTS, SAMPLE_SENT, STORES } from '@/data';
import { Card, Chip, Screen, Tag, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { useDemoFlow } from '@/state/demoFlow';
import { categoryLabel } from '@/lib/labels';
import { loadReceivedRequests, loadRequestAccepted, type ReceivedRequest } from '@/lib/receivedRequests';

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
  detailLines,
  right,
  onPress,
}: {
  title: string;
  detail: string;
  detailLines?: number;
  right?: React.ReactNode;
  onPress?: () => void;
}) {
  return (
    <Card pad="md" row gap={12} onPress={onPress} style={{ minHeight: 70 }}>
      <View className="h-11 w-11 rounded-full bg-sand" />
      <View className="flex-1 gap-0.5">
        <Txt v="bold">{title}</Txt>
        <Txt tone="sub" numberOfLines={detailLines}>
          {detail}
        </Txt>
      </View>
      {right}
    </Card>
  );
}

export default function CollabTab() {
  const { state, update } = useApp();
  const { currentRequest, myBusiness } = useDemoFlow();
  const f = state.collabFilter;

  // 화면에 돌아올 때마다 다시 읽어요 (DB 초기화 뒤에도 새 요청이 보이도록)
  const bizId = myBusiness?.id;
  const [received, setReceived] = useState<{ bizId: number; rows: ReceivedRequest[] }>();
  useFocusEffect(
    useCallback(() => {
      if (bizId === undefined) return;
      let alive = true;
      loadReceivedRequests(bizId).then((rows) => {
        if (alive) setReceived({ bizId, rows });
      });
      return () => {
        alive = false;
      };
    }, [bizId]),
  );
  // 상대가 수락한 요청만 진행(매치)에 올려요. 탭에 들어오거나 칩을 바꿀 때마다 다시 확인해요.
  const requestId = currentRequest?.requestId;
  const partnerId = currentRequest?.businessId;
  const [checked, setChecked] = useState<{ requestId: number; accepted: boolean }>();
  useFocusEffect(
    useCallback(() => {
      if (requestId === undefined || partnerId === undefined) return;
      let alive = true;
      loadRequestAccepted(requestId, partnerId).then((accepted) => {
        if (alive && accepted !== undefined) setChecked({ requestId, accepted });
      });
      return () => {
        alive = false;
      };
      // eslint-disable-next-line react-hooks/exhaustive-deps -- f: 칩을 바꿀 때도 다시 읽어요
    }, [requestId, partnerId, f]),
  );
  const requestAccepted = checked && checked.requestId === requestId ? checked.accepted : false;
  // 계정이 바뀌면 이전 가게의 요청은 보여주지 않아요
  const pending = received && received.bizId === bizId ? received.rows : [];

  // 방금 서버로 보낸 요청(수락 전), 앱에서 보낸 요청, 예시 요청 순서예요
  const sent = [
    ...(currentRequest && !requestAccepted
      ? [{ name: currentRequest.businessName, detail: currentRequest.collaborationTypeLabel }]
      : []),
    ...[...state.sentList]
      .reverse()
      .map((r) => ({ name: STORES[r.storeId].name, detail: `${r.type} · ${r.when || '미정'}` })),
    ...SAMPLE_SENT,
  ];

  // 수락한 요청은 받은 요청에서 빼고, 최근에 수락한 것부터 진행에 보여줘요
  const accepted = [...state.acceptedRecv].reverse().map((i) => RECEIVED_REQUESTS[i]);
  const matches = MATCHES.filter((m) => !accepted.some((r) => r.storeId === m.storeId));
  const newCount =
    pending.length + RECEIVED_REQUESTS.filter((r, i) => r.isNew && !state.acceptedRecv.includes(i)).length;
  const openIdeas = (storeId: (typeof MATCHES)[number]['storeId']) => {
    update({ storeId, activeCollab: null });
    router.push({ pathname: '/ideas', params: { sample: '1' } }); // 예시 카드는 예시 아이디어 화면
  };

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
            badge={k === 'doing' && f !== 'doing' ? String(1 + state.acceptedRecv.length) : undefined}
            onPress={() => update({ collabFilter: k })}
          />
        ))}
      </View>

      {f === 'recv' && (
        <>
          <Txt v="bold">받은 요청 {newCount}건</Txt>
          {pending.map((r) => (
            <ListCard
              key={`request-${r.id}`}
              title={r.senderName}
              detail={[categoryLabel(r.senderCategory), r.message].filter(Boolean).join(' · ')}
              detailLines={1}
              right={<Icon name="icon-plane" />}
              onPress={() => router.push({ pathname: '/received-request', params: { id: String(r.id) } })}
            />
          ))}
          {RECEIVED_REQUESTS.map((r, i) =>
            state.acceptedRecv.includes(i) ? null : (
              <ListCard
                key={r.storeId}
                title={STORES[r.storeId].name}
                detail={r.detail}
                right={<Icon name="icon-plane" />}
                onPress={() => router.push(`/received/${i}`)}
              />
            ),
          )}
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
          {accepted.map((r) => (
            <ListCard
              key={r.storeId}
              title={STORES[r.storeId].name}
              detail={r.detail}
              onPress={() => openIdeas(r.storeId)}
            />
          ))}
          {currentRequest && requestAccepted && (
            <ListCard
              title={currentRequest.businessName}
              detail={currentRequest.collaborationTypeLabel}
              onPress={() => router.push('/ideas')}
            />
          )}
          {matches.map((m) => (
            <ListCard
              key={m.storeId}
              title={STORES[m.storeId].name}
              detail={m.detail}
              onPress={() => openIdeas(m.storeId)}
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

// 20 협업 탭: 받은 요청 · 보낸 요청 · 진행 · 지난 협업 (서버 데이터만 써요)
import { useCallback, useRef, useState } from 'react';
import { Alert, Pressable, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { useApp, type CollabFilter } from '@/state/AppContext';
import { Button, Card, Chip, Screen, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { useDemoFlow } from '@/state/demoFlow';
import { categoryLabel, collabTypeLabel } from '@/lib/labels';
import { ApiError, lastRequestId, userMessage } from '@/lib/api';
import { cancelCollabRequest } from '@/lib/endpoints';
import { loadCollabs, type CollabItem, type Collabs } from '@/lib/collabs';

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

const typeLabels = (c: CollabItem) => c.collaborationTypes.map(collabTypeLabel).join(' · ');
const progressDetail = (c: CollabItem) => c.ideaTitle || c.projectTitle || typeLabels(c);

export default function CollabTab() {
  const { state, update, toast } = useApp();
  const { myBusiness, myBusinessError, currentRequest, setCurrentRequest, setSelectedIdea } = useDemoFlow();
  const f = state.collabFilter;
  const bizId = myBusiness?.id;

  // 계정이 바뀌면 이전 가게의 행은 보여주지 않도록 가게 id로 묶어요. 다시 읽기에 실패해도 이전 행은 남겨요.
  const [loaded, setLoaded] = useState<{ bizId: number; data: Collabs }>();
  const [failed, setFailed] = useState<{ bizId: number; message: string }>();
  const [tick, setTick] = useState(0); // 다시 시도 버튼
  useFocusEffect(
    useCallback(() => {
      if (bizId === undefined) return;
      let alive = true;
      loadCollabs(bizId)
        .then((data) => {
          if (!alive) return;
          setLoaded({ bizId, data });
          setFailed(undefined);
          if (__DEV__) {
            const n = (k: keyof Collabs) => data[k].length;
            console.log(
              `[collab] load ok received=${n('received')} sent=${n('sent')} matches=${n('matches')} doing=${n('doing')} past=${n('past')}`,
            );
          }
        })
        .catch((e) => {
          if (!alive) return;
          const message = (e as { message?: string }).message ?? String(e);
          setFailed({ bizId, message });
          if (__DEV__) console.log(`[collab] load failed: ${message}`);
        });
      return () => {
        alive = false;
      };
      // eslint-disable-next-line react-hooks/exhaustive-deps -- f: 칩을 바꿀 때, tick: 다시 시도할 때도 읽어요
    }, [bizId, f, tick]),
  );
  const data = loaded && loaded.bizId === bizId ? loaded.data : undefined;
  const error = failed && failed.bizId === bizId ? failed.message : undefined;

  const openProgress = (c: CollabItem) => {
    setCurrentRequest({
      requestId: c.requestId,
      status: 'pending',
      businessId: c.partnerId,
      businessName: c.partnerName,
      collaborationTypeLabel: typeLabels(c),
    });
  };
  const cancelingRef = useRef(false); // 더블 탭 방지
  const cancel = async (c: CollabItem) => {
    if (cancelingRef.current) return;
    cancelingRef.current = true;
    try {
      await cancelCollabRequest(c.requestId);
      if (__DEV__) console.log(`[collab] E-16 status=200 requestId=${lastRequestId}`);
      toast('요청을 취소했어요');
      if (currentRequest?.requestId === c.requestId) setCurrentRequest(null);
    } catch (e) {
      if (__DEV__) console.log(`[collab] E-16 status=${e instanceof ApiError ? e.status : 0} requestId=${lastRequestId}`);
      toast(userMessage(e));
    } finally {
      cancelingRef.current = false;
      setTick((t) => t + 1);
    }
  };
  const confirmCancel = (c: CollabItem) =>
    Alert.alert('보낸 요청을 취소할까요?', undefined, [
      { text: '닫기', style: 'cancel' },
      { text: '요청 취소', style: 'destructive', onPress: () => cancel(c) },
    ]);
  const empty = (text: string) => <Txt tone="sub">{text}</Txt>;

  const renderBody = () => {
    if (!myBusiness) return <Txt tone="sub">{myBusinessError ?? '내 가게를 불러오는 중이에요'}</Txt>;
    if (!data && !error) return <Txt tone="sub">불러오는 중이에요</Txt>;
    return (
      <>
        {error && (
          <View className="gap-2">
            <Txt tone="sub">협업을 불러오지 못했어요</Txt>
            <Button label="다시 시도" variant="secondary" onPress={() => setTick((t) => t + 1)} />
          </View>
        )}
        {data && f === 'recv' && (
          <>
            <Txt v="bold">받은 요청 {data.received.length}건</Txt>
            {!data.received.length && empty('받은 요청이 없어요')}
            {data.received.map((c) => (
              <ListCard
                key={c.requestId}
                title={c.partnerName}
                detail={[categoryLabel(c.partnerCategory), c.message].filter(Boolean).join(' · ')}
                detailLines={1}
                right={<Icon name="icon-plane" />}
                onPress={() => router.push({ pathname: '/received-request', params: { id: String(c.requestId) } })}
              />
            ))}
          </>
        )}
        {data && f === 'sent' && (
          <>
            <Txt v="bold">보낸 요청</Txt>
            {!data.sent.length && empty('보낸 요청이 없어요')}
            {data.sent.map((c) => (
              <ListCard
                key={c.requestId}
                title={c.partnerName}
                detail={typeLabels(c)}
                right={
                  <Pressable accessibilityRole="button" hitSlop={8} onPress={() => confirmCancel(c)}>
                    <Txt tone="sub">취소</Txt>
                  </Pressable>
                }
              />
            ))}
          </>
        )}
        {data && f === 'doing' && (
          <>
            <Txt v="bold">매치</Txt>
            {!data.matches.length && empty('아직 매치가 없어요')}
            {data.matches.map((c) => (
              <ListCard
                key={c.requestId}
                title={c.partnerName}
                detail={typeLabels(c)}
                onPress={() => {
                  openProgress(c);
                  router.push('/ideas');
                }}
              />
            ))}
            <Txt v="bold" className="mt-11">
              진행 중
            </Txt>
            {!data.doing.length && empty('진행 중인 협업이 없어요')}
            {data.doing.map((c) => (
              <ListCard
                key={c.requestId}
                title={c.partnerName}
                detail={progressDetail(c)}
                onPress={() => {
                  openProgress(c);
                  if (c.ideaId !== null) setSelectedIdea(c.requestId, { ideaId: c.ideaId, stage: c.stage });
                  update({ activeCollab: { name: c.partnerName, title: progressDetail(c) } });
                  router.push('/collab-detail');
                }}
              />
            ))}
          </>
        )}
        {data && f === 'past' && (
          <>
            <Txt v="bold">지난 협업 {data.past.length}건</Txt>
            {!data.past.length && empty('지난 협업이 없어요')}
            {data.past.map((c) => (
              <ListCard key={c.requestId} title={c.partnerName} detail={progressDetail(c)} />
            ))}
          </>
        )}
      </>
    );
  };

  const doingCount = data ? data.matches.length + data.doing.length : 0;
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
            badge={k === 'doing' && doingCount > 0 ? String(doingCount) : undefined}
            onPress={() => update({ collabFilter: k })}
          />
        ))}
      </View>
      {renderBody()}
    </Screen>
  );
}

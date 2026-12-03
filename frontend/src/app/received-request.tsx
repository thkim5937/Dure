// 10 받은 요청 상세 (서버의 실제 요청). 예시 카드는 received/[idx]를 써요.
import { useEffect, useRef, useState } from 'react';
import { router, useLocalSearchParams } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { useSession } from '@/state/session';
import { Button, Card, CtaBar, InfoRow, Screen, StoreHead, Txt } from '@/components/ui';
import { categoryLabel, collabTypeLabel } from '@/lib/labels';
import { goBack } from '@/lib/nav';
import { ApiError, lastRequestId, userMessage } from '@/lib/api';
import { acceptCollabRequest } from '@/lib/endpoints';
import { findReceivedRequest, type ReceivedRequest } from '@/lib/receivedRequests';

export default function ReceivedRequestDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { toast } = useApp();
  const { loading: sessionLoading } = useSession();
  const { myBusiness, myBusinessLoading, setCurrentRequest } = useDemoFlow();
  const [accepting, setAccepting] = useState(false);
  const acceptingRef = useRef(false); // 더블 탭 방지: state보다 먼저 동기로 막아요
  const bizId = myBusiness?.id;
  const key = `${bizId}:${id}`;
  const [found, setFound] = useState<{ key: string; req: ReceivedRequest | null }>();

  useEffect(() => {
    if (bizId === undefined) return;
    let alive = true;
    findReceivedRequest(bizId, Number(id)).then((req) => {
      if (alive) setFound({ key: `${bizId}:${id}`, req });
    });
    return () => {
      alive = false;
    };
  }, [bizId, id]);

  const loading = bizId === undefined ? sessionLoading || myBusinessLoading : found?.key !== key;
  const req = found?.key === key ? found.req : null;

  if (loading || !req) {
    return (
      <Screen title="받은 요청" gap={14}>
        <Txt tone="sub">{loading ? '받은 요청을 불러오고 있어요' : '요청을 찾을 수 없어요.'}</Txt>
        {!loading && <Button label="뒤로 가기" variant="secondary" onPress={goBack} />}
      </Screen>
    );
  }

  const accept = async () => {
    if (acceptingRef.current) return;
    acceptingRef.current = true;
    setAccepting(true);
    try {
      const r = await acceptCollabRequest(req.id);
      if (__DEV__) {
        console.log(
          `[received] E-14 status=200 request_id=${r.request_id} project_id=${r.project_id} requestId=${lastRequestId}`,
        );
      }
      // status 타입은 'pending'뿐이고 읽는 화면은 없어요. 상대(businessId)는 보낸 가게예요.
      setCurrentRequest({
        requestId: req.id,
        status: 'pending',
        businessId: req.senderBusinessId,
        businessName: req.senderName,
        collaborationTypeLabel: req.collaborationTypes.map(collabTypeLabel).join(', '),
      });
      router.replace('/match');
    } catch (e) {
      if (__DEV__)
        console.log(`[received] E-14 status=${e instanceof ApiError ? e.status : 0} requestId=${lastRequestId}`);
      toast(userMessage(e));
      acceptingRef.current = false;
      setAccepting(false);
    }
  };

  return (
    <Screen
      title="받은 요청"
      gap={14}
      footer={
        <CtaBar primary={{ label: accepting ? '수락하는 중…' : '수락하기', onPress: accept, disabled: accepting }} />
      }
    >
      <StoreHead name={req.senderName} sub={categoryLabel(req.senderCategory)} />
      <Card gap={6}>
        <Txt v="bold">받은 메시지</Txt>
        <Txt>{req.message}</Txt>
      </Card>
      <Card pad="row">
        <InfoRow label="협업 유형" value={req.collaborationTypes.map(collabTypeLabel).join(', ') || '-'} />
      </Card>
    </Screen>
  );
}

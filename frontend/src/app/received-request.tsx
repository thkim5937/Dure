// 10 받은 요청 상세 (서버의 실제 요청). 예시 카드는 received/[idx]를 써요.
import { useEffect, useState } from 'react';
import { useLocalSearchParams } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { useSession } from '@/state/session';
import { Button, Card, CtaBar, InfoRow, Screen, StoreHead, Txt } from '@/components/ui';
import { categoryLabel, collabTypeLabel } from '@/lib/labels';
import { goBack } from '@/lib/nav';
import { findReceivedRequest, type ReceivedRequest } from '@/lib/receivedRequests';

export default function ReceivedRequestDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { toast } = useApp();
  const { loading: sessionLoading } = useSession();
  const { myBusiness, myBusinessLoading } = useDemoFlow();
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

  return (
    <Screen
      title="받은 요청"
      gap={14}
      // 수락 연동은 다음 단계예요
      footer={<CtaBar primary={{ label: '수락하기', onPress: () => toast('(구현 예정)') }} />}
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

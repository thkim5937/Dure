// 08 협업 요청 보내기
import { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useApp } from '@/state/AppContext';
import { useDemoFlow, type RequestTarget } from '@/state/demoFlow';
import { REQUEST_MESSAGES } from '@/data';
import { Button, Card, ChipGroup, CtaBar, Field, FormField, Placeholder, Screen, Txt } from '@/components/ui';
import { C } from '@/lib/colors';
import { ApiError, lastRequestId, userMessage } from '@/lib/api';
import { createCollabRequest, draftRequestMessage, type CollaborationType } from '@/lib/endpoints';

const TYPES = ['한정 상품', '팝업', '공동 이벤트', 'SNS 협업'];
const TYPE_MAP: Record<string, CollaborationType> = {
  '한정 상품': 'joint_product',
  팝업: 'pop_up',
  '공동 이벤트': 'joint_event',
  'SNS 협업': 'mutual_promotion',
};
const MAX_MESSAGE = 500; // E-13 message maxLength
const MAX_PERIOD = 50; // E-13 preferred_period maxLength

export default function CollabRequest() {
  const { requestTarget } = useDemoFlow();
  return requestTarget ? <ServerRequest target={requestTarget} /> : <FixedRequest />;
}

function ServerRequest({ target }: { target: RequestTarget }) {
  const { state, update, setForm, toast } = useApp();
  const { myBusiness, drafts, setDraft, setCurrentRequest } = useDemoFlow();
  const [drafting, setDrafting] = useState(false);
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false); // 더블 탭 방지: state보다 먼저 동기로 막아요
  const draftingRef = useRef(false);
  const alive = useRef(true);
  const cached = drafts[target.businessId];
  const disclosure = cached?.disclosure;
  const myId = myBusiness?.id;
  const typeKey = state.reqType;
  const form = state.form;

  const fetchDraft = async () => {
    if (myId === undefined || draftingRef.current) return;
    draftingRef.current = true;
    setDrafting(true);
    try {
      const r = await draftRequestMessage({
        sender_business_id: myId,
        receiver_business_id: target.businessId,
        collaboration_types: [TYPE_MAP[typeKey]],
      });
      if (__DEV__) {
        console.log(`[request] E-18 status=200 chars=${r.draft.length} requestId=${lastRequestId}`);
      }
      setDraft(target.businessId, { draft: r.draft, disclosure: r.disclosure });
      if (alive.current) setForm('message', r.draft);
    } catch (e) {
      if (__DEV__) {
        console.log(`[request] E-18 status=${e instanceof ApiError ? e.status : 0} chars=0 requestId=${lastRequestId}`);
      }
      if (alive.current) toast(userMessage(e));
    } finally {
      draftingRef.current = false;
      if (alive.current) setDrafting(false);
    }
  };

  // 대상마다 처음 들어올 때만 E-18을 불러요. 다시 들어오면 캐시를 써요.
  useEffect(() => {
    alive.current = true;
    if (cached) setForm('message', cached.draft);
    else if (myId !== undefined) void fetchDraft();
    return () => {
      alive.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 대상(또는 내 가게)이 바뀔 때만 실행
  }, [target.businessId, myId]);

  const over = form.message.length > MAX_MESSAGE;
  const periodOver = form.when.trim().length > MAX_PERIOD;

  const send = async () => {
    if (sendingRef.current || myId === undefined || over || periodOver) return;
    sendingRef.current = true;
    setSending(true);
    try {
      const message = form.message.trim();
      const period = form.when.trim();
      const r = await createCollabRequest({
        sender_business_id: myId,
        receiver_business_id: target.businessId,
        source: 'ai_recommendation',
        match_id: target.matchId,
        collaboration_types: [TYPE_MAP[typeKey]],
        ...(period ? { preferred_period: period } : {}),
        ...(message ? { message } : {}),
      });
      if (__DEV__) {
        console.log(`[request] E-13 status=201 code=ok request_id=${r.request_id} requestId=${lastRequestId}`);
      }
      setCurrentRequest({
        requestId: r.request_id,
        status: r.status,
        businessId: target.businessId,
        businessName: target.businessName,
        collaborationTypeLabel: typeKey,
      });
      router.replace('/request-sent');
    } catch (e) {
      if (__DEV__) {
        const err = e instanceof ApiError ? e : null;
        console.log(
          `[request] E-13 status=${err?.status ?? 0} code=${err?.code ?? 'UNKNOWN'} request_id=${err?.requestId ?? '-'} requestId=${lastRequestId}`,
        );
      }
      toast(userMessage(e));
      sendingRef.current = false;
      setSending(false);
    }
  };

  return (
    <Screen
      title="협업 요청"
      gap={14}
      footer={
        <CtaBar
          primary={{
            label: sending ? '보내는 중…' : '협업 요청 보내기',
            onPress: send,
            disabled: sending || over || periodOver || myId === undefined,
          }}
        />
      }
    >
      <Card pad="md" row gap={12}>
        <Placeholder label="로고" width={44} height={44} round />
        <View className="flex-1">
          <Txt tone="sub">받는 가게</Txt>
          <Txt v="bold">{target.businessName}</Txt>
        </View>
      </Card>
      <View className="gap-1.5">
        <Field
          label="요청 메시지 (AI 초안)"
          value={form.message}
          onChangeText={(v) => setForm('message', v)}
          placeholder={drafting ? '' : '메시지를 직접 써도 돼요'}
          multiline
        />
        {drafting && <Txt tone="sub">AI가 초안을 쓰고 있어요…</Txt>}
        {!!disclosure && !drafting && <Txt tone="sub">{disclosure}</Txt>}
        <Txt tone="sub" className="text-right">{`${form.message.length}/${MAX_MESSAGE}`}</Txt>
        {over && <Txt tone="sub">메시지는 500자까지 보낼 수 있어요. 조금 줄여 주세요.</Txt>}
      </View>
      <Button label="AI 초안 다시 쓰기" variant="ghost" onPress={() => void fetchDraft()} disabled={drafting} />
      <View className="gap-2">
        <Txt v="bold">협업 유형</Txt>
        <ChipGroup dark options={TYPES} value={typeKey} onChange={(t) => update({ reqType: t })} />
      </View>
      <FormField name="when" label="희망 시기" placeholder="예: 4월 첫째 주" />
      {periodOver && <Txt tone="sub">희망 시기는 50자까지 쓸 수 있어요.</Txt>}
      <View className="flex-row items-start gap-1.5">
        <Ionicons name="warning-outline" size={22} color={C.sub} />
        <Txt tone="sub" className="flex-1">
          협업 진행은 앱 밖에서 해요. 앱은 매칭과 아이디어를 도와드려요.
        </Txt>
      </View>
    </Screen>
  );
}

function FixedRequest() {
  const { state, store, update, setForm } = useApp();

  const rewrite = () => {
    // TODO: AI 메시지 초안 API 재호출
    const i = (state.msgIdx + 1) % REQUEST_MESSAGES.length;
    update({ msgIdx: i });
    setForm('message', REQUEST_MESSAGES[i](store));
  };
  const send = () => {
    // TODO: 협업 요청 생성 API
    update((s) => ({
      sentList: [...s.sentList, { storeId: store.id, type: s.reqType, when: s.form.when, via: 'request' }],
    }));
    router.replace('/request-sent');
  };

  return (
    <Screen title="협업 요청" gap={14} footer={<CtaBar primary={{ label: '협업 요청 보내기', onPress: send }} />}>
      <Card pad="md" row gap={12}>
        <Placeholder label="로고" width={44} height={44} round />
        <View className="flex-1">
          <Txt tone="sub">받는 가게</Txt>
          <Txt v="bold">{store.name}</Txt>
        </View>
      </Card>
      <FormField name="message" label="요청 메시지 (AI 초안)" multiline />
      <Button label="AI 초안 다시 쓰기" variant="ghost" onPress={rewrite} />
      <View className="gap-2">
        <Txt v="bold">협업 유형</Txt>
        <ChipGroup dark options={TYPES} value={state.reqType} onChange={(t) => update({ reqType: t })} />
      </View>
      <FormField name="when" label="희망 시기" placeholder="예: 4월 첫째 주" />
      <View className="flex-row items-start gap-1.5">
        <Ionicons name="warning-outline" size={22} color={C.sub} />
        <Txt tone="sub" className="flex-1">
          협업 진행은 앱 밖에서 해요. 앱은 매칭과 아이디어를 도와드려요.
        </Txt>
      </View>
    </Screen>
  );
}

// 08 협업 요청 보내기
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow, type RequestTarget } from '@/state/demoFlow';
import { MY_STORE, REQUEST_MESSAGES } from '@/data';
import { Button, CtaBar, Header, Tag, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { categoryLabel, reasonLabel } from '@/lib/labels';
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

const FONT_REGULAR = 'NotoSansKR_400Regular';
const AI_NOTICE = 'AI 작성 내용은 발송 전 검토·수정할 수 있어요.';
const OUT_NOTICE = '협업 진행은 앱 밖에서 해요. 앱은 매칭과 아이디어를 도와드려요.';

/** 08 화면 틀: 배경 #f7f7f7, 헤더(왼쪽 제목 + 작성 중 태그), 본문 padding 20 · gap 20 */
function Frame({ footer, children }: { footer: ReactNode; children: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <View className="flex-1 bg-[#f7f7f7]">
      <View className="bg-white" style={{ paddingTop: insets.top }}>
        <Header title="협업 제안서" big right={<Tag label="작성 중" />} />
      </View>
      <KeyboardAvoidingView className="flex-1" behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView
          className="flex-1"
          contentContainerStyle={{ padding: 20, gap: 20 }}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {children}
        </ScrollView>
        {footer}
      </KeyboardAvoidingView>
    </View>
  );
}

type Side = { name: string; category?: string; photo?: string | null };

function PairCard({ mine, other }: { mine: Side; other: Side }) {
  return (
    <View className="flex-row items-center gap-2 rounded-xl border border-[#e5e5e5] bg-white p-3">
      <StoreCol {...mine} />
      <Txt tone="sub">→</Txt>
      <StoreCol {...other} />
    </View>
  );
}

function StoreCol({ name, category, photo }: Side) {
  return (
    <View className="flex-1 items-center gap-0.5">
      {photo ? (
        <Image source={{ uri: photo }} style={{ width: 56, height: 56, borderRadius: 28 }} />
      ) : (
        <View className="h-14 w-14 rounded-full border border-outline bg-[#f2f2f2]" />
      )}
      <Txt v="bold" className="text-center" numberOfLines={1}>
        {name}
      </Txt>
      {!!category && (
        <Txt tone="sub" className="text-center" numberOfLines={1}>
          {category}
        </Txt>
      )}
    </View>
  );
}

function LabelRow({ text, ai = false }: { text: string; ai?: boolean }) {
  return (
    <View className="flex-row items-center gap-2.5">
      {ai && <Icon name="icon-ai" size={18} />}
      <Txt v="bold">{text}</Txt>
    </View>
  );
}

function Notice({ text, className = '' }: { text: string; className?: string }) {
  return (
    <View className={`flex-row items-start gap-1.5 ${className}`}>
      <View className="pt-[3px]">
        <Icon name="icon-info" size={16} />
      </View>
      <Txt tone="sub" className="flex-1">
        {text}
      </Txt>
    </View>
  );
}

function TypeChips({ value, onChange }: { value: string; onChange: (t: string) => void }) {
  return (
    <View className="gap-1.5">
      <Txt v="bold">협업 목적</Txt>
      <View className="flex-row flex-wrap gap-2">
        {TYPES.map((t) => {
          const on = t === value;
          return (
            <Pressable
              key={t}
              onPress={() => onChange(t)}
              accessibilityRole="button"
              accessibilityState={{ selected: on }}
              className={`rounded-full px-3.5 py-2 active:opacity-80 ${on ? 'bg-charcoal' : 'bg-hair'}`}
            >
              <Txt tone={on ? 'cream' : 'sub'}>{t}</Txt>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

function WhenInput() {
  const { state, setForm } = useApp();
  return (
    <View className="gap-1.5">
      <Txt v="bold">희망 일정 및 실행 조건</Txt>
      <TextInput
        value={state.form.when}
        onChangeText={(v) => setForm('when', v)}
        placeholder="예: 4월 첫째 주"
        placeholderTextColor={C.sub}
        accessibilityLabel="희망 일정 및 실행 조건"
        className="rounded-[10px] border border-[#d9d9d9] bg-white p-3 text-[15px] text-ink"
        style={{ fontFamily: FONT_REGULAR }}
      />
    </View>
  );
}

export default function CollabRequest() {
  const { requestTarget } = useDemoFlow();
  return requestTarget ? <ServerRequest target={requestTarget} /> : <FixedRequest />;
}

function ServerRequest({ target }: { target: RequestTarget }) {
  const { state, update, setForm, toast } = useApp();
  const { myBusiness, drafts, setDraft, setCurrentRequest, recommendations } = useDemoFlow();
  const [drafting, setDrafting] = useState(false);
  const [sending, setSending] = useState(false);
  const [draftFailed, setDraftFailed] = useState(false); // 마지막 초안 시도가 실패했을 때만 다시 쓰기를 보여줘요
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
    setDraftFailed(false);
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
      if (alive.current) {
        setDraftFailed(true);
        toast(userMessage(e));
      }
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

  const rec = recommendations?.items.find((i) => i.business_id === target.businessId);
  const codes = (rec?.reason_codes ?? []).slice(0, 3);

  return (
    <Frame
      footer={
        <CtaBar
          primary={{
            label: sending ? '보내는 중…' : '제안서 보내기',
            onPress: send,
            disabled: sending || over || periodOver || myId === undefined,
          }}
        />
      }
    >
      <PairCard
        mine={{ name: myBusiness?.name ?? MY_STORE.name }}
        other={{
          name: target.businessName,
          category: rec ? categoryLabel(rec.category) : undefined,
          photo: rec?.photo_url,
        }}
      />
      <TypeChips value={typeKey} onChange={(t) => update({ reqType: t })} />
      <View className="gap-1.5">
        <LabelRow ai text="협업 아이디어" />
        <View className="min-h-[72px] rounded-[10px] border border-[#d9d9d9] bg-white p-3">
          {drafting ? (
            <Txt tone="sub">AI가 초안을 쓰고 있어요…</Txt>
          ) : (
            <TextInput
              value={form.message}
              onChangeText={(v) => setForm('message', v)}
              placeholder="메시지를 직접 써도 돼요"
              placeholderTextColor={C.sub}
              multiline
              textAlignVertical="top"
              accessibilityLabel="협업 아이디어"
              className="min-h-[48px] p-0 text-[15px] leading-[21px] text-ink"
              style={{ fontFamily: FONT_REGULAR }}
            />
          )}
        </View>
        <Notice text={disclosure || AI_NOTICE} className="pt-1" />
        {draftFailed && !drafting && (
          <Button label="AI 초안 다시 쓰기" variant="ghost" onPress={() => void fetchDraft()} />
        )}
        {over && (
          <>
            <Txt tone="sub" className="text-right">{`${form.message.length}/${MAX_MESSAGE}`}</Txt>
            <Txt tone="sub">메시지는 500자까지 보낼 수 있어요. 조금 줄여 주세요.</Txt>
          </>
        )}
      </View>
      {codes.length > 0 && (
        <View className="gap-1.5">
          <LabelRow ai text="왜 잘 어울릴까요?" />
          <View className="gap-2 rounded-xl border border-[#e5e5e5] bg-white p-3">
            {codes.map((c) => (
              <View key={c} className="flex-row items-center gap-2">
                <Icon name="icon-check" size={20} />
                <Txt className="flex-1">{reasonLabel(c)}</Txt>
              </View>
            ))}
          </View>
        </View>
      )}
      <WhenInput />
      {periodOver && <Txt tone="sub">희망 시기는 50자까지 쓸 수 있어요.</Txt>}
      <Notice text={OUT_NOTICE} />
    </Frame>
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
    <Frame footer={<CtaBar primary={{ label: '제안서 보내기', onPress: send }} />}>
      <PairCard mine={{ name: MY_STORE.name, category: state.cat }} other={{ name: store.name, category: store.cat }} />
      <TypeChips value={state.reqType} onChange={(t) => update({ reqType: t })} />
      <View className="gap-1.5">
        <LabelRow ai text="협업 아이디어" />
        <View className="min-h-[72px] rounded-[10px] border border-[#d9d9d9] bg-white p-3">
          <TextInput
            value={state.form.message}
            onChangeText={(v) => setForm('message', v)}
            multiline
            textAlignVertical="top"
            accessibilityLabel="협업 아이디어"
            className="min-h-[48px] p-0 text-[15px] leading-[21px] text-ink"
            style={{ fontFamily: FONT_REGULAR }}
          />
        </View>
        <Notice text={AI_NOTICE} className="pt-1" />
        <Button label="AI 초안 다시 쓰기" variant="ghost" onPress={rewrite} />
      </View>
      <WhenInput />
      <Notice text={OUT_NOTICE} />
    </Frame>
  );
}

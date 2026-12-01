// 14 홍보 콘텐츠 아이디어: 게시물 · 스토리 · 문구
import { useEffect, useRef, useState } from 'react';
import { Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useApp, type ContentTab } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { ApiError, userMessage } from '@/lib/api';
import { createContent } from '@/lib/endpoints';
import {
  COUPON_LINK,
  HASHTAG_OPTIONS,
  POST_CAPTIONS,
  POST_HASHTAGS,
  STORY_STEPS,
  STORY_TAGS,
  TONE_OPTIONS,
} from '@/data';
import { Button, Card, ChipGroup, CtaBar, Placeholder, Screen, Segmented, TitleRow, Txt } from '@/components/ui';
import { copyText } from '@/lib/nav';
import { C } from '@/lib/colors';

const TABS: readonly ContentTab[] = ['게시물', '스토리', '문구'];

function PostTab({ caption, onCopy }: { caption: string; onCopy: () => void }) {
  return (
    <>
      <Placeholder label="이미지 영역" height={160} />
      <Card gap={6}>
        <Txt v="bold">문구 초안</Txt>
        <View className="rounded-[10px] border border-hair p-2.5">
          <Txt>{caption}</Txt>
        </View>
        <Txt tone="sub">{POST_HASHTAGS}</Txt>
        <Button label="복사" variant="secondary" size="xs" onPress={onCopy} />
      </Card>
    </>
  );
}

function StoryTab() {
  const { state, update, toast } = useApp();
  return (
    <>
      <View className="items-center">
        <Placeholder label={'스토리 화면\n(9대16)'} width={216} height={385} />
      </View>
      <View className="gap-2">
        <Txt v="bold">스토리 구성</Txt>
        {STORY_STEPS.map(([t, d]) => (
          <View key={t} className="gap-0.5 rounded-lg border border-line p-3">
            <Txt v="bold">{t}</Txt>
            <Txt tone="sub">{d}</Txt>
          </View>
        ))}
      </View>
      <View className="gap-2">
        <Txt v="bold">해시태그 문구 추천</Txt>
        <ChipGroup options={STORY_TAGS} value={state.storyTag} onChange={(t) => update({ storyTag: t })} />
      </View>
      <View className="gap-2">
        <Txt v="bold">쿠폰 QR</Txt>
        <Pressable
          onPress={async () => {
            await copyText(COUPON_LINK);
            toast('쿠폰 링크를 복사했어요');
          }}
          accessibilityRole="button"
          accessibilityLabel="쿠폰 링크 복사"
          className="h-[46px] flex-row items-center justify-between rounded-lg border border-line px-3 active:opacity-70"
        >
          <Txt tone="sub">{COUPON_LINK}</Txt>
          <Ionicons name="copy-outline" size={20} color={C.sub} />
        </Pressable>
        <Txt tone="sub">쿠폰 QR은 링크 스티커로 붙일 수 있어요</Txt>
      </View>
    </>
  );
}

function CaptionTab({ onCopy }: { onCopy: () => void }) {
  const { state, store, update, toggle } = useApp();
  return (
    <>
      {TONE_OPTIONS.map((o, i) => (
        <Card key={o.tone} gap={4} border={state.tone === i ? 'brand' : 'line'} onPress={() => update({ tone: i })}>
          <TitleRow title={o.tone} aside={state.tone === i ? '선택됨' : null} />
          <Txt>{o.text(store)}</Txt>
        </Card>
      ))}
      <View className="gap-2">
        <Txt v="bold">해시태그 추천</Txt>
        <ChipGroup options={HASHTAG_OPTIONS} value={state.hashtags} onChange={(t) => toggle('hashtags', t)} />
      </View>
      <View className="flex-row gap-2">
        <View className="flex-1">
          <Button label="복사" variant="secondary" size="xs" onPress={onCopy} />
        </View>
        <View className="flex-1">
          <Button
            label="다시 쓰기"
            variant="ghost"
            onPress={() => update({ tone: (state.tone + 1) % TONE_OPTIONS.length })}
          />
        </View>
      </View>
    </>
  );
}

// 서버 모드: 선택된 아이디어가 있는 요청이 있을 때. post 형식만 E-22로 받아요 (요청당 한 번, 보관·저장).
function ServerContent({ requestId }: { requestId: number }) {
  const { toast } = useApp();
  const { contentByRequest, setContent } = useDemoFlow();
  const cached = contentByRequest[requestId];
  const [loading, setLoading] = useState(!cached);
  const [conflict, setConflict] = useState(false);
  const [failed, setFailed] = useState(false);
  const busy = useRef(false); // 더블 탭/중복 호출 방지
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const fetchContent = async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      const r = await createContent(requestId, 'post');
      if (__DEV__) console.log(`[content] E-22 status=201 chars=${r.body.length} cached=no requestId=null`);
      setContent(requestId, r); // 성공했을 때만 보관해요
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (__DEV__) {
        console.log(`[content] E-22 status=${status} chars=0 cached=no requestId=${(e instanceof ApiError && e.requestId) || null}`);
      }
      if (alive.current) {
        if (status === 409) setConflict(true);
        else {
          setFailed(true);
          toast(userMessage(e));
        }
      }
    } finally {
      busy.current = false;
      if (alive.current) setLoading(false);
    }
  };

  const retry = () => {
    if (busy.current) return;
    setLoading(true);
    setConflict(false);
    setFailed(false);
    void fetchContent();
  };

  // 처음 들어올 때 한 번만 불러와요. 보관된 값이 있으면 다시 부르지 않아요.
  const attempted = useRef(false);
  useEffect(() => {
    if (attempted.current) return;
    attempted.current = true;
    if (cached) {
      if (__DEV__) console.log(`[content] E-22 status=- chars=${cached.body.length} cached=yes requestId=null`);
      return;
    }
    // 상태 변경은 모두 await 뒤에서 일어나요 (loading은 true로 시작). ideas.tsx와 같은 패턴이에요.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void fetchContent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const text = cached ? `${cached.body}\n${cached.hashtags.join(' ')}` : '';
  const copy = async () => {
    await copyText(text);
    toast('문구를 복사했어요');
  };

  return (
    <Screen
      title="홍보 콘텐츠 아이디어"
      gap={12}
      footer={
        <CtaBar
          primary={{ label: '협업 시작하기', onPress: () => router.push('/collab-detail') }}
          secondary={{ label: '문구만 복사하기', onPress: copy, disabled: !cached }}
        />
      }
    >
      {loading && <Txt tone="sub">AI가 게시물 문구를 만들고 있어요. 10초쯤 걸릴 수 있어요.</Txt>}
      {conflict && <Txt tone="sub">아직 협업 아이디어를 고르지 않았어요. 이전 화면에서 아이디어를 먼저 선택해 주세요.</Txt>}
      {failed && !loading && <Button label="다시 시도" variant="secondary" onPress={retry} />}
      {cached && (
        <>
          <Placeholder label="이미지 영역" height={160} />
          <Card gap={6}>
            <Txt v="bold">{cached.title}</Txt>
            <View className="rounded-[10px] border border-hair p-2.5">
              <Txt>{cached.body}</Txt>
            </View>
            <Txt tone="sub">{cached.hashtags.join(' ')}</Txt>
            {cached.ai_generated && <Txt tone="sub">{cached.disclosure}</Txt>}
            <Button label="복사" variant="secondary" size="xs" onPress={copy} />
          </Card>
        </>
      )}
    </Screen>
  );
}

export default function PromoContent() {
  const { currentRequest, selectedIdeas } = useDemoFlow();
  const serverId = currentRequest && selectedIdeas[currentRequest.requestId] ? currentRequest.requestId : null;
  return serverId !== null ? <ServerContent requestId={serverId} /> : <FixedContent />;
}

function FixedContent() {
  const { state, store, update, toast } = useApp();
  const tab = state.contentTab;
  const postCaption = POST_CAPTIONS[state.captionIdx % POST_CAPTIONS.length](store);
  const toneText = `${TONE_OPTIONS[state.tone].text(store)} ${state.hashtags.join(' ')}`;
  const copy = async (text: string) => {
    await copyText(text);
    toast('문구를 복사했어요');
  };

  // 탭마다 보조 버튼이 달라요
  const secondary = {
    게시물: { label: '문구만 복사하기', onPress: () => copy(postCaption) },
    스토리: { label: '이 구성 저장하기', onPress: () => toast('스토리 구성을 저장했어요') },
    문구: { label: '이 문구 복사하기', onPress: () => copy(toneText) },
  }[tab];

  return (
    <Screen
      title="홍보 콘텐츠 아이디어"
      gap={12}
      footer={
        <CtaBar
          primary={{ label: '협업 시작하기', onPress: () => router.push('/collab-detail') }}
          secondary={secondary}
        />
      }
    >
      <Segmented options={TABS} value={tab} onChange={(t) => update({ contentTab: t })} />
      {tab === '게시물' && <PostTab caption={postCaption} onCopy={() => copy(`${postCaption}\n${POST_HASHTAGS}`)} />}
      {tab === '스토리' && <StoryTab />}
      {tab === '문구' && <CaptionTab onCopy={() => copy(toneText)} />}
    </Screen>
  );
}

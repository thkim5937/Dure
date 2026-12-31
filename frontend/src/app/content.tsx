// 14 홍보 콘텐츠 아이디어: 게시물 · 스토리 · 문구
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { useApp, type ContentTab } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { ApiError, userMessage } from '@/lib/api';
import { createContent } from '@/lib/endpoints';
import { loadSavedPost } from '@/lib/savedContent';
import {
  COUPON_LINK,
  HASHTAG_OPTIONS,
  POST_CAPTIONS,
  POST_HASHTAGS,
  STORY_STEPS,
  STORY_TAGS,
  TONE_OPTIONS,
  type Store,
} from '@/data';
import { Button, Chip, ChipGroup, CtaBar, Placeholder, Screen, Segmented, Tag, TitleRow, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { copyText } from '@/lib/nav';

const TABS: readonly ContentTab[] = ['게시물', '스토리', '문구'];
// STORY_TAGS와 같은 순서예요. 선택 값은 짧은 태그(storyTag)로 저장해요.
const STICKER_TEXTS = [
  '봄 한정, 두 가게가 함께 만든 작은 선물',
  '쿠폰 들고 이웃 가게 한 바퀴 돌아봐요',
  '오늘만 함께하는 이웃 가게 혜택',
  '함께 해요, 우리 동네 봄 나들이',
];

type Action = { label: string; onPress: () => void; disabled?: boolean };

/** 두 모드가 같이 쓰는 틀: 탭 · 안내 · 선택 옵션(보여주기만) · 탭 내용 */
function ContentScreen({
  tab,
  onTab,
  secondary,
  children,
}: {
  tab: ContentTab;
  onTab: (t: ContentTab) => void;
  secondary: Action;
  children: ReactNode;
}) {
  const { toast } = useApp();
  const soon = () => toast('(구현 예정)');
  return (
    <Screen
      title="홍보 콘텐츠"
      gap={20}
      footer={
        <CtaBar primary={{ label: '협업 시작하기', onPress: () => router.push('/collab-detail') }} secondary={secondary} />
      }
    >
      <Segmented options={TABS} value={tab} onChange={onTab} />
      <View className="flex-row gap-3 rounded-xl border border-hair bg-cream p-5">
        <Icon name="icon-info" />
        <View className="flex-1 gap-1">
          <Txt v="bold">AI 초안이에요</Txt>
          <Txt tone="sub">생성된 홍보 문구를 확인하고 직접 고쳐서 쓸 수 있어요. 올리는 일은 앱 밖에서 해 주세요.</Txt>
        </View>
      </View>
      <View className="gap-2">
        <Txt v="bold">참고 자료 (선택)</Txt>
        <Pressable
          onPress={soon}
          accessibilityRole="button"
          accessibilityLabel="참고 자료 링크 입력"
          className="h-12 justify-center rounded-lg border border-outline px-3 active:opacity-70"
        >
          <Txt tone="sub" numberOfLines={1}>
            참고할 영상이나 게시물 링크를 붙여넣어요
          </Txt>
        </Pressable>
        <Txt tone="sub">참고 자료를 올리면 AI가 분석해서 아이디어를 만들어 줘요</Txt>
      </View>
      <View className="gap-2">
        <Txt v="bold">스타일 옵션 (선택)</Txt>
        <View className="flex-row gap-2">
          <Chip label="#보이스" onPress={soon} />
          <Chip label="#댄스" onPress={soon} />
        </View>
        <Txt tone="sub">요즘 유행하는 음성이나 챌린지를 먼저 골라도 돼요</Txt>
      </View>
      {children}
    </Screen>
  );
}

function Pill({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" className="rounded-full bg-sand px-3.5 py-2 active:opacity-70">
      <Txt>{label}</Txt>
    </Pressable>
  );
}

function PostTab({
  title,
  caption,
  hashtags,
  note,
  onRewrite,
}: {
  title?: string;
  caption: string;
  hashtags: string[];
  note?: string;
  onRewrite: () => void;
}) {
  const { toast } = useApp();
  return (
    <>
      <View className="gap-3 rounded-xl border border-hair bg-white p-5">
        <Placeholder label="이미지 영역" height={160} />
        {title ? <Txt v="bold">{title}</Txt> : null}
        <Txt>{caption}</Txt>
        <View className="flex-row flex-wrap gap-2">
          {hashtags.map((t, i) => (
            <Tag key={`${t}-${i}`} label={t} />
          ))}
        </View>
      </View>
      {note ? <Txt tone="sub">{note}</Txt> : null}
      <View className="flex-row gap-2">
        <Pill label="직접 수정" onPress={() => toast('(구현 예정)')} />
        <Pill label="문구 다시 만들기" onPress={onRewrite} />
      </View>
    </>
  );
}

function StoryTab({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { toast } = useApp();
  return (
    <>
      <View className="items-center">
        <Placeholder label={'스토리 화면\n(9대16)'} width={216} height={385} />
      </View>
      <View className="gap-2">
        <Txt v="bold">스토리 구성</Txt>
        {STORY_STEPS.map(([t, d]) => (
          <View key={t} className="gap-0.5 rounded-lg border border-outline p-2.5">
            <Txt v="bold">{t}</Txt>
            <Txt tone="sub">{d}</Txt>
          </View>
        ))}
      </View>
      <View className="gap-2">
        <Txt v="bold">스티커 문구 추천</Txt>
        {STORY_TAGS.map((tag, i) => (
          <Pressable
            key={tag}
            onPress={() => onChange(tag)}
            accessibilityRole="button"
            accessibilityState={{ selected: value === tag }}
            className={`rounded-xl border p-5 active:opacity-80 ${value === tag ? 'border-charcoal bg-cream' : 'border-sand bg-white'}`}
          >
            <Txt>{STICKER_TEXTS[i]}</Txt>
          </Pressable>
        ))}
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
          className="flex-row items-center justify-between rounded-lg border border-outline p-2.5 active:opacity-70"
        >
          <Txt tone="sub">{COUPON_LINK}</Txt>
          <Icon name="icon-copy" />
        </Pressable>
        <Txt tone="sub">쿠폰 QR은 링크 스티커로 붙일 수 있어요</Txt>
      </View>
    </>
  );
}

function CaptionTab({
  store,
  tone,
  hashtags,
  onTone,
  onHashtag,
  onCopy,
}: {
  store: Store;
  tone: number;
  hashtags: string[];
  onTone: (i: number) => void;
  onHashtag: (t: string) => void;
  onCopy: () => void;
}) {
  return (
    <>
      {TONE_OPTIONS.map((o, i) => (
        <Pressable
          key={o.tone}
          onPress={() => onTone(i)}
          accessibilityRole="button"
          accessibilityState={{ selected: tone === i }}
          className={`gap-1 rounded-xl bg-white p-3.5 active:opacity-80 ${tone === i ? 'border-2 border-[#759fd8]' : 'border border-outline'}`}
        >
          <TitleRow title={o.tone} aside={tone === i ? '선택됨' : null} />
          <Txt>{o.text(store)}</Txt>
        </Pressable>
      ))}
      <View className="gap-2">
        <Txt v="bold">해시태그 추천</Txt>
        <ChipGroup options={HASHTAG_OPTIONS} value={hashtags} onChange={onHashtag} />
      </View>
      <View className="flex-row gap-2">
        <View className="flex-1">
          <Button label="복사" variant="secondary" onPress={onCopy} />
        </View>
        <View className="flex-1">
          <Button label="다시 쓰기" variant="secondary" onPress={() => onTone((tone + 1) % TONE_OPTIONS.length)} />
        </View>
      </View>
    </>
  );
}

// 서버 모드: 선택된 아이디어가 있는 요청이 있을 때. post 형식만 E-22로 받아요 (요청당 한 번, 보관·저장).
function ServerContent({ requestId, partnerName }: { requestId: number; partnerName: string }) {
  const { store, toast } = useApp();
  // 스토리·문구 탭은 고정 예시예요. 선택 값은 이 화면에만 둬요.
  const [tab, setTab] = useState<ContentTab>('게시물');
  const [storyTag, setStoryTag] = useState(STORY_TAGS[0]);
  const [tone, setTone] = useState(0);
  const [hashtags, setHashtags] = useState(() => HASHTAG_OPTIONS.slice(0, 3));
  // TONE_OPTIONS는 가게 이름만 써요.
  const partner: Store = { ...store, name: partnerName };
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
      // 서버에 저장된 게시물을 먼저 읽고, 없을 때만 E-22로 만들어요. 읽기 실패는 E-22 없이 다시 시도 버튼만 보여요.
      let saved;
      try {
        saved = await loadSavedPost(requestId);
      } catch (e) {
        if (__DEV__) console.log(`[content] read failed: ${(e as { message?: string }).message ?? String(e)}`);
        if (alive.current) setFailed(true);
        return;
      }
      if (saved) {
        if (__DEV__) console.log(`[content] source=db chars=${saved.body.length}`);
        setContent(requestId, saved);
        return;
      }
      const r = await createContent(requestId, 'post');
      if (__DEV__) console.log(`[content] source=ai chars=${r.body.length}`);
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

  // 처음 들어올 때 한 번만, 항상 서버 읽기부터 시작해요.
  const attempted = useRef(false);
  useEffect(() => {
    if (attempted.current) return;
    attempted.current = true;
    // 상태 변경은 모두 await 뒤에서 일어나요 (loading은 true로 시작). ideas.tsx와 같은 패턴이에요.
    void fetchContent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const text = cached ? `${cached.body}\n${cached.hashtags.join(' ')}` : '';
  const toneText = `${TONE_OPTIONS[tone].text(partner)} ${hashtags.join(' ')}`;
  const copy = async (value: string) => {
    if (!value) return; // 아직 받은 문구가 없어요 (CtaBar는 보조 버튼의 disabled를 넘기지 않아요)
    await copyText(value);
    toast('문구를 복사했어요');
  };

  const secondary = {
    게시물: { label: '문구만 복사하기', onPress: () => copy(text), disabled: !cached },
    스토리: { label: '이 구성 저장하기', onPress: () => toast('스토리 구성을 저장했어요') },
    문구: { label: '이 문구 복사하기', onPress: () => copy(toneText) },
  }[tab];

  return (
    <ContentScreen tab={tab} onTab={setTab} secondary={secondary}>
      {tab === '게시물' && (
        <>
          {loading && <Txt tone="sub">AI가 게시물 문구를 만들고 있어요. 10초쯤 걸릴 수 있어요.</Txt>}
          {conflict && <Txt tone="sub">아직 협업 아이디어를 고르지 않았어요. 이전 화면에서 아이디어를 먼저 선택해 주세요.</Txt>}
          {failed && !loading && <Button label="다시 시도" variant="secondary" onPress={retry} />}
          {cached && (
            <PostTab
              title={cached.title}
              caption={cached.body}
              hashtags={cached.hashtags}
              note={cached.ai_generated ? cached.disclosure : undefined}
              onRewrite={() => toast('(구현 예정)')}
            />
          )}
        </>
      )}
      {tab === '스토리' && <StoryTab value={storyTag} onChange={setStoryTag} />}
      {tab === '문구' && (
        <CaptionTab
          store={partner}
          tone={tone}
          hashtags={hashtags}
          onTone={setTone}
          onHashtag={(t) => setHashtags((h) => (h.includes(t) ? h.filter((x) => x !== t) : [...h, t]))}
          onCopy={() => copy(toneText)}
        />
      )}
    </ContentScreen>
  );
}

export default function PromoContent() {
  const { currentRequest, selectedIdeas } = useDemoFlow();
  return currentRequest && selectedIdeas[currentRequest.requestId] ? (
    <ServerContent requestId={currentRequest.requestId} partnerName={currentRequest.businessName} />
  ) : (
    <FixedContent />
  );
}

function FixedContent() {
  const { state, store, update, toggle, toast } = useApp();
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
    <ContentScreen tab={tab} onTab={(t) => update({ contentTab: t })} secondary={secondary}>
      {tab === '게시물' && (
        <PostTab
          caption={postCaption}
          hashtags={POST_HASHTAGS.split(' ')}
          onRewrite={() => update({ captionIdx: state.captionIdx + 1 })}
        />
      )}
      {tab === '스토리' && <StoryTab value={state.storyTag} onChange={(t) => update({ storyTag: t })} />}
      {tab === '문구' && (
        <CaptionTab
          store={store}
          tone={state.tone}
          hashtags={state.hashtags}
          onTone={(i) => update({ tone: i })}
          onHashtag={(t) => toggle('hashtags', t)}
          onCopy={() => copy(toneText)}
        />
      )}
    </ContentScreen>
  );
}

// 12 AI 협업 아이디어 · 12 협업 방향 직접 설정 (위쪽 세그먼트로 전환)
import { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow, type CurrentRequest } from '@/state/demoFlow';
import { ApiError, lastRequestId, userMessage } from '@/lib/api';
import { createIdeas, selectIdea } from '@/lib/endpoints';
import { loadSavedIdeas } from '@/lib/savedContent';
import { DIRECTIONS, GOALS, IDEA_POOL } from '@/data';
import { Button, Card, ChipGroup, CtaBar, FormField, Screen, Segmented, TitleRow, Txt } from '@/components/ui';

type Mode = 'AI 추천' | '직접 설정';
const MODES: readonly Mode[] = ['AI 추천', '직접 설정'];
const CARD_RADIUS = { borderRadius: 16 };

function Intro() {
  return (
    <>
      <Txt v="h24">어떤 협업을 해보고 싶으세요?</Txt>
      <Txt tone="sub">원하는 방식을 골라보세요.</Txt>
    </>
  );
}

function Footnote() {
  return <Txt tone="sub">추천은 참고용이에요. 마음에 드는 아이디어가 없으면 직접 입력할 수 있어요.</Txt>;
}

function AiIdeas() {
  const { state, update } = useApp();
  return (
    <>
      {state.ideas.map((ix, i) => {
        const idea = IDEA_POOL[ix];
        const on = state.ideaSel === i;
        return (
          <Card
            key={ix}
            style={CARD_RADIUS}
            selected={on}
            onPress={() => update({ ideaSel: i })}
            accessibilityLabel={idea.title}
          >
            <TitleRow title={idea.title} aside={on ? '선택됨' : null} />
            <Txt>{idea.desc}</Txt>
            <Txt tone="sub">{idea.meta}</Txt>
          </Card>
        );
      })}
      {state.poolNext < IDEA_POOL.length && (
        <Button
          label="아이디어 더 보기 +"
          variant="ghost"
          onPress={() => update((s) => ({ ideas: [...s.ideas, s.poolNext], poolNext: s.poolNext + 1 }))}
        />
      )}
    </>
  );
}

function CustomDirection() {
  const { state, update, toggle } = useApp();
  return (
    <>
      <View className="gap-2">
        <Txt v="bold">큰 방향 (협업 유형)</Txt>
        <ChipGroup options={DIRECTIONS} value={state.direction} onChange={(d) => update({ direction: d })} />
      </View>
      <View className="gap-2">
        <Txt v="bold">목표</Txt>
        <ChipGroup options={GOALS} value={state.goals} onChange={(g) => toggle('goals', g)} />
      </View>
      <FormField
        name="customDetail"
        label="세부 내용"
        multiline
        placeholder="예: 빵 세트에 가죽 키링을 함께 담아 봄 한정으로 판매하고 싶어요"
      />
      <FormField name="customWhen" label="희망 시기" placeholder="예: 4월 첫째 주부터 2주" />
    </>
  );
}

function ServerIdeas({ request }: { request: CurrentRequest }) {
  const { update, toast } = useApp();
  const { ideasByRequest, setIdeas, setSelectedIdea } = useDemoFlow();
  const { requestId, businessName } = request;
  const cached = ideasByRequest[requestId];
  const [loading, setLoading] = useState(!cached); // 처음 들어올 때 바로 불러오므로 true로 시작해요
  const [notAccepted, setNotAccepted] = useState(false);
  const [readFailed, setReadFailed] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const loadingRef = useRef(false); // E-19 중복 호출 방지
  const savingRef = useRef(false); // 더블 탭 방지: state보다 먼저 동기로 막아요
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // 서버에 저장된 아이디어를 먼저 읽고, 없을 때만 E-19로 만들어요. 읽기 실패는 E-19 없이 다시 시도 버튼만 보여요.
  const fetchIdeas = async () => {
    if (loadingRef.current) return;
    loadingRef.current = true;
    try {
      let saved;
      try {
        saved = await loadSavedIdeas(requestId);
      } catch (e) {
        if (__DEV__) console.log(`[ideas] read failed: ${(e as { message?: string }).message ?? String(e)}`);
        if (alive.current) setReadFailed(true);
        return;
      }
      if (saved) {
        if (__DEV__) console.log(`[ideas] source=db ideas=${saved.data.ideas.length}`);
        setIdeas(requestId, saved.data);
        if (alive.current) setSel(saved.selectedId);
        return;
      }
      const r = await createIdeas(requestId);
      if (__DEV__) console.log(`[ideas] source=ai ideas=${r.ideas.length}`);
      setIdeas(requestId, r); // 성공했을 때만 보관해요
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (__DEV__) console.log(`[ideas] E-19 status=${status} ideas=0 cached=no requestId=${lastRequestId}`);
      if (alive.current) {
        if (status === 409) setNotAccepted(true);
        else toast(userMessage(e));
      }
    } finally {
      loadingRef.current = false;
      if (alive.current) setLoading(false);
    }
  };

  const retry = () => {
    setLoading(true);
    setNotAccepted(false);
    setReadFailed(false);
    void fetchIdeas();
  };

  // 처음 들어올 때 한 번만, 항상 서버 읽기부터 시작해요.
  const attempted = useRef(false);
  useEffect(() => {
    if (attempted.current) return;
    attempted.current = true;
    // 상태 변경은 모두 await 뒤에서 일어나요 (loading은 true로 시작)
    void fetchIdeas();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const proceed = async () => {
    const idea = cached?.ideas.find((x) => x.idea_id === sel);
    if (!idea || savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    try {
      const r = await selectIdea(requestId, idea.idea_id);
      if (__DEV__) console.log(`[ideas] E-21 status=200 stage=${r.stage} requestId=${lastRequestId}`);
      setSelectedIdea(requestId, { ideaId: r.idea_id, stage: r.stage });
      update({ activeCollab: { name: businessName, title: idea.title } });
      router.push('/coupon');
    } catch (e) {
      if (__DEV__) {
        console.log(`[ideas] E-21 status=${e instanceof ApiError ? e.status : 0} stage=- requestId=${lastRequestId}`);
      }
      if (alive.current) toast(userMessage(e));
    } finally {
      savingRef.current = false;
      if (alive.current) setSaving(false);
    }
  };

  const notReady = () => toast('(구현 예정)');

  return (
    <Screen
      title="AI 협업 아이디어"
      gap={20}
      footer={
        <CtaBar
          primary={{ label: '이 방향으로 협업 진행하기', onPress: proceed, disabled: !cached || sel === null || saving }}
          secondary={{ label: '직접 아이디어 입력하기', onPress: notReady }}
        />
      }
    >
      <Segmented options={MODES} value="AI 추천" onChange={(m) => m === '직접 설정' && notReady()} />
      <Intro />
      {loading && <Txt tone="sub">AI가 협업 아이디어를 만들고 있어요. 10초쯤 걸릴 수 있어요.</Txt>}
      {readFailed && (
        <View className="gap-2">
          <Txt tone="sub">저장된 아이디어를 불러오지 못했어요.</Txt>
          <Button label="다시 시도" variant="ghost" onPress={retry} />
        </View>
      )}
      {notAccepted && (
        <View className="gap-2">
          <Txt tone="sub">아직 상대 가게가 요청을 수락하지 않았어요. 수락된 뒤에 다시 시도해 주세요.</Txt>
          <Button label="다시 시도" variant="ghost" onPress={retry} />
        </View>
      )}
      {cached?.ideas.map((idea) => {
        const on = sel === idea.idea_id;
        return (
          <Card
            key={idea.idea_id}
            style={CARD_RADIUS}
            selected={on}
            onPress={() => setSel(idea.idea_id)}
            accessibilityLabel={idea.title}
          >
            <TitleRow title={idea.title} aside={on ? '선택됨' : null} />
            <Txt>{idea.description}</Txt>
            <Txt tone="sub">{idea.expected_effect}</Txt>
          </Card>
        );
      })}
      {cached && <Footnote />}
      {cached && <Txt tone="sub">{cached.disclosure}</Txt>}
    </Screen>
  );
}

function FixedIdeas() {
  const { state, store, update, toast } = useApp();
  const [mode, setMode] = useState<Mode>('AI 추천');

  const proceed = () => {
    const title =
      mode === 'AI 추천'
        ? IDEA_POOL[state.ideas[state.ideaSel]].title
        : state.form.customDetail.trim()
          ? `${state.direction} · 직접 설정`
          : `${state.direction} 협업`;
    update({ activeCollab: { name: store.name, title } });
    router.push('/coupon');
  };
  const reshuffle = () => {
    // TODO: AI 아이디어 API 재호출. 지금은 아이디어 풀에서 무작위로 4개를 골라요.
    const idx = IDEA_POOL.map((_, i) => i)
      .sort(() => Math.random() - 0.5)
      .slice(0, 4);
    update({ ideas: idx, ideaSel: 0, poolNext: IDEA_POOL.length });
    toast('새 아이디어를 추천했어요');
  };

  return (
    <Screen
      title={mode === 'AI 추천' ? 'AI 협업 아이디어' : '협업 방향 직접 설정'}
      gap={20}
      footer={
        <CtaBar
          primary={{ label: '이 방향으로 협업 진행하기', onPress: proceed }}
          secondary={
            mode === 'AI 추천'
              ? { label: '다시 추천받기', onPress: reshuffle }
              : { label: '다시 AI 추천 보기', onPress: () => setMode('AI 추천') }
          }
        />
      }
    >
      <Segmented options={MODES} value={mode} onChange={setMode} />
      {mode === 'AI 추천' ? (
        <>
          <Intro />
          <AiIdeas />
          <Footnote />
        </>
      ) : (
        <CustomDirection />
      )}
    </Screen>
  );
}

export default function Ideas() {
  const { currentRequest } = useDemoFlow();
  const { sample } = useLocalSearchParams<{ sample?: string }>();
  return currentRequest && !sample ? <ServerIdeas request={currentRequest} /> : <FixedIdeas />;
}

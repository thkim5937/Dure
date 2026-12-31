// 15 협업 워크스페이스 (고정 예시 데이터, 서버 호출 없음)
import { Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { CtaBar, Screen, Txt } from '@/components/ui';
import { Icon, type IconName } from '@/components/icons';

/** 상태 태그: 노랑(확인 필요·추천) / 회색(확정·초안) */
function StatusTag({ label, yellow = false }: { label: string; yellow?: boolean }) {
  return (
    <View className={`rounded-full px-3 py-2 ${yellow ? 'bg-yellow' : 'bg-hair'}`}>
      <Txt tone="sub">{label}</Txt>
    </View>
  );
}

function Row({ label, value, tag, yellow }: { label: string; value: string; tag: string; yellow?: boolean }) {
  return (
    <View className="flex-row items-start gap-3">
      <Txt tone="sub" className="w-[72px]">
        {label}
      </Txt>
      <Txt className="flex-1">{value}</Txt>
      <StatusTag label={tag} yellow={yellow} />
    </View>
  );
}

const TOOLS: { title: string; sub: string; tag: string; yellow?: boolean; icon: IconName }[] = [
  { title: '협업 실행 계획표', sub: '일정과 역할을 한눈에 정리해요', tag: '추천', yellow: true, icon: 'icon-ai' },
  { title: '공동 상품 구성 기획서', sub: '기획서 · 오늘 수정', tag: '초안', icon: 'icon-copy' },
  { title: '제작 및 역할 체크리스트', sub: '준비할 일과 담당을 나눠요', tag: '추천', yellow: true, icon: 'icon-ai' },
];

export default function CollabDetail() {
  const { collab, store, toast } = useApp();
  const { currentRequest, myBusiness, selectedIdeas } = useDemoFlow();
  // 선택된 아이디어가 있는 협업이면 홍보 콘텐츠 화면으로 돌아갈 수 있어요
  const hasContent =
    !!currentRequest && !!selectedIdeas[currentRequest.requestId] && collab.name === currentRequest.businessName;
  // 가게 이름은 매치 화면(match.tsx)과 같은 곳에서 가져와요
  const partner = currentRequest?.businessName ?? store.name;
  const mine = currentRequest ? (myBusiness?.name ?? '내 가게') : '성수 봄빵 베이커리';
  const soon = () => toast('(구현 예정)');

  return (
    <Screen
      title="협업 워크스페이스"
      gap={20}
      footer={
        <CtaBar
          primary={
            hasContent
              ? { label: '홍보 콘텐츠 보기', onPress: () => router.push('/content') }
              : { label: '새로운 도구 만들기', onPress: soon }
          }
          secondary={{ label: '성과 보기', onPress: () => router.push('/results') }}
        />
      }
    >
      <View className="gap-3 rounded-xl border border-hair bg-cream p-5">
        <View className="self-start">
          <StatusTag label="협업 진행 중" yellow />
        </View>
        <Txt v="bold">
          {mine} × {partner}
        </Txt>
        <Txt v="bold">{collab.title}</Txt>
        <Row label="협업 목적" value="시즌 한정 상품으로 서로의 고객에게 가게를 알려요" tag="확정" />
        <Row label="예정 일정" value="일정은 아직 정해지지 않았어요" tag="확인 필요" yellow />
      </View>

      <View className="gap-3">
        <Txt v="bold">합의된 내용</Txt>
        <View className="gap-3 rounded-xl border border-hair p-5">
          <Row label="아이디어" value={collab.title} tag="확정" />
          <Row label={`${mine} 역할`} value="빵 구성과 제작" tag="확정" />
          <Row label={`${partner} 역할`} value="가죽 소품 제작과 포장" tag="확정" />
          <Row label="준비할 내용" value="포장 박스 시안" tag="확인 필요" yellow />
          <Row label="미정 항목" value="비용 분담, 제작 수량" tag="확인 필요" yellow />
        </View>
      </View>

      <View className="gap-3">
        <Txt v="bold">AI 도구</Txt>
        <Txt tone="sub">협업에 맞는 도구를 AI가 추천해요. 필요한 것만 만들어도 돼요.</Txt>
        {TOOLS.map((t) => (
          <Pressable
            key={t.title}
            onPress={soon}
            accessibilityRole="button"
            className="flex-row items-center gap-3 rounded-xl border border-hair bg-white p-5 active:opacity-80"
          >
            <View className="h-11 w-11 items-center justify-center rounded-full bg-sand">
              <Icon name={t.icon} />
            </View>
            <View className="flex-1">
              <Txt v="bold">{t.title}</Txt>
              <Txt tone="sub">{t.sub}</Txt>
            </View>
            <StatusTag label={t.tag} yellow={t.yellow} />
          </Pressable>
        ))}
      </View>

      <View className="gap-3">
        <Txt v="bold">협업 활동</Txt>
        <View className="gap-3 rounded-xl border border-hair p-5">
          <Row label={partner} value="공동 상품 기획서를 수정했어요" tag="확인 필요" yellow />
          <Row label={mine} value="참가 신청서를 만들었어요" tag="확정" />
        </View>
        <Pressable onPress={soon} hitSlop={8} accessibilityRole="button" className="self-start">
          <Txt tone="sub">제안함에서 대화 보기</Txt>
        </Pressable>
      </View>
    </Screen>
  );
}

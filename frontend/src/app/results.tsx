// 16 협업 성과 결과 (고정 예시 데이터, 서버 호출 없음)
import { View } from 'react-native';
import { RESULTS } from '@/data';
import { Screen, Txt } from '@/components/ui';

const CAPTION = { fontSize: 12, lineHeight: 17 };

/** 둥근 숫자 표시 (그래프 아래 사건 표시와 범례에 함께 써요) */
function Marker({ n }: { n: number }) {
  return (
    <View className="h-6 w-6 items-center justify-center rounded-full border-[1.5px] border-[#1A1A1A] bg-white">
      <Txt v="sm" className="font-bold">
        {n}
      </Txt>
    </View>
  );
}

function Panel({ children }: { children: React.ReactNode }) {
  return <View className="gap-4 rounded-2xl border border-divider bg-white p-5">{children}</View>;
}

export default function Results() {
  const { before, during, tiles, daily, markers } = RESULTS;
  const growth = Math.round(((during - before) / before) * 100);
  const max = Math.max(...daily);
  const peak = daily.indexOf(max);
  const markerOn = (i: number) => markers.find((m) => m.day === i + 1);

  return (
    <Screen title="협업 성과" gap={20}>
      <View className="gap-1 rounded-xl p-3.5" style={{ backgroundColor: 'rgba(255,236,159,0.5)' }}>
        <Txt v="bold">AI 요약</Txt>
        <Txt>베이커리와 공방 조합은 반응이 좋아요. 다음 협업 후보로 꽃집을 추천할게요.</Txt>
      </View>

      <Panel>
        <View>
          <Txt v="bold">협업 전후 비교</Txt>
          <View className="self-start rounded bg-yellow">
            <Txt v="bold" style={{ fontSize: 32, lineHeight: 45 }}>
              +{growth}%
            </Txt>
          </View>
          <Txt tone="sub">{during - before}명 늘었어요</Txt>
        </View>
        <View
          className="flex-row items-end justify-center gap-6"
          accessible
          accessibilityLabel={`방문 고객 협업 전 ${before}명, 협업 중 ${during}명`}
        >
          {(
            [
              ['협업 전', before, 'bg-outline'],
              ['협업 중', during, 'bg-charcoal'],
            ] as const
          ).map(([label, v, color]) => (
            <View key={label} className="w-[102px] items-center">
              <View className={`w-[74px] rounded-t-3xl ${color}`} style={{ height: (v / during) * 110 }} />
              <Txt tone="sub" className="mt-2">
                {label}
              </Txt>
              <Txt v="bold">{v}명</Txt>
            </View>
          ))}
        </View>
        <Txt tone="sub" className="text-right" style={CAPTION}>
          협업 전 2주와 협업 중 2주의 방문 고객
        </Txt>
      </Panel>

      <Panel>
        <Txt v="bold">일별 추이</Txt>
        {/* 막대와 번호 표시가 같은 14칸(폭 14)을 써서 위아래가 맞아요 */}
        <View className="w-full max-w-[300px] gap-2 self-center">
          <View
            className="h-[106px] flex-row justify-between"
            accessible
            accessibilityLabel={`14일간 일별 쿠폰 사용, 가장 많았던 날 ${peak + 1}일 ${max}회`}
          >
            {daily.map((v, i) => (
              <View key={i} className="w-[14px] items-center justify-end">
                {i === peak && (
                  <Txt v="bold" className="w-8 text-center">
                    {v}
                  </Txt>
                )}
                <View
                  className={`w-[14px] rounded-full ${i === peak ? 'bg-[#FFEC9F]' : markerOn(i) ? 'bg-charcoal' : 'bg-sand'}`}
                  style={{ height: (v / max) * 80 }}
                />
              </View>
            ))}
          </View>
          <View className="flex-row justify-between">
            <Txt tone="sub">1일</Txt>
            <Txt tone="sub">7일</Txt>
            <Txt tone="sub">14일</Txt>
          </View>
          <View className="h-6 flex-row justify-between">
            {daily.map((_, i) => {
              const m = markerOn(i);
              return (
                <View key={i} className="w-[14px] items-center">
                  {m && <Marker n={m.n} />}
                </View>
              );
            })}
          </View>
        </View>
        <View className="gap-2">
          {markers.map((m) => (
            <View key={m.n} className="flex-row items-center gap-2.5">
              <Marker n={m.n} />
              <Txt className="flex-1">{m.label}</Txt>
              <Txt tone="sub">{m.day}일</Txt>
            </View>
          ))}
        </View>
        <View className="rounded-lg bg-yellow p-3">
          <Txt>스토리를 올린 날부터 쿠폰 사용이 늘기 시작했어요</Txt>
        </View>
      </Panel>

      <View className="flex-row gap-2.5">
        {tiles.map(([k, v]) => (
          <View key={k} className="flex-1 gap-0.5 rounded-xl border border-outline bg-white p-3">
            <Txt tone="sub">{k}</Txt>
            <Txt v="bold">{v}</Txt>
          </View>
        ))}
      </View>
      <Txt tone="sub" style={CAPTION}>
        화면 구성을 위한 예시 숫자예요
      </Txt>
    </Screen>
  );
}

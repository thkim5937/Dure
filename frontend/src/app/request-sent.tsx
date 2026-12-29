// 09 요청 완료 (협업 요청과 러브콜이 모두 여기로 와요) — 다이얼로그 모양
import { Image, Pressable, ScrollView, View } from 'react-native';
import { router } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { Tag, Txt } from '@/components/ui';
import { Icon } from '@/components/icons';
import { goTab } from '@/lib/nav';
import { categoryLabel } from '@/lib/labels';

export default function RequestSent() {
  const { state, update } = useApp();
  const { currentRequest, recommendations } = useDemoFlow();
  const lovecall = !currentRequest && state.sentList.at(-1)?.via === 'lovecall';
  const others = (recommendations?.items ?? []).filter((i) => i.business_id !== currentRequest?.businessId);

  return (
    <View className="flex-1 bg-white">
      {/* 카드 밖(어두운 영역)을 누르면 홈으로 (Figma: 빈 화면 탭 -> 05 홈) */}
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="닫고 홈으로"
        onPress={() => goTab('home')}
        className="absolute inset-0 bg-black/50"
      />
      <View className="flex-1 justify-center p-5" pointerEvents="box-none">
        <View className="gap-10 rounded-[20px] bg-white px-5 py-10">
          <View className="items-center gap-5">
            <View className="h-24 w-24 items-center justify-center rounded-full border border-outline bg-[#f2f2f2]">
              <Txt tone="sub">완료</Txt>
            </View>
            <Txt v="h24" className="text-center">
              {lovecall ? '러브콜을 보냈어요' : '요청을 보냈어요'}
            </Txt>
            <Txt tone="sub" className="text-center">
              상대가 수락하면 알림으로 알려드려요
            </Txt>
          </View>
          {others.length > 0 && (
            <View className="gap-5">
              <Txt v="bold">이런 가게도 있어요</Txt>
              <ScrollView
                horizontal
                showsHorizontalScrollIndicator={false}
                contentContainerStyle={{ gap: 12 }}
              >
                {others.map((it) => {
                  const status = it.has_open_post ? '모집글 열림' : it.past_collaboration ? '지난 수락 이력' : null;
                  return (
                    <Pressable
                      key={it.business_id}
                      onPress={() => router.push(`/store/${it.business_id}`)}
                      accessibilityRole="button"
                      accessibilityLabel={`${it.business_name} 가게 프로필`}
                      className="w-[168px] gap-1.5 rounded-xl border border-outline bg-white p-3 active:opacity-80"
                    >
                      {it.photo_url ? (
                        <Image source={{ uri: it.photo_url }} style={{ height: 72, borderRadius: 8 }} />
                      ) : (
                        <View className="h-[72px] items-center justify-center rounded-lg border border-outline bg-[#f2f2f2]">
                          <Txt tone="sub">사진</Txt>
                        </View>
                      )}
                      <Txt v="bold" numberOfLines={1}>
                        {it.business_name}
                      </Txt>
                      {it.is_example ? <Tag label="예시" /> : null}
                      <Txt tone="sub" numberOfLines={1}>
                        {categoryLabel(it.category)}
                        {it.district ? ` · ${it.district}` : ''}
                      </Txt>
                      {status && <Txt>{status}</Txt>}
                    </Pressable>
                  );
                })}
                <Pressable
                  onPress={() => {
                    update({ exploreMode: 'AI 추천' });
                    goTab('explore');
                  }}
                  accessibilityRole="button"
                  accessibilityLabel="추천 더 보기"
                  className="w-[168px] items-center justify-center"
                >
                  <Icon name="icon-add" size={24} />
                </Pressable>
              </ScrollView>
            </View>
          )}
        </View>
      </View>
    </View>
  );
}

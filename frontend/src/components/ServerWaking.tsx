// 화면 위쪽 안내 배너. RN Modal을 쓰면 토스트가 가려지므로 일반 View로 겹쳐 그려요.
import { Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Txt } from '@/components/ui';
import { dismissAll, retryAll, useServerView } from '@/lib/serverStatus';

export function ServerWaking() {
  const view = useServerView();
  const insets = useSafeAreaInsets();
  if (view === 'hidden') return null;
  return (
    <View pointerEvents="box-none" style={{ position: 'absolute', left: 0, right: 0, top: insets.top + 8, alignItems: 'center', paddingHorizontal: 16 }}>
      <View accessibilityLiveRegion="polite" className="w-full gap-3 rounded-2xl bg-ink px-4 py-3">
        <Txt v="sm" tone="white">
          {view === 'waking' ? '서버를 깨우는 중이에요. 최대 1분 정도 걸려요.' : '서버에 연결하지 못했어요.'}
        </Txt>
        {view === 'retry' && (
          <View className="flex-row justify-end gap-4">
            <Pressable onPress={dismissAll} accessibilityRole="button" hitSlop={8}>
              <Txt v="sm" tone="white">닫기</Txt>
            </Pressable>
            <Pressable onPress={retryAll} accessibilityRole="button" hitSlop={8}>
              <Txt v="bold" tone="white">다시 시도</Txt>
            </Pressable>
          </View>
        )}
      </View>
    </View>
  );
}

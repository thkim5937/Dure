// 하단 탭바 (홈 · 탐색 · 협업 · 내 가게). Figma: 하얀 알약(radius 100) + 위쪽 1px #E8E3DD 선, 그림자 없음.
// 선택된 탭은 sand 알약 배경 + 16 Bold 글자, 선택 안 된 탭은 15 Regular text-sub.
import { Pressable, View } from 'react-native';
import type { BottomTabBarProps } from 'expo-router/js-tabs';
import { Icon, type IconName } from './icons';
import { Txt } from './ui';

const TABS: Record<string, { label: string; icon: IconName; iconOn: IconName }> = {
  home: { label: '홈', icon: 'tab-home', iconOn: 'tab-home-selected' },
  explore: { label: '탐색', icon: 'tab-explore', iconOn: 'tab-explore-selected' },
  collab: { label: '협업', icon: 'tab-collab', iconOn: 'tab-collab-selected' },
  mystore: { label: '내 가게', icon: 'tab-mystore', iconOn: 'tab-mystore-selected' },
};

export function TabBar({ state, navigateToTab, insets }: BottomTabBarProps) {
  return (
    // 바깥: 양옆 20, 아래 12 (기기 아래 안전 영역이 더 크면 그만큼)
    <View className="bg-white px-5" style={{ paddingBottom: Math.max(insets.bottom, 12) }}>
      <View className="rounded-full border-t border-brand-line bg-white px-2 py-[5px]" accessibilityRole="tablist">
        <View className="flex-row items-center justify-between px-[5px]">
          {state.routes.map((route, i) => {
            const tab = TABS[route.name];
            if (!tab) return null;
            const on = state.index === i;
            return (
              <Pressable
                key={route.key}
                onPress={() => navigateToTab(route.key)}
                accessibilityRole="tab"
                accessibilityState={{ selected: on }}
                accessibilityLabel={tab.label}
                className={`flex-1 items-center overflow-hidden ${on ? 'gap-[3px] rounded-full bg-sand py-1' : 'gap-0.5'}`}
              >
                {/* 아이콘 칸 42x24. 아이콘이 더 크면 칸 밖은 잘려요(Figma와 같음) */}
                <View className="h-6 w-[42px] items-center justify-center overflow-hidden rounded-xl">
                  <Icon name={on ? tab.iconOn : tab.icon} />
                </View>
                <Txt v={on ? 'bold' : 'body'} tone={on ? 'ink' : 'sub'} numberOfLines={1}>
                  {tab.label}
                </Txt>
              </Pressable>
            );
          })}
        </View>
      </View>
    </View>
  );
}

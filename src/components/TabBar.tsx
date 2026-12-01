// 하단 탭바 (홈 · 탐색 · 협업 · 내 가게). 선택된 탭은 베이지 알약 배경이에요.
import { Pressable, View } from 'react-native';
import type { BottomTabBarProps } from 'expo-router/js-tabs';
import { Ionicons } from '@expo/vector-icons';
import { C } from '@/lib/colors';
import { Txt } from './ui';

type IconName = React.ComponentProps<typeof Ionicons>['name'];

const TABS: Record<string, { label: string; icon: IconName; iconOn: IconName }> = {
  home: { label: '홈', icon: 'home-outline', iconOn: 'home' },
  explore: { label: '탐색', icon: 'search-outline', iconOn: 'search' },
  collab: { label: '협업', icon: 'people-outline', iconOn: 'people' },
  mystore: { label: '내 가게', icon: 'storefront-outline', iconOn: 'storefront' },
};

export function TabBar({ state, navigateToTab, insets }: BottomTabBarProps) {
  return (
    <View
      className="flex-row rounded-t-3xl bg-white px-3 pt-2"
      style={{
        paddingBottom: Math.max(insets.bottom, 8),
        shadowColor: '#47423E',
        shadowOffset: { width: 0, height: -2 },
        shadowOpacity: 0.08,
        shadowRadius: 8,
        elevation: 8,
      }}
      accessibilityRole="tablist"
    >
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
            className="h-14 flex-1 items-center justify-center"
          >
            <View className={`flex-row items-center gap-1 rounded-full px-3 py-2 ${on ? 'bg-line' : ''}`}>
              <Ionicons name={on ? tab.iconOn : tab.icon} size={20} color={on ? C.ink : C.sub} />
              <Txt v={on ? 'bold' : 'xs'} tone={on ? 'ink' : 'sub'} className={on ? 'text-[13px]' : ''}>
                {tab.label}
              </Txt>
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

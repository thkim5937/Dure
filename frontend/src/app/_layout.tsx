import '../global.css';
import { useEffect } from 'react';
import { Platform, View } from 'react-native';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { AppProvider } from '@/state/AppContext';
import { SessionProvider } from '@/state/session';
import { DemoFlowProvider } from '@/state/demoFlow';
import { ToastHost } from '@/components/ui';
import { runApiSelfCheck } from '@/lib/apiSelfCheck';
import { useFonts, NotoSansKR_400Regular, NotoSansKR_700Bold } from '@expo-google-fonts/noto-sans-kr';

export default function RootLayout() {
  // Noto Sans KR 불러오기. 글꼴 적용은 ui.tsx의 Txt가 해요.
  const [fontsLoaded, fontError] = useFonts({ NotoSansKR_400Regular, NotoSansKR_700Bold });

  useEffect(() => {
    if (process.env.EXPO_PUBLIC_API_SELFCHECK === '1') runApiSelfCheck();
  }, []);

  if (!fontsLoaded && !fontError) return null;

  return (
    <SessionProvider>
      <DemoFlowProvider>
      <AppProvider>
        {/* 웹으로 열었을 때는 휴대폰 폭으로 가운데에 보여줘요 */}
        <View
          className="flex-1 bg-white"
          style={Platform.OS === 'web' ? { width: '100%', maxWidth: 430, alignSelf: 'center' } : undefined}
        >
          <Stack screenOptions={{ headerShown: false }}>
            {/* 탭 화면에서는 뒤로 스와이프로 가입 화면에 돌아가지 않게 해요 */}
            <Stack.Screen name="(tabs)" options={{ gestureEnabled: false }} />
          </Stack>
          <ToastHost />
        </View>
        <StatusBar style="dark" />
      </AppProvider>
      </DemoFlowProvider>
    </SessionProvider>
  );
}

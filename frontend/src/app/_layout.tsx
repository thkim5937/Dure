import '../global.css';
import { useEffect } from 'react';
import { Platform, View } from 'react-native';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { AppProvider, useApp } from '@/state/AppContext';
import { SessionProvider, useSession } from '@/state/session';
import { DemoFlowProvider } from '@/state/demoFlow';
import { ToastHost } from '@/components/ui';
import { ServerWaking } from '@/components/ServerWaking';
import '@/lib/api'; // 세션 만료 감지를 앱 시작 때 켜요
import { resetTo } from '@/lib/nav';
import { setExpiryHandler } from '@/lib/serverStatus';
import { runApiSelfCheck } from '@/lib/apiSelfCheck';
import { useFonts, NotoSansKR_400Regular, NotoSansKR_700Bold } from '@expo-google-fonts/noto-sans-kr';

// 세션을 잃었을 때(401, 또는 직접 로그아웃하지 않았는데 세션이 사라짐) 로그아웃 정리를 하고 로그인으로 보내요.
// 정리 순서는 useLogout(onboarding.ts)과 같고, 이동 위치만 /login이에요.
function SessionExpiryGuard() {
  const { resetAll, toast } = useApp();
  const { signOut } = useSession();
  useEffect(
    () =>
      setExpiryHandler(() => {
        void (async () => {
          await signOut();
          resetAll();
          resetTo('/login');
          toast('세션이 만료됐어요. 다시 로그인해 주세요');
        })();
      }),
    [signOut, resetAll, toast],
  );
  return null;
}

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
          <ServerWaking />
          <SessionExpiryGuard />
        </View>
        <StatusBar style="dark" />
      </AppProvider>
      </DemoFlowProvider>
    </SessionProvider>
  );
}

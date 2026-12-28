// 01 스플래시
import { useEffect, useState } from 'react';
import { Image, View } from 'react-native';
import { router, useIsFocused } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Button, Txt } from '@/components/ui';
import { C } from '@/lib/colors';
import { goStep, nextStep } from '@/lib/onboarding';
import { useSession } from '@/state/session';

export default function Splash() {
  const insets = useSafeAreaInsets();
  const { session, loading } = useSession();
  const focused = useIsFocused();
  const [failed, setFailed] = useState(false); // 남은 단계를 조회하지 못했을 때
  const [attempt, setAttempt] = useState(0);
  // 로그인 화면이 위에 있을 땐 로그인 화면이 직접 이동해요 (둘 다 이동하면 POP_TO_TOP이 두 번 나가요)
  useEffect(() => {
    if (!session || !focused) return;
    let alive = true;
    nextStep(session).then((step) => {
      if (!alive) return;
      setFailed(!step);
      if (step === 'consent') router.push('/login'); // 동의 시트는 로그인 화면이 띄워요
      else if (step) goStep(step);
    });
    return () => {
      alive = false;
    };
  }, [session, focused, attempt]);
  if (loading || (session && !failed)) return null;
  return (
    <View className="flex-1 bg-charcoal">
      {/* 이 화면이 보일 때만 상태 표시줄 글자를 흰색으로 (벗어나면 루트의 dark로 돌아가요) */}
      {focused && <StatusBar style="light" />}
      <Image
        source={require('../../assets/images/splash-bg.png')}
        style={{ position: 'absolute', width: '100%', height: '100%' }}
        resizeMode="cover"
      />
      <View className="absolute inset-0 bg-black/50" />
      <View className="absolute left-0 right-0 top-1/2 items-center gap-2 px-5">
        <Txt v="h24" tone="white" className="max-w-[350px] text-center">
          동네 가게끼리 협업을 찾아보세요
        </Txt>
        <Txt v="bold" className="text-center" style={{ color: C.sand }}>
          인증된 사업자만 협업을 주고받을 수 있어요
        </Txt>
      </View>
      <View className="mt-auto gap-3 px-5 pt-3" style={{ paddingBottom: insets.bottom + 12 }}>
        {session ? (
          <>
            <Txt tone="white" className="text-center">정보를 불러오지 못했어요</Txt>
            <Button label="다시 시도" onPress={() => setAttempt((n) => n + 1)} />
          </>
        ) : (
          <>
            <Button label="가입하기" onPress={() => router.push({ pathname: '/login', params: { mode: 'signup' } })} />
            <Button label="로그인" variant="secondary" onPress={() => router.push('/login')} />
          </>
        )}
      </View>
    </View>
  );
}

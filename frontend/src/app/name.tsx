// 이름 입력 (가입 1/3). 이름은 한 번만 설정할 수 있어요. 이름은 로그에 남기지 않아요.
import { useState } from 'react';
import { Keyboard, Pressable, TextInput } from 'react-native';
import { CtaBar, Progress, Screen, Txt } from '@/components/ui';
import { useApp } from '@/state/AppContext';
import { useSession } from '@/state/session';
import { supabase } from '@/lib/supabase';
import { goStep, nextStep, useLogout } from '@/lib/onboarding';
import { C } from '@/lib/colors';

export default function Name() {
  const { toast } = useApp();
  const { session } = useSession();
  const logout = useLogout();
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(false); // 이름은 저장됐는데 다음 단계 확인이 실패했을 때
  const [focused, setFocused] = useState(false);

  const route = async () => {
    if (!session) return;
    const step = await nextStep(session);
    if (!step) return setRetry(true);
    setRetry(false);
    if (step === 'consent') return toast('동의 내역을 확인하지 못했어요. 다시 로그인해 주세요');
    goStep(step);
  };

  const submit = async () => {
    Keyboard.dismiss();
    const full = name.trim();
    const len = Array.from(full).length; // DB도 글자 수로 세요
    if (len < 1 || len > 50) return toast('이름은 1~50자로 입력해 주세요');
    if (!session) return;
    setBusy(true);
    // select()로 바뀐 행을 돌려받아요. 0행이면 저장되지 않은 거예요
    const { data, error } = await supabase.from('user_profiles').update({ full_name: full }).eq('id', session.user.id).select('id');
    if (error || !data?.length) {
      setBusy(false);
      return toast('이름을 저장하지 못했어요. 잠시 후 다시 시도해 주세요');
    }
    await route();
    setBusy(false);
  };

  return (
    <Screen
      title=""
      back={false}
      right={
        <Pressable onPress={() => logout('로그아웃했어요')} accessibilityRole="button" hitSlop={8}>
          <Txt v="xs" tone="sub">로그아웃</Txt>
        </Pressable>
      }
      footer={
        <CtaBar
          primary={
            retry
              ? { label: '다시 시도', onPress: async () => { setBusy(true); await route(); setBusy(false); }, disabled: busy }
              : { label: '다음', onPress: submit, disabled: busy || !name.trim() }
          }
        />
      }
    >
      <Progress step={1} total={4} />
      <Txt v="h24">이름을 알려주세요</Txt>
      <Txt tone="sub">이름은 한 번만 설정할 수 있어요.</Txt>
      <TextInput
        value={name}
        onChangeText={setName}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        placeholder="이름 입력"
        placeholderTextColor={C.textSub}
        accessibilityLabel="이름"
        editable={!retry}
        className={`h-12 rounded-lg border bg-white px-3 text-[15px] text-ink ${focused ? 'border-text-sub' : 'border-outline'}`}
        style={{ fontFamily: 'NotoSansKR_400Regular' }}
      />
      {retry && <Txt v="xs" tone="sub">이름은 저장됐어요. 다음 단계를 확인하지 못했어요.</Txt>}
    </Screen>
  );
}

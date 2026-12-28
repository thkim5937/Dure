// 01 로그인 · 휴대폰 번호 화면 + 인증번호(OTP) 시트
import { useEffect, useState } from 'react';
import { Keyboard, KeyboardAvoidingView, Pressable, TextInput, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import type { Session } from '@supabase/supabase-js';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Button, CtaBar, Screen, Txt } from '@/components/ui';
import { ConsentSheet } from '@/components/ConsentSheet';
import { useApp } from '@/state/AppContext';
import { useSession } from '@/state/session';
import { supabase } from '@/lib/supabase';
import { ApiError, userMessage } from '@/lib/api';
import { recordConsents, type ConsentItem } from '@/lib/endpoints';
import { goStep, nextStep, useLogout, type OnboardingStep } from '@/lib/onboarding';
import { C } from '@/lib/colors';

// 숫자만 남기고, 앞자리 0은 국가번호 82로 바꿔 E.164(+82...)로 만들어요
function toE164(input: string) {
  const digits = input.replace(/\D/g, '');
  if (!digits) return '';
  return `+${digits.startsWith('0') ? `82${digits.slice(1)}` : digits}`;
}

// 화면에는 010 0000 0000 처럼 3-4-4로 띄어 보여줘요
const spaced = (d: string) => [d.slice(0, 3), d.slice(3, 7), d.slice(7)].filter(Boolean).join(' ');

export default function Login() {
  const { toast } = useApp();
  const { session } = useSession();
  const logout = useLogout();
  const signup = useLocalSearchParams<{ mode?: string }>().mode === 'signup';
  const insets = useSafeAreaInsets();
  const [phone, setPhone] = useState(''); // 숫자만
  const [code, setCode] = useState('');
  const [sheet, setSheet] = useState<'none' | 'consent' | 'otp'>('none');
  const [pending, setPending] = useState<ConsentItem[] | null>(null); // 가입 모드에서 로그인 전에 받은 동의
  const [signedIn, setSignedIn] = useState(!!session);
  const [retry, setRetry] = useState(false); // 남은 단계 조회 실패
  const [resumeSession] = useState(session); // 열릴 때 이미 세션이 있었는지 (verify 뒤의 세션 변화와 구분해요)
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState(false);

  // 번호·인증번호·토큰은 로그나 토스트에 남기지 않아요
  const sendOtp = async () => {
    setBusy(true);
    const { error } = await supabase.auth.signInWithOtp({ phone: toE164(phone), options: { shouldCreateUser: true } });
    setBusy(false);
    if (error) return toast('인증번호를 보내지 못했어요. 번호를 확인해 주세요');
    setSheet('otp');
  };

  // 가입 모드는 동의를 먼저 받고 나서 인증번호를 보내요
  const requestCode = () => {
    if (toE164(phone).length < 8) return toast('휴대폰 번호를 확인해 주세요');
    if (signup && !pending) return setSheet('consent');
    void sendOtp();
  };

  // 남은 단계로 이동. collected: 이번에 시트에서 받은 동의 (이미 동의한 사용자에겐 보내지 않아요)
  const proceed = async (s: Session, collected: ConsentItem[] | null) => route(await nextStep(s), collected);

  const route = (step: OnboardingStep | null, collected: ConsentItem[] | null) => {
    if (!step) return setRetry(true);
    setRetry(false);
    if (step !== 'consent') return goStep(step);
    if (collected) return submitConsents(collected);
    setSheet('consent'); // 새 번호로 로그인했거나 가입을 이어 가는 경우
  };

  const submitConsents = async (items: ConsentItem[]) => {
    setBusy(true);
    try {
      await recordConsents(items);
      const { data, error } = await supabase.auth.refreshSession();
      if (error || !data.session) {
        setSheet('consent'); // 같은 시트에서 다시 시도해요 (서버는 같은 동의를 다시 받아도 안전해요)
        return toast('동의 내용을 반영하지 못했어요. 다시 시도해 주세요');
      }
      setSheet('none');
      await proceed(data.session, null);
    } catch (e) {
      setSheet('consent');
      toast(e instanceof ApiError ? userMessage(e) : '동의 내용을 저장하지 못했어요. 다시 시도해 주세요');
    } finally {
      setBusy(false);
    }
  };

  const onConsent = (items: ConsentItem[]) => {
    if (signedIn) return void submitConsents(items);
    setPending(items);
    setSheet('none');
    void sendOtp();
  };

  // 동의 없이 닫기: 로그인된 상태면 로그아웃하고 스플래시로, 아직이면 시트만 닫아요
  const closeConsent = () => {
    if (signedIn) return void logout();
    setSheet('none');
  };

  // 이미 세션이 있는 채로 열렸을 때(동의 단계 이어하기)
  useEffect(() => {
    if (resumeSession) void nextStep(resumeSession).then((step) => route(step, null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const verify = async () => {
    if (code.length !== 6) return toast('인증번호 6자리를 입력해 주세요');
    setBusy(true);
    const { data, error } = await supabase.auth.verifyOtp({ phone: toE164(phone), token: code, type: 'sms' });
    if (error || !data.session) {
      setBusy(false);
      return toast('인증번호가 맞지 않아요');
    }
    setBusy(false);
    setSignedIn(true);
    setSheet('none');
    setCode('');
    await proceed(data.session, pending);
  };

  // 토스트가 키보드에 가리지 않게, 버튼을 누르면 키보드를 먼저 내려요
  const press = (action: () => void) => () => {
    Keyboard.dismiss();
    action();
  };

  const closeSheet = () => {
    Keyboard.dismiss();
    setSheet('none');
    setCode('');
  };

  return (
    <View className="flex-1">
      <Screen title="" footer={
          <CtaBar
            primary={
              retry && session
                ? { label: '다시 시도', onPress: press(() => void proceed(session, null)), disabled: busy }
                : { label: '인증 요청', onPress: press(requestCode), disabled: busy }
            }
          />
        }>
        <Txt v="h24">전화번호를 입력해주세요</Txt>
        <TextInput
          value={spaced(phone)}
          onChangeText={(v) => setPhone(v.replace(/\D/g, ''))}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          placeholder="010 0000 0000"
          placeholderTextColor={C.textSub}
          keyboardType="phone-pad"
          accessibilityLabel="휴대폰 번호"
          className={`h-12 rounded-lg border bg-white px-3 text-[15px] text-ink ${focused ? 'border-text-sub' : 'border-outline'}`}
          style={{ fontFamily: 'NotoSansKR_400Regular' }}
        />
      </Screen>

      {/* RN Modal을 쓰면 토스트가 뒤에 가려져서, 화면 안에 겹쳐 그려요 */}
      {sheet === 'consent' && <ConsentSheet onSubmit={onConsent} onClose={closeConsent} busy={busy} />}
      {sheet === 'otp' && (
        <KeyboardAvoidingView behavior="padding" className="absolute inset-0 justify-end">
          <Pressable
            onPress={closeSheet}
            accessibilityRole="button"
            accessibilityLabel="닫기"
            className="absolute inset-0 bg-black/50"
          />
          <View
            accessibilityViewIsModal
            className="gap-10 rounded-t-[20px] bg-white p-5"
            style={{ paddingBottom: insets.bottom + 20 }}
          >
            <Txt v="h24">인증번호를 입력해 주세요</Txt>
            <View className="flex-row gap-3">
              {Array.from({ length: 6 }, (_, i) => (
                <View key={i} className="h-12 flex-1 items-center justify-center rounded-lg border border-outline">
                  <Txt v="bold">{code[i] ?? ''}</Txt>
                </View>
              ))}
              {/* 글자를 투명하게 한 입력칸을 6칸 위에 덮어서, 칸을 누르면 키보드가 올라와요 */}
              <TextInput
                value={code}
                onChangeText={(v) => setCode(v.replace(/\D/g, '').slice(0, 6))}
                keyboardType="number-pad"
                maxLength={6}
                textContentType="oneTimeCode"
                autoComplete="one-time-code"
                autoFocus
                caretHidden
                underlineColorAndroid="transparent"
                selectionColor="transparent"
                accessibilityLabel="인증번호 6자리"
                className="absolute inset-0 text-transparent"
              />
            </View>
            <View className="gap-3">
              <Button label="다음" onPress={press(() => void verify())} disabled={busy || code.length !== 6} />
              <Button label="재전송" variant="secondary" onPress={press(() => void sendOtp())} disabled={busy} />
            </View>
          </View>
        </KeyboardAvoidingView>
      )}
    </View>
  );
}

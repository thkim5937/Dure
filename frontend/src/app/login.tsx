// 01 로그인 · 휴대폰 번호 화면 + 인증번호(OTP) 시트
import { useState } from 'react';
import { Keyboard, KeyboardAvoidingView, Pressable, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Button, CtaBar, Screen, Txt } from '@/components/ui';
import { useApp } from '@/state/AppContext';
import { supabase } from '@/lib/supabase';
import { resetTo } from '@/lib/nav';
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
  const insets = useSafeAreaInsets();
  const [phone, setPhone] = useState(''); // 숫자만
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false); // 인증번호 시트가 열려 있는지
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState(false);

  // 번호·인증번호·토큰은 로그나 토스트에 남기지 않아요
  const sendCode = async () => {
    const e164 = toE164(phone);
    if (e164.length < 8) return toast('휴대폰 번호를 확인해 주세요');
    setBusy(true);
    const { error } = await supabase.auth.signInWithOtp({ phone: e164, options: { shouldCreateUser: false } });
    setBusy(false);
    if (error) return toast('인증번호를 보내지 못했어요. 번호를 확인해 주세요');
    setSent(true);
  };

  const verify = async () => {
    if (code.length !== 6) return toast('인증번호 6자리를 입력해 주세요');
    setBusy(true);
    const { error } = await supabase.auth.verifyOtp({ phone: toE164(phone), token: code, type: 'sms' });
    setBusy(false);
    if (error) return toast('인증번호가 맞지 않아요');
    resetTo('/home');
  };

  // 토스트가 키보드에 가리지 않게, 버튼을 누르면 키보드를 먼저 내려요
  const press = (action: () => void) => () => {
    Keyboard.dismiss();
    action();
  };

  const closeSheet = () => {
    Keyboard.dismiss();
    setSent(false);
    setCode('');
  };

  return (
    <View className="flex-1">
      <Screen title="" footer={<CtaBar primary={{ label: '인증 요청', onPress: press(sendCode), disabled: busy }} />}>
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
      {sent && (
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
              <Button label="다음" onPress={press(verify)} disabled={busy || code.length !== 6} />
              <Button label="재전송" variant="secondary" onPress={press(sendCode)} disabled={busy} />
            </View>
          </View>
        </KeyboardAvoidingView>
      )}
    </View>
  );
}

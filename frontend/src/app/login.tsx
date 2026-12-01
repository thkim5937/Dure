// 01 로그인 · 휴대폰 번호 + 인증번호(OTP)
import { useState } from 'react';
import { CtaBar, Field, Screen } from '@/components/ui';
import { useApp } from '@/state/AppContext';
import { supabase } from '@/lib/supabase';
import { resetTo } from '@/lib/nav';

// 숫자만 남기고, 앞자리 0은 국가번호 82로 바꿔 E.164(+82...)로 만들어요
function toE164(input: string) {
  const digits = input.replace(/\D/g, '');
  if (!digits) return '';
  return `+${digits.startsWith('0') ? `82${digits.slice(1)}` : digits}`;
}

export default function Login() {
  const { toast } = useApp();
  const [phone, setPhone] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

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

  return (
    <Screen
      title="로그인"
      back={false}
      big
      footer={
        <CtaBar
          primary={{
            label: sent ? '로그인' : '인증번호 받기',
            onPress: sent ? verify : sendCode,
            disabled: busy,
          }}
          secondary={
            sent
              ? {
                  label: '번호 다시 입력',
                  variant: 'ghost',
                  onPress: () => {
                    setSent(false);
                    setCode('');
                  },
                }
              : undefined
          }
        />
      }
    >
      {sent ? (
        <Field
          label="인증번호"
          placeholder="6자리 숫자"
          keyboardType="number-pad"
          value={code}
          onChangeText={(v) => setCode(v.replace(/\D/g, '').slice(0, 6))}
        />
      ) : (
        <Field
          label="휴대폰 번호"
          placeholder="01012345678"
          keyboardType="phone-pad"
          value={phone}
          onChangeText={setPhone}
        />
      )}
    </Screen>
  );
}

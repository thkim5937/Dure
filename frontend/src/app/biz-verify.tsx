// 02 사업자 인증 신청. businessId가 있으면 반려된 가게를 다시 신청해요 (E-04), 없으면 새로 신청해요 (E-03).
// 사업자 등록번호·대표자명은 로그에 남기지 않아요.
import { useState } from 'react';
import { Keyboard, Pressable } from 'react-native';
import { Redirect, useLocalSearchParams } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { useSession } from '@/state/session';
import { CtaBar, Field, Progress, Screen, Txt } from '@/components/ui';
import { ApiError, userMessage } from '@/lib/api';
import { createBusiness, reapplyVerification } from '@/lib/endpoints';
import { nextStep, useLogout } from '@/lib/onboarding';
import { resetTo } from '@/lib/nav';

const len = (s: string) => Array.from(s).length;

// YYYYMMDD → YYYY-MM-DD. 비어 있으면 '', 없는 날짜면 null
function parseDate(input: string): string | null {
  const d = input.replace(/\D/g, '');
  if (!d) return '';
  if (d.length !== 8) return null;
  const [y, m, day] = [Number(d.slice(0, 4)), Number(d.slice(4, 6)), Number(d.slice(6))];
  const t = new Date(Date.UTC(y, m - 1, day));
  if (y < 1900 || t.getUTCFullYear() !== y || t.getUTCMonth() !== m - 1 || t.getUTCDate() !== day) return null;
  return `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6)}`;
}

export default function BizVerify() {
  const { businessId } = useLocalSearchParams<{ businessId?: string }>();
  const reapplyId = businessId === undefined ? null : Number(businessId);
  const { toast } = useApp();
  const { session } = useSession();
  const logout = useLogout();
  const [biz, setBiz] = useState('');
  const [owner, setOwner] = useState('');
  const [name, setName] = useState('');
  const [date, setDate] = useState('');
  const [busy, setBusy] = useState(false);

  if (reapplyId !== null && !(Number.isInteger(reapplyId) && reapplyId > 0)) return <Redirect href="/biz-status" />;

  const submit = async () => {
    Keyboard.dismiss();
    const digits = biz.replace(/\D/g, '');
    const rep = owner.trim();
    const bname = name.trim();
    const opening = parseDate(date);
    if (digits.length !== 10) return toast('사업자 등록번호 10자리를 입력해 주세요');
    if (len(rep) < 1 || len(rep) > 100) return toast('대표자명은 1~100자로 입력해 주세요');
    if (reapplyId === null && (len(bname) < 1 || len(bname) > 100)) return toast('상호명은 1~100자로 입력해 주세요');
    if (opening === null) return toast('개업일자는 20240101 형식으로 입력해 주세요');

    setBusy(true);
    try {
      const common = { business_number: digits, representative_name: rep, ...(opening ? { opening_date: opening } : {}) };
      if (reapplyId === null) await createBusiness({ ...common, business_name: bname });
      else await reapplyVerification(reapplyId, common);
      resetTo('/biz-status');
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) {
        // 서버가 받았는지 알 수 없어요. 다시 보내지 않고 가게가 생겼는지만 확인해요.
        const step = session ? await nextStep(session) : null;
        if (step === 'status' || step === 'home') return resetTo('/biz-status');
      }
      toast(userMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen
      title="사업자 인증"
      gap={12}
      // 가입 중에는 동의·이름 단계로 돌아갈 수 없어요. 나갈 때는 로그아웃만 해요
      back={reapplyId !== null}
      right={
        reapplyId !== null ? undefined : (
          <Pressable onPress={() => logout('로그아웃했어요')} accessibilityRole="button" hitSlop={8}>
            <Txt v="xs" tone="sub">로그아웃</Txt>
          </Pressable>
        )
      }
      footer={<CtaBar primary={{ label: busy ? '요청하는 중…' : '인증 요청하기', disabled: busy, onPress: submit }} />}
    >
      <Progress step={2} total={4} />
      <Txt v="h22">사업자 정보를 입력해주세요</Txt>
      <Txt tone="sub">관리자가 확인한 뒤 인증된 사업자만 협업을 주고받을 수 있어요</Txt>
      <Field label="사업자 등록번호" placeholder="000 00 00000" keyboardType="number-pad" value={biz} onChangeText={setBiz} />
      <Field label="대표자명" placeholder="이름 입력" value={owner} onChangeText={setOwner} />
      {reapplyId === null && <Field label="상호명" placeholder="가게 이름 입력" value={name} onChangeText={setName} />}
      <Field label="개업일자 (선택)" placeholder="20240101" keyboardType="number-pad" value={date} onChangeText={setDate} />
    </Screen>
  );
}

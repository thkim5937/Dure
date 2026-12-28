// 가입 동의 시트. 로그인 화면의 인증번호 시트와 같이 RN Modal 대신 화면 위에 겹쳐 그려요 (토스트가 가려지지 않게).
import { useState } from 'react';
import { KeyboardAvoidingView, Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Button, Checkbox, Txt } from '@/components/ui';
import { useApp } from '@/state/AppContext';
import type { ConsentItem } from '@/lib/endpoints';

const VERSION = '1';

export function ConsentSheet({
  onSubmit,
  onClose,
  busy = false,
}: {
  onSubmit: (items: ConsentItem[]) => void;
  onClose: () => void;
  busy?: boolean;
}) {
  const { toast } = useApp();
  const insets = useSafeAreaInsets();
  const [terms, setTerms] = useState(false);
  const [privacy, setPrivacy] = useState(false);
  const [phone, setPhone] = useState(false);
  const [ai, setAi] = useState(false);

  const submit = () =>
    onSubmit([
      { type: 'terms_of_service', accepted: terms, version: VERSION },
      { type: 'privacy_policy', accepted: privacy, version: VERSION },
      { type: 'phone_collection', accepted: phone, version: VERSION },
      { type: 'ai_external_transfer', accepted: ai, version: VERSION }, // 선택: 체크 안 해도 false로 보내요
    ]);

  return (
    <KeyboardAvoidingView behavior="padding" className="absolute inset-0 justify-end">
      <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="닫기" className="absolute inset-0 bg-black/50" />
      <View
        accessibilityViewIsModal
        className="gap-4 rounded-t-[20px] bg-white p-5"
        style={{ paddingBottom: insets.bottom + 20 }}
      >
        <Checkbox checked={terms} onChange={setTerms} label="(필수) 이용약관에 동의합니다." />
        <Checkbox checked={privacy} onChange={setPrivacy} label="(필수) 개인정보 수집·이용에 동의합니다." />
        <Checkbox checked={phone} onChange={setPhone} label="(필수) 전화번호 수집 및 인증에 동의합니다." />
        <Checkbox checked={ai} onChange={setAi} label="(선택) 사진의 외부 AI 전송에 동의합니다." />
        <Pressable onPress={() => toast('(구현 예정)')} accessibilityRole="link">
          <Txt v="xs" tone="sub" style={{ textDecorationLine: 'underline' }}>
            개인정보 처리방침 및 인증 데이터 처리 안내
          </Txt>
        </Pressable>
        <Button label="다음" onPress={submit} disabled={busy || !(terms && privacy && phone)} />
      </View>
    </KeyboardAvoidingView>
  );
}

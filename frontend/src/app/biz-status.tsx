// 사업자 인증 심사 상태. 심사 중이면 기다리고, 반려면 사유를 보고 다시 신청하고, 승인되면 프로필 설정으로 가요.
// 반려 사유는 로그에 남기지 않아요.
import { useCallback, useEffect, useState } from 'react';
import { Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { Card, CtaBar, Screen, Txt } from '@/components/ui';
import { supabase } from '@/lib/supabase';
import { useLogout } from '@/lib/onboarding';
import { resetTo } from '@/lib/nav';
import { useDemoFlow } from '@/state/demoFlow';

type Status = { id: number; status: 'pending' | 'verified' | 'rejected'; reason: string | null };
const ERROR = '심사 상태를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.';

async function load(): Promise<Status | null> {
  const mine = await supabase.rpc('my_business_ids');
  if (mine.error) return null;
  const ids = (mine.data ?? []) as number[];
  if (!ids.length) return null;
  const biz = await supabase
    .from('business_profiles')
    .select('id,verification_status')
    .in('id', ids)
    .order('id', { ascending: false })
    .limit(1)
    .maybeSingle();
  if (biz.error || !biz.data) return null;
  const status = biz.data.verification_status as Status['status'];
  let reason: string | null = null;
  if (status === 'rejected') {
    const v = await supabase
      .from('business_verifications')
      .select('reject_reason')
      .eq('business_id', biz.data.id)
      .order('attempt_no', { ascending: false })
      .limit(1)
      .maybeSingle();
    if (v.error) return null;
    reason = v.data?.reject_reason ?? null;
  }
  return { id: biz.data.id, status, reason };
}

export default function BizStatus() {
  const logout = useLogout();
  const { reloadMyBusiness } = useDemoFlow();
  const [info, setInfo] = useState<Status | null>(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);

  const apply = useCallback(
    async (s: Status | null) => {
      setInfo(s);
      setFailed(!s);
      setLoading(false);
      if (s?.status === 'verified') {
        await reloadMyBusiness();
        resetTo('/profile-setup');
      }
    },
    [reloadMyBusiness],
  );
  const refresh = async () => {
    setLoading(true);
    await apply(await load());
  };

  useEffect(() => {
    let alive = true;
    void load().then((s) => {
      if (alive) void apply(s);
    });
    return () => {
      alive = false;
    };
  }, [apply]);

  const footer = loading ? undefined : failed ? (
    <CtaBar primary={{ label: '다시 시도', onPress: refresh }} />
  ) : info?.status === 'pending' ? (
    <CtaBar primary={{ label: '새로고침', onPress: refresh }} />
  ) : info?.status === 'rejected' ? (
    <CtaBar primary={{ label: '다시 신청하기', onPress: () => router.push({ pathname: '/biz-verify', params: { businessId: String(info.id) } }) }} />
  ) : undefined;

  return (
    <Screen
      title="사업자 인증"
      back={false}
      right={
        <Pressable onPress={() => logout('로그아웃했어요')} accessibilityRole="button" hitSlop={8}>
          <Txt v="xs" tone="sub">로그아웃</Txt>
        </Pressable>
      }
      footer={footer}
    >
      {loading ? (
        <Txt tone="sub">심사 상태를 확인하고 있어요…</Txt>
      ) : failed ? (
        <Txt tone="sub">{ERROR}</Txt>
      ) : info?.status === 'rejected' ? (
        <View className="gap-3">
          <Txt v="h22">인증이 반려됐어요</Txt>
          <Card gap={8}>
            <Txt v="bold">반려 사유</Txt>
            <Txt tone="sub">{info.reason ?? '사유가 등록되지 않았어요.'}</Txt>
          </Card>
          <Txt tone="sub">내용을 고쳐서 다시 신청할 수 있어요</Txt>
        </View>
      ) : (
        <View className="gap-3">
          <Txt v="h22">심사 중이에요</Txt>
          <Txt tone="sub">관리자가 사업자 정보를 확인하고 있어요. 결과가 나오면 새로고침해 주세요.</Txt>
        </View>
      )}
    </Screen>
  );
}

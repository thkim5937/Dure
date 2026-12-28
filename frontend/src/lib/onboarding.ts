// 가입 후 남은 단계를 알려줘요. 순서: 동의 → 이름 → 사업자 → 홈. 조회가 실패하면 null (끝난 단계로 보지 않아요).
import type { Session } from '@supabase/supabase-js';
import { supabase } from '@/lib/supabase';
import { resetTo } from '@/lib/nav';
import { useApp } from '@/state/AppContext';
import { useSession } from '@/state/session';

export type OnboardingStep = 'consent' | 'name' | 'business' | 'home';

// ai_external_transfer(선택)는 막지 않아요
const REQUIRED = ['terms_of_service', 'privacy_policy', 'phone_collection'] as const;

export const needsConsent = (session: Session) => {
  const consents = (session.user.app_metadata?.consents ?? {}) as Record<string, { accepted?: boolean } | undefined>;
  return REQUIRED.some((t) => consents[t]?.accepted !== true);
};

export async function nextStep(session: Session): Promise<OnboardingStep | null> {
  if (needsConsent(session)) return 'consent';

  const profile = await supabase.from('user_profiles').select('full_name').eq('id', session.user.id).maybeSingle();
  if (profile.error || !profile.data) return null; // 행이 없는 것도 확인 실패예요
  if (!profile.data.full_name?.trim()) return 'name';

  const mine = await supabase.rpc('my_business_ids');
  if (mine.error) return null;
  return ((mine.data ?? []) as number[]).length ? 'home' : 'business';
}

const ROUTE = { name: '/name', business: '/biz-verify', home: '/home' } as const;
export const goStep = (step: Exclude<OnboardingStep, 'consent'>) => resetTo(ROUTE[step]);

/** 기존 로그아웃 순서(설정 화면과 같아요): 세션 삭제 → 앱 상태 초기화 → 스플래시 → 안내 */
export function useLogout() {
  const { resetAll, toast } = useApp();
  const { signOut } = useSession();
  return async (message?: string) => {
    await signOut();
    resetAll();
    resetTo('/');
    if (message) toast(message);
  };
}

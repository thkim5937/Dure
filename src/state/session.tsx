// 로그인 세션. 저장된 세션을 불러오고, 로그인/로그아웃 변화를 따라가요.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { Session } from '@supabase/supabase-js';
import { supabase } from '@/lib/supabase';

type SessionValue = {
  session: Session | null;
  loading: boolean;
  signOut: () => Promise<void>;
};

const SessionContext = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    supabase.auth.getSession().then(({ data }) => {
      if (!alive) return;
      // 토큰·사용자 id는 로그에 남기지 않아요
      console.log(`[auth] session: ${data.session ? 'present' : 'none'}`);
      setSession(data.session);
      setLoading(false);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => {
      alive = false;
      data.subscription.unsubscribe();
    };
  }, []);

  const value = useMemo<SessionValue>(
    () => ({
      session,
      loading,
      signOut: async () => {
        // local: 네트워크와 무관하게 이 기기의 저장 세션을 지워요 (global은 오류 시 세션이 남아요)
        await supabase.auth.signOut({ scope: 'local' });
        setSession(null); // SIGNED_OUT 이벤트를 기다리지 않고 바로 비워요
      },
    }),
    [session, loading],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error('useSession은 SessionProvider 안에서만 쓸 수 있어요');
  return ctx;
}

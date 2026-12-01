// Supabase 클라이언트. 앱에는 publishable(anon) 키만 넣어요. 관리자(서버 전용) 키는 절대 넣지 않아요.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createClient } from '@supabase/supabase-js';
import { AppState, Platform } from 'react-native';

// Expo는 process.env.EXPO_PUBLIC_* 를 정적으로 치환하므로 동적 접근(process.env[name]) 대신 직접 읽어요.
const url = process.env.EXPO_PUBLIC_SUPABASE_URL;
const key = process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

if (!url) throw new Error('EXPO_PUBLIC_SUPABASE_URL 환경변수가 없어요 (.env.example 참고)');
if (!key) throw new Error('EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY 환경변수가 없어요 (.env.example 참고)');

export const supabase = createClient(url, key, {
  auth: {
    storage: AsyncStorage,
    autoRefreshToken: true,
    persistSession: true,
    detectSessionInUrl: false,
  },
});

// 앱이 화면에 보일 때만 토큰을 자동 갱신해요. (Supabase 문서: 웹에서는 등록하지 않아요)
if (Platform.OS !== 'web') {
  AppState.addEventListener('change', (state) => {
    if (state === 'active') supabase.auth.startAutoRefresh();
    else supabase.auth.stopAutoRefresh();
  });
}

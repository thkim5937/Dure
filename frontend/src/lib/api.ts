// 백엔드(FastAPI) 공통 클라이언트. 성공하면 {"data": ...}에서 data만 돌려주고, 실패하면 ApiError를 던져요.
// 토큰은 supabase 세션에서 가져오고, 로그에는 절대 남기지 않아요.
import { supabase } from '@/lib/supabase';
import { askRetry, markServerOk, rearmSessionExpiry, sessionExpired, trackRequest } from '@/lib/serverStatus';

// Expo는 process.env.EXPO_PUBLIC_* 를 정적으로 치환하므로 직접 읽어요.
const rawBase = process.env.EXPO_PUBLIC_API_BASE_URL;
if (!rawBase) throw new Error('EXPO_PUBLIC_API_BASE_URL 환경변수가 없어요 (.env.example 참고)');
const BASE_URL = rawBase.replace(/\/+$/, '');

const DEFAULT_TIMEOUT_MS = 75_000; // Render 무료 플랜 콜드스타트(약 1분) 대비

export class ApiError extends Error {
  constructor(
    public status: number, // 네트워크/타임아웃은 0
    public code: string,
    message: string,
    public details: unknown[] = [],
    public requestId: string | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

// 자가점검 로그용: 가장 최근 응답의 X-Request-Id
export let lastRequestId: string | null = null;

export type RequestOptions = {
  query?: Record<string, string | number>;
  body?: unknown;
  timeoutMs?: number;
  /** true면 {"data": ...} 포장 없이 본문 그대로 돌려줘요 (/health 전용) */
  raw?: boolean;
  /** false면 Authorization 헤더를 붙이지 않아요 */
  auth?: boolean;
};

// 세션 만료 감지: 로그아웃을 직접 누른 경우와 구분하려고 signOut 호출 중에만 userSignOut을 켜요.
// 사용자가 한 로그아웃이 아닌데 SIGNED_OUT이 오면(리프레시 토큰 거절 등) 세션을 잃은 거예요.
let userSignOut = false;
let hadSession = false;
const rawSignOut = supabase.auth.signOut.bind(supabase.auth);
supabase.auth.signOut = async (...args: Parameters<typeof rawSignOut>) => {
  userSignOut = true;
  try {
    return await rawSignOut(...args);
  } finally {
    userSignOut = false;
  }
};
supabase.auth.onAuthStateChange((event, session) => {
  if (session) {
    hadSession = true;
    if (event === 'SIGNED_IN') rearmSessionExpiry();
  } else if (event === 'SIGNED_OUT') {
    const lost = hadSession && !userSignOut;
    hadSession = false;
    if (lost) sessionExpired();
  }
});

/** GET은 시간 초과/네트워크 오류면 배너의 "다시 시도"를 기다려요. POST는 다시 보내지 않아요. */
export function apiRequest<T>(method: 'GET' | 'POST', path: string, opts: RequestOptions = {}): Promise<T> {
  return method === 'GET' ? getWithRetry<T>(path, opts) : attempt<T>(method, path, opts);
}

async function getWithRetry<T>(path: string, opts: RequestOptions): Promise<T> {
  try {
    return await attempt<T>('GET', path, opts);
  } catch (e) {
    if (e instanceof ApiError && e.status === 0) return askRetry(() => getWithRetry<T>(path, opts), e);
    throw e;
  }
}

async function attempt<T>(method: 'GET' | 'POST', path: string, opts: RequestOptions): Promise<T> {
  const done = trackRequest();
  try {
    return await send<T>(method, path, opts);
  } finally {
    done();
  }
}

async function send<T>(method: 'GET' | 'POST', path: string, opts: RequestOptions): Promise<T> {
  const qs = opts.query
    ? '?' + Object.entries(opts.query).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&')
    : '';
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.auth !== false) {
    const { data } = await supabase.auth.getSession();
    if (data.session) headers.Authorization = `Bearer ${data.session.access_token}`;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), opts.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}${qs}`, {
      method,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: controller.signal,
    });
  } catch (e) {
    if (controller.signal.aborted) throw new ApiError(0, 'CLIENT_TIMEOUT', '요청 시간이 초과됐어요');
    throw new ApiError(0, 'NETWORK_ERROR', e instanceof Error ? e.message : '네트워크 오류');
  } finally {
    clearTimeout(timer);
  }

  const requestId = res.headers.get('X-Request-Id');
  lastRequestId = requestId;
  let json: any;
  try {
    json = await res.json();
  } catch {
    json = undefined; // 본문이 JSON이 아님
  }

  if (!res.ok) {
    if (res.status === 401 && opts.auth !== false && hadSession) sessionExpired();
    const err = json?.error;
    if (err && typeof err.code === 'string') {
      throw new ApiError(res.status, err.code, String(err.message ?? ''), Array.isArray(err.details) ? err.details : [], requestId);
    }
    throw new ApiError(res.status, 'HTTP_ERROR', `HTTP ${res.status}`, [], requestId);
  }
  if (json === undefined) throw new ApiError(res.status, 'HTTP_ERROR', '응답을 읽을 수 없어요', [], requestId);
  markServerOk();
  return (opts.raw ? json : json.data) as T;
}

// 백엔드가 정의한 에러 코드(app/core/errors.py ErrorCode) + 클라이언트 코드 3개
const MESSAGES: Record<string, string> = {
  AUTH_REQUIRED: '로그인이 필요해요. 다시 로그인해 주세요.',
  AUTH_FORBIDDEN: '이 작업을 할 권한이 없어요.',
  BUSINESS_NOT_VERIFIED: '사업자 인증을 먼저 완료해 주세요.',
  CONSENT_REQUIRED: 'AI 기능 이용 동의가 필요해요.',
  NOT_FOUND: '대상을 찾을 수 없어요.',
  BUSINESS_NUMBER_DUPLICATE: '이미 등록된 사업자 등록번호예요.',
  REQUEST_INVALID_STATE: '지금 상태에서는 할 수 없는 작업이에요. (이미 보냈거나 처리된 요청일 수 있어요)',
  REQUEST_VALIDATION_FAILED: '입력한 내용을 다시 확인해 주세요.',
  RATE_LIMITED: '요청이 너무 많아요. 잠시 후 다시 시도해 주세요.',
  AI_LIMIT_EXCEEDED: '오늘 AI 사용 한도를 모두 썼어요. 내일 다시 이용해 주세요.',
  AI_TIMEOUT: 'AI 응답이 늦어지고 있어요. 잠시 후 다시 시도해 주세요.',
  AI_UNAVAILABLE: 'AI를 지금은 사용할 수 없어요. 잠시 후 다시 시도해 주세요.',
  INTERNAL_ERROR: '서버에 문제가 생겼어요. 잠시 후 다시 시도해 주세요.',
  HTTP_ERROR: '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
  CLIENT_TIMEOUT: '서버 응답이 너무 늦어요. 잠시 후 다시 시도해 주세요.',
  NETWORK_ERROR: '네트워크 연결을 확인해 주세요.',
};

export function userMessage(err: unknown): string {
  return (err instanceof ApiError && MESSAGES[err.code]) || '알 수 없는 오류가 생겼어요. 잠시 후 다시 시도해 주세요.';
}

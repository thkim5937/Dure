// 서버 상태 알림용 작은 저장소: (1) 서버 깨우는 중 배너, (2) GET 재시도 대기, (3) 세션 만료 신호.
// api.ts가 값을 바꾸고, 화면(ServerWaking, 루트 레이아웃)이 구독해요. 토큰·응답 본문은 여기 오지 않아요.
import { useSyncExternalStore } from 'react';

const COLD_AFTER_MS = 15 * 60_000; // 마지막 성공 응답 후 이만큼 지나면 서버가 잠들었다고 봐요
const SHOW_AFTER_MS = 5_000; // 이 시간이 지나도 응답이 없을 때만 배너를 보여줘요

type View = 'hidden' | 'waking' | 'retry';
type Pending = { retry: () => void; dismiss: () => void };

let lastOkAt = 0; // 0 = 앱 시작 후 아직 성공한 요청이 없어요
let slowCount = 0; // 5초 넘게 기다리는 첫 요청 수
let pending: Pending[] = []; // 재시도를 기다리는 GET들
let view: View = 'hidden';
const subs = new Set<() => void>();

function update() {
  const next: View = pending.length ? 'retry' : slowCount > 0 ? 'waking' : 'hidden';
  if (next === view) return;
  view = next;
  subs.forEach((f) => f());
}

export function useServerView(): View {
  return useSyncExternalStore(
    (cb) => {
      subs.add(cb);
      return () => void subs.delete(cb);
    },
    () => view,
  );
}

/** 요청을 시작할 때 부르고, 끝나면(성공이든 실패든) 돌려받은 함수를 불러요 */
export function trackRequest(): () => void {
  const cold = Date.now() - lastOkAt > COLD_AFTER_MS;
  let ended = false;
  let counted = false;
  const timer = cold
    ? setTimeout(() => {
        if (ended) return;
        counted = true;
        slowCount++;
        update();
      }, SHOW_AFTER_MS)
    : undefined;
  return () => {
    ended = true;
    clearTimeout(timer);
    if (counted) {
      slowCount--;
      update();
    }
  };
}

export const markServerOk = () => {
  lastOkAt = Date.now();
};

/** 실패한 GET을 붙잡아 둬요. "다시 시도"면 run()의 결과로 원래 호출자를 이어가고, 닫으면 error로 거절해요 */
export function askRetry<T>(run: () => Promise<T>, error: unknown): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    pending.push({ retry: () => void run().then(resolve, reject), dismiss: () => reject(error) });
    update();
  });
}

function drain(act: (p: Pending) => void) {
  const batch = pending;
  pending = [];
  update();
  batch.forEach(act);
}
export const retryAll = () => drain((p) => p.retry());
export const dismissAll = () => drain((p) => p.dismiss());

// --- 세션 만료: 병렬 401이 여러 번 와도 한 번만 처리해요. 다시 로그인(SIGNED_IN)하면 풀려요.
let expired = false;
let queued = false;
let onExpired: (() => void) | null = null;

export function sessionExpired() {
  if (expired) return;
  expired = true;
  if (onExpired) onExpired();
  else queued = true; // 레이아웃이 아직 안 떴으면 뜨는 즉시 처리해요
}
export const rearmSessionExpiry = () => {
  expired = false;
};
export function setExpiryHandler(h: () => void) {
  onExpired = h;
  if (queued) {
    queued = false;
    h();
  }
  return () => {
    if (onExpired === h) onExpired = null;
  };
}

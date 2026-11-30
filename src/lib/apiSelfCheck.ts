// 실기기에서 200/401 분기를 확인하는 점검용이에요. 본문과 토큰은 찍지 않아요.
import { ApiError, lastRequestId } from '@/lib/api';
import { getHealth, getLatestRecommendations } from '@/lib/endpoints';

async function check(name: string, call: () => Promise<unknown>) {
  try {
    await call();
    console.log(`[api-check] ${name} status=200 code=ok requestId=${lastRequestId ?? '-'}`);
  } catch (e) {
    if (e instanceof ApiError) console.log(`[api-check] ${name} status=${e.status} code=${e.code} requestId=${e.requestId ?? '-'}`);
    else console.log(`[api-check] ${name} status=0 code=UNKNOWN requestId=-`);
  }
}

export async function runApiSelfCheck() {
  await check('health', getHealth);
  await check('E-11', () => getLatestRecommendations(101));
}

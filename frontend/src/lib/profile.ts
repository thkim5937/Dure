// 가게 프로필(business_profiles) 읽기·쓰기. 값은 영어 코드로 저장하고 화면에는 한글 라벨을 보여줘요.
import { useCallback, useEffect } from 'react';
import { supabase } from '@/lib/supabase';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { SEOUL_DISTRICTS } from '@/lib/districts';

export type Opt = { code: string; label: string };

export const CATEGORIES: Opt[] = [
  { code: 'bakery', label: '베이커리' },
  { code: 'cafe', label: '카페' },
  { code: 'restaurant', label: '식당' },
  { code: 'bar', label: '바' },
  { code: 'bookstore', label: '서점' },
  { code: 'flower', label: '꽃집' },
  { code: 'pottery', label: '공방' },
  { code: 'gallery', label: '갤러리' },
  { code: 'fitness', label: '피트니스' },
  { code: 'vintage', label: '빈티지숍' },
  { code: 'activity', label: '액티비티' },
  { code: 'other', label: '기타' },
];
export const CUSTOMERS: Opt[] = [
  { code: 'teens', label: '10대' },
  { code: '20s', label: '20대' },
  { code: '30s', label: '30대' },
  { code: '40s_plus', label: '40대 이상' },
  { code: 'students', label: '학생' },
  { code: 'office_workers', label: '직장인' },
  { code: 'couples', label: '연인' },
  { code: 'families', label: '가족' },
  { code: 'tourists', label: '관광객' },
];
export const MOODS: Opt[] = [
  { code: 'quiet', label: '조용한' },
  { code: 'warm', label: '따뜻한' },
  { code: 'cozy', label: '아늑한' },
  { code: 'minimal', label: '미니멀' },
  { code: 'trendy', label: '트렌디' },
  { code: 'lively', label: '활기찬' },
  { code: 'premium', label: '고급스러운' },
  { code: 'casual', label: '캐주얼' },
  { code: 'artistic', label: '예술적인' },
];
export const HOT_TIMES: Opt[] = [
  { code: 'weekday_morning', label: '평일 오전' },
  { code: 'weekday_afternoon', label: '평일 오후' },
  { code: 'weekday_evening', label: '평일 저녁' },
  { code: 'weekend_morning', label: '주말 오전' },
  { code: 'weekend_afternoon', label: '주말 오후' },
  { code: 'weekend_evening', label: '주말 저녁' },
];
export const COLLABS: Opt[] = [
  { code: 'joint_product', label: '한정 상품' },
  { code: 'pop_up', label: '팝업' },
  { code: 'joint_event', label: '공동 이벤트' },
  { code: 'mutual_promotion', label: 'SNS 협업' },
  { code: 'other', label: '기타' },
];
export const DAYS: Opt[] = [
  { code: 'mon', label: '월' },
  { code: 'tue', label: '화' },
  { code: 'wed', label: '수' },
  { code: 'thu', label: '목' },
  { code: 'fri', label: '금' },
  { code: 'sat', label: '토' },
  { code: 'sun', label: '일' },
];
export const FLAGS: { key: 'reservationOnly' | 'holidayClosed' | 'biweeklyClosed'; label: string }[] = [
  { key: 'reservationOnly', label: '예약제' },
  { key: 'holidayClosed', label: '공휴일 휴무' },
  { key: 'biweeklyClosed', label: '격주 휴무' },
];

export const MAX = { customers: 2, moods: 3, hotTimes: 2, text: 50 };

export type ProfileDraft = {
  category: string; // '' = 선택 안 함
  customCategory: string;
  customers: string[];
  moods: string[];
  hotTimes: string[];
  district: string;
  collabs: string[];
  days: string[];
  opening: string; // TimeSelect 값 ('9:30'), 비어 있으면 ''
  closing: string;
  reservationOnly: boolean;
  holidayClosed: boolean;
  biweeklyClosed: boolean;
};

export const EMPTY_PROFILE: ProfileDraft = {
  category: '',
  customCategory: '',
  customers: [],
  moods: [],
  hotTimes: [],
  district: '',
  collabs: [],
  days: [],
  opening: '',
  closing: '',
  reservationOnly: false,
  holidayClosed: false,
  biweeklyClosed: false,
};

const labelOf = (opts: Opt[], code: string) => opts.find((o) => o.code === code)?.label ?? '';
export const codeOf = (opts: Opt[], label: string) => opts.find((o) => o.label === label)?.code ?? label;
export const labelsOf = (opts: Opt[]) => opts.map((o) => o.label);
export const selectedLabels = (opts: Opt[], codes: string[]) => codes.map((c) => labelOf(opts, c));

export const categoryLabel = (p: ProfileDraft) =>
  p.category === 'other' && p.customCategory ? p.customCategory : labelOf(CATEGORIES, p.category);

/** 목록에 값을 넣거나 빼요. 최대 개수에 걸려 못 넣으면 null */
export function toggleMax(list: string[], code: string, max?: number): string[] | null {
  if (list.includes(code)) return list.filter((c) => c !== code);
  if (max !== undefined && list.length >= max) return null;
  return [...list, code];
}

export const isDistrict = (d: string) => SEOUL_DISTRICTS.includes(d);

/** 공백을 무시하고 찾아요. 검색어로 시작하는 이름이 먼저, 최대 8개 */
export function searchDistricts(q: string): string[] {
  const k = q.replace(/\s/g, '');
  if (!k) return [];
  const hits = SEOUL_DISTRICTS.filter((d) => d.includes(k));
  return [...hits.filter((d) => d.startsWith(k)), ...hits.filter((d) => !d.startsWith(k))].slice(0, 8);
}

/** '9:30' <-> '09:30:00' */
const toDbTime = (t: string) => (t ? `${t.padStart(5, '0')}:00` : null);
const fromDbTime = (t: string | null) => (t ? t.slice(0, 5).replace(/^0(?=\d:)/, '') : '');

export function missingFields(p: ProfileDraft, storeName: string): string[] {
  const m: string[] = [];
  if (!storeName.trim()) m.push('가게 이름');
  if (!p.category) m.push('업종');
  if (!p.customers.length) m.push('주요 고객층');
  if (!isDistrict(p.district)) m.push('동네');
  if (!p.moods.length) m.push('가게 분위기');
  if (!p.hotTimes.length) m.push('붐비는 시간대');
  return m;
}

const COLUMNS =
  'business_name,category,custom_category,target_customers,mood_tags,hot_times,district,wanted_collaboration_types,' +
  'operating_days,opening_time,closing_time,reservation_only,holiday_closed,biweekly_closed,instagram_url';

type Row = {
  business_name: string | null;
  category: string | null;
  custom_category: string | null;
  target_customers: string[] | null;
  mood_tags: string[] | null;
  hot_times: string[] | null;
  district: string | null;
  wanted_collaboration_types: string[] | null;
  operating_days: string[] | null;
  opening_time: string | null;
  closing_time: string | null;
  reservation_only: boolean | null;
  holiday_closed: boolean | null;
  biweekly_closed: boolean | null;
  instagram_url: string | null;
};

/** 실패하면 null */
export async function loadProfile(id: number) {
  const { data, error } = await supabase.from('business_profiles').select(COLUMNS).eq('id', id).maybeSingle();
  if (error || !data) return null;
  const r = data as unknown as Row;
  const profile: ProfileDraft = {
    category: r.category ?? '',
    customCategory: r.custom_category ?? '',
    customers: r.target_customers ?? [],
    moods: r.mood_tags ?? [],
    hotTimes: r.hot_times ?? [],
    district: r.district ?? '',
    collabs: r.wanted_collaboration_types ?? [],
    days: r.operating_days ?? [],
    opening: fromDbTime(r.opening_time),
    closing: fromDbTime(r.closing_time),
    reservationOnly: !!r.reservation_only,
    holidayClosed: !!r.holiday_closed,
    biweeklyClosed: !!r.biweekly_closed,
  };
  return { profile, storeName: r.business_name ?? '', instagram: r.instagram_url ?? '' };
}

const withScheme = (u: string) => (/^[a-z][a-z0-9+.-]*:\/\//i.test(u) ? u : `https://${u}`);

/** 한 번 update하고 바뀐 행이 1개일 때만 성공 */
export async function saveProfile(id: number, p: ProfileDraft, storeName: string, instagram: string) {
  const insta = instagram.trim();
  const { data, error } = await supabase
    .from('business_profiles')
    .update({
      business_name: storeName.trim(),
      category: p.category,
      custom_category: p.category === 'other' && p.customCategory ? p.customCategory : null,
      target_customers: p.customers,
      mood_tags: p.moods,
      hot_times: p.hotTimes,
      district: p.district.trim(),
      wanted_collaboration_types: p.collabs,
      operating_days: p.days,
      opening_time: toDbTime(p.opening),
      closing_time: toDbTime(p.closing),
      reservation_only: p.reservationOnly,
      holiday_closed: p.holidayClosed,
      biweekly_closed: p.biweeklyClosed,
      instagram_url: insta ? withScheme(insta) : null,
    })
    .eq('id', id)
    .select('id');
  return !error && !!data && data.length === 1;
}

/** 화면이 열릴 때(auto) 내 가게 프로필을 읽어 앱 상태에 채워요. 반환값은 다시 읽기(retry)예요. */
export function useProfileLoad(auto = true) {
  const { update } = useApp();
  const { myBusiness } = useDemoFlow();
  const id = myBusiness?.id;
  const run = useCallback(async () => {
    if (id === undefined) return;
    update({ profileLoad: 'loading' });
    const r = await loadProfile(id);
    if (!r) return update({ profileLoad: 'error' });
    update((s) => ({
      profileLoad: 'ok',
      profile: r.profile,
      cat: categoryLabel(r.profile),
      form: { ...s.form, storeName: r.storeName, insta: r.instagram },
    }));
  }, [id, update]);
  useEffect(() => {
    if (auto) void run();
  }, [auto, run]);
  return run;
}

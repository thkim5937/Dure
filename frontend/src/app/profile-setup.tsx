// 03 프로필 설정 1 (21 내 가게 > 프로필 수정에서도 같은 화면을 써요)
import { useState } from 'react';
import { Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { useApp } from '@/state/AppContext';
import { AddChip, Button, Chip, ChipGroup, CtaBar, Field, FormField, Progress, Screen, TimeSelect, Txt } from '@/components/ui';
import {
  CATEGORIES,
  CUSTOMERS,
  DAYS,
  FLAGS,
  MAX,
  categoryLabel,
  codeOf,
  isDistrict,
  labelsOf,
  searchDistricts,
  selectedLabels,
  toggleMax,
  useProfileLoad,
  type ProfileDraft,
} from '@/lib/profile';

export default function ProfileSetup() {
  const { state, update, toast } = useApp();
  const { profile, profileLoad } = state;
  const retry = useProfileLoad();
  const [q, setQ] = useState<string | null>(null); // 동네 입력 중인 글자 (null이면 저장된 값을 보여줘요)
  const set = (patch: Partial<ProfileDraft>) => update((s) => ({ profile: { ...s.profile, ...patch } }));

  const pickCategory = (category: string, customCategory = '') => {
    set({ category, customCategory });
    update({ cat: categoryLabel({ ...profile, category, customCategory }) });
  };

  const toggleCustomer = (label: string) => {
    const next = toggleMax(profile.customers, codeOf(CUSTOMERS, label), MAX.customers);
    if (next) set({ customers: next });
    else toast(`주요 고객층은 최대 ${MAX.customers}개까지 고를 수 있어요`);
  };

  const next = () => {
    const m: string[] = [];
    if (!state.form.storeName.trim()) m.push('가게 이름');
    if (!profile.category) m.push('업종');
    if (!profile.customers.length) m.push('주요 고객층');
    if (!isDistrict(profile.district)) m.push('동네');
    if (m.length) return toast(`${m.join(', ')}을(를) 입력해 주세요`);
    router.push('/profile-setup-2');
  };

  if (profileLoad !== 'ok') {
    return (
      <Screen title="가게 프로필 설정">
        {profileLoad === 'error' ? (
          <View className="gap-3">
            <Txt>프로필을 불러오지 못했어요.</Txt>
            <Button label="다시 불러오기" onPress={retry} />
          </View>
        ) : (
          <Txt tone="sub">프로필을 불러오는 중이에요</Txt>
        )}
      </Screen>
    );
  }

  const text = q ?? profile.district;
  const picked = isDistrict(profile.district);
  const matches = q !== null && !picked ? searchDistricts(text) : [];
  const custom = profile.category === 'other' ? profile.customCategory : '';
  return (
    <Screen title="가게 프로필 설정" footer={<CtaBar primary={{ label: '다음', onPress: next }} />}>
      {!state.editingProfile && <Progress step={3} total={4} />}
      <FormField name="storeName" label="가게 이름" placeholder="예: 성수 봄빵 베이커리" />

      <View className="gap-2">
        <Txt v="bold">업종</Txt>
        <View className="flex-row flex-wrap gap-2">
          {CATEGORIES.map((c) => (
            <Chip
              key={c.code}
              label={c.label}
              on={profile.category === c.code && !(c.code === 'other' && custom)}
              onPress={() => pickCategory(c.code)}
            />
          ))}
          {custom !== '' && <Chip label={custom} on onPress={() => pickCategory('other', custom)} />}
          {/* '+'로 목록에 없는 업종을 직접 추가해요. 업종은 기타로, 이름은 따로 저장돼요. */}
          <AddChip label="업종 직접 추가" onAdd={(v) => pickCategory('other', v.slice(0, MAX.text))} />
        </View>
      </View>

      <View className="gap-2">
        <Txt v="bold">주요 고객층 (최대 {MAX.customers}개)</Txt>
        <ChipGroup
          options={labelsOf(CUSTOMERS)}
          value={selectedLabels(CUSTOMERS, profile.customers)}
          onChange={toggleCustomer}
        />
      </View>

      <View className="gap-2">
        <Field
          label="동네"
          placeholder="예: 성수동"
          value={text}
          onChangeText={(v) => {
            setQ(v.slice(0, MAX.text));
            set({ district: '' });
          }}
        />
        {matches.map((d) => (
          <Pressable
            key={d}
            accessibilityRole="button"
            onPress={() => {
              setQ(d);
              set({ district: d });
            }}
            className="py-2"
          >
            <Txt>{d}</Txt>
          </Pressable>
        ))}
        {q !== null && !picked && text.trim() !== '' && matches.length === 0 && (
          <Txt tone="sub">검색 결과가 없어요 (서울의 동 이름만 고를 수 있어요)</Txt>
        )}
      </View>

      <View className="gap-2">
        <Txt v="bold">영업 시간대</Txt>
        <ChipGroup
          fill
          options={labelsOf(DAYS)}
          value={selectedLabels(DAYS, profile.days)}
          onChange={(d) => set({ days: toggleMax(profile.days, codeOf(DAYS, d)) ?? profile.days })}
        />
        <ChipGroup
          options={FLAGS.map((f) => f.label)}
          value={FLAGS.filter((f) => profile[f.key]).map((f) => f.label)}
          onChange={(l) => {
            const f = FLAGS.find((x) => x.label === l);
            if (f) set({ [f.key]: !profile[f.key] });
          }}
        />
      </View>
      <View className="flex-row gap-4">
        <TimeSelect label="시작 시간" value={profile.opening} onChange={(v) => set({ opening: v })} />
        <TimeSelect label="종료 시간" value={profile.closing} onChange={(v) => set({ closing: v })} />
      </View>
    </Screen>
  );
}

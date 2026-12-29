// 04 프로필 설정 2 (여기서 한 번에 저장해요)
import { useState } from 'react';
import { Alert, Image, Pressable, View } from 'react-native';
import { router } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';
import { Button, ChipGroup, CtaBar, FormField, Placeholder, Progress, Screen, Txt } from '@/components/ui';
import { C } from '@/lib/colors';
import { MAX_PHOTOS, useStorePhotos, type Photo } from '@/lib/photos';
import { resetTo } from '@/lib/nav';
import {
  COLLABS,
  HOT_TIMES,
  MAX,
  MOODS,
  categoryLabel,
  codeOf,
  labelsOf,
  missingFields,
  saveProfile,
  selectedLabels,
  toggleMax,
  useProfileLoad,
  type ProfileDraft,
} from '@/lib/profile';

export default function ProfileSetup2() {
  const { state, update, toast } = useApp();
  const { myBusiness, reloadMyBusiness } = useDemoFlow();
  const { profile, profileLoad } = state;
  const retry = useProfileLoad(false); // 1번 화면에서 이미 읽었어요. 여기서 다시 읽으면 고친 값이 지워져요
  const [saving, setSaving] = useState(false);
  const [open, setOpen] = useState(false);
  const store = useStorePhotos();
  const editing = state.editingProfile;
  const set = (patch: Partial<ProfileDraft>) => update((s) => ({ profile: { ...s.profile, ...patch } }));

  const pick = (key: 'moods' | 'hotTimes', opts: typeof MOODS, label: string, max: number, name: string) => {
    const next = toggleMax(profile[key], codeOf(opts, label), max);
    if (next) set({ [key]: next });
    else toast(`${name}은(는) 최대 ${max}개까지 고를 수 있어요`);
  };

  const confirmDelete = (photo: Photo, n: number) =>
    Alert.alert(`사진 ${n}을(를) 지울까요?`, '지우면 바로 삭제돼요', [
      { text: '취소', style: 'cancel' },
      { text: '지우기', style: 'destructive', onPress: () => void store.remove(photo) },
    ]);

  const save = async () => {
    if (saving || !myBusiness) return;
    const m = missingFields(profile, state.form.storeName);
    if (m.length) return toast(`${m.join(', ')}을(를) 입력해 주세요`);
    setSaving(true);
    const ok = await saveProfile(myBusiness.id, profile, state.form.storeName, state.form.insta);
    if (!ok) {
      setSaving(false);
      return toast('프로필을 저장하지 못했어요. 다시 시도해 주세요');
    }
    update({ cat: categoryLabel(profile), editingProfile: false });
    await reloadMyBusiness();
    setSaving(false);
    toast('프로필을 저장했어요');
    if (editing) router.dismiss(2);
    else resetTo('/home');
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

  return (
    <Screen
      title="가게 프로필 설정"
      footer={
        <CtaBar
          primary={{ label: editing ? '저장하기' : '프로필 완료하고 시작하기', onPress: save, disabled: saving }}
        />
      }
    >
      {!editing && <Progress step={4} total={4} />}
      <View className="gap-2">
        <Txt v="bold">가게 분위기 (최대 {MAX.moods}개)</Txt>
        <ChipGroup
          options={labelsOf(MOODS)}
          value={selectedLabels(MOODS, profile.moods)}
          onChange={(l) => pick('moods', MOODS, l, MAX.moods, '가게 분위기')}
        />
      </View>

      <View className="gap-2">
        <Txt v="bold">붐비는 시간대 (최대 {MAX.hotTimes}개)</Txt>
        <ChipGroup
          options={labelsOf(HOT_TIMES)}
          value={selectedLabels(HOT_TIMES, profile.hotTimes)}
          onChange={(l) => pick('hotTimes', HOT_TIMES, l, MAX.hotTimes, '붐비는 시간대')}
        />
      </View>

      <View className="gap-2">
        <Txt v="bold">원하는 협업 형태 (선택)</Txt>
        <Pressable
          onPress={() => setOpen(!open)}
          accessibilityRole="button"
          accessibilityLabel="원하는 협업 형태"
          className="h-12 flex-row items-center justify-between rounded-lg border border-outline bg-white px-3"
        >
          <Txt tone={profile.collabs.length ? 'ink' : 'sub'}>
            {profile.collabs.length ? selectedLabels(COLLABS, profile.collabs).join(', ') : '선택해 주세요'}
          </Txt>
          <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={20} color={C.ink} />
        </Pressable>
        {open &&
          COLLABS.map((o) => {
            const on = profile.collabs.includes(o.code);
            return (
              <Pressable
                key={o.code}
                onPress={() => set({ collabs: toggleMax(profile.collabs, o.code) ?? profile.collabs })}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: on }}
                className="h-11 flex-row items-center justify-between px-3"
              >
                <Txt v={on ? 'bold' : 'body'}>{o.label}</Txt>
                {on && <Ionicons name="checkmark" size={20} color={C.ink} />}
              </Pressable>
            );
          })}
      </View>

      <View className="gap-2">
        <Txt v="bold">가게 사진 (1장에서 3장)</Txt>
        {store.load === 'loading' && <Txt tone="sub">사진을 불러오는 중이에요</Txt>}
        {store.load === 'error' && (
          <View className="gap-3">
            <Txt>사진을 불러오지 못했어요.</Txt>
            <Button label="다시 불러오기" onPress={store.reload} />
          </View>
        )}
        {store.load === 'ok' && (
          <View className="flex-row gap-2.5">
            {store.photos.map((p, i) => (
              <Pressable
                key={p.id}
                onPress={() => confirmDelete(p, i + 1)}
                disabled={store.busy !== null}
                accessibilityRole="button"
                accessibilityLabel={`사진 ${i + 1} 삭제`}
              >
                <Image source={{ uri: p.image_url }} style={{ width: 88, height: 88, borderRadius: 8 }} />
              </Pressable>
            ))}
            {store.photos.length < MAX_PHOTOS && (
              <Placeholder
                label={store.busy === 'add' ? '올리는 중...' : '+ 추가'}
                width={88}
                height={88}
                accessibilityLabel="사진 추가"
                onPress={store.busy === null ? store.add : undefined}
              />
            )}
          </View>
        )}
        <Txt tone="sub">사진은 고르거나 지우면 바로 저장돼요</Txt>
      </View>

      <FormField name="insta" label="인스타그램 링크 (선택)" placeholder="instagram.com/내가게" keyboardType="url" />
    </Screen>
  );
}

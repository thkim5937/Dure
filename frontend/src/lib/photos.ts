// 가게 사진(business_photos 표 + business-photos 저장소). 사진은 한 번에 한 장씩, 최대 3장이에요.
import { useCallback, useEffect, useRef, useState } from 'react';
import * as ImagePicker from 'expo-image-picker';
import { supabase } from '@/lib/supabase';
import { useApp } from '@/state/AppContext';
import { useDemoFlow } from '@/state/demoFlow';

export const MAX_PHOTOS = 3;
const BUCKET = 'business-photos';
const MAX_BYTES = 5 * 1024 * 1024;

export type Photo = { id: number; image_url: string; display_order: number };
type Result = 'ok' | 'cancel' | 'too_large' | 'fail';

const COLS = 'id, image_url, display_order';

async function loadPhotos(businessId: number): Promise<Photo[] | null> {
  const { data, error } = await supabase
    .from('business_photos')
    .select(COLS)
    .eq('business_id', businessId)
    .order('display_order', { ascending: true })
    .order('id', { ascending: true });
  return error || !data ? null : (data as Photo[]);
}

/** base64 -> JPEG 바이트 (ArrayBuffer) */
function decode(b64: string): ArrayBuffer {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer as ArrayBuffer;
}

/** 내 폴더 안의 저장소 경로만 돌려줘요. 아니면 null */
function ownPath(url: string, businessId: number): string | null {
  const prefix = `/${BUCKET}/${businessId}/`;
  const i = url.indexOf(prefix);
  if (i < 0) return null;
  const rest = url.slice(i + prefix.length).split(/[?#]/)[0];
  if (!rest || rest.includes('/') || rest.includes('..')) return null;
  return `${businessId}/${decodeURIComponent(rest)}`;
}

async function addPhoto(businessId: number, current: Photo[]): Promise<{ result: Result; photo?: Photo }> {
  const picked = await ImagePicker.launchImageLibraryAsync({
    mediaTypes: ['images'],
    allowsEditing: false,
    allowsMultipleSelection: false,
    quality: 0.6,
    base64: true,
    preferredAssetRepresentationMode: ImagePicker.UIImagePickerPreferredAssetRepresentationMode.Compatible,
  });
  if (picked.canceled) return { result: 'cancel' };
  const b64 = picked.assets[0]?.base64;
  if (!b64) return { result: 'fail' };

  const bytes = decode(b64);
  if (bytes.byteLength > MAX_BYTES) return { result: 'too_large' };

  const used = new Set(current.map((p) => p.display_order));
  const order = [1, 2, 3].find((n) => !used.has(n));
  if (order === undefined) return { result: 'fail' };

  const path = `${businessId}/${Date.now()}-${Math.random().toString(36).slice(2, 10)}.jpg`;
  const up = await supabase.storage.from(BUCKET).upload(path, bytes, { contentType: 'image/jpeg', upsert: false });
  if (up.error) return { result: 'fail' };

  const url = supabase.storage.from(BUCKET).getPublicUrl(path).data.publicUrl;
  const { data, error } = await supabase
    .from('business_photos')
    .insert({ business_id: businessId, image_url: url, display_order: order })
    .select(COLS);
  if (error || !data || data.length !== 1) {
    await supabase.storage.from(BUCKET).remove([path]);
    return { result: 'fail' };
  }
  return { result: 'ok', photo: data[0] as Photo };
}

async function removePhoto(businessId: number, photo: Photo): Promise<boolean> {
  const { data, error } = await supabase
    .from('business_photos')
    .delete()
    .eq('id', photo.id)
    .eq('business_id', businessId)
    .select('id');
  if (error || !data || data.length !== 1) return false;
  // 행은 이미 지워졌어요. 파일 지우기가 실패해도 사용자에게는 삭제된 것으로 보여요.
  const path = ownPath(photo.image_url, businessId);
  if (path) await supabase.storage.from(BUCKET).remove([path]);
  return true;
}

/** 내 가게 사진 목록과 추가·삭제. 동작 하나가 끝나기 전에는 다른 동작을 받지 않아요. */
export function useStorePhotos() {
  const { toast } = useApp();
  const { myBusiness } = useDemoFlow();
  const id = myBusiness?.id;
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [load, setLoad] = useState<'loading' | 'ok' | 'error'>('loading');
  const [busy, setBusy] = useState<'add' | 'delete' | null>(null);
  const lock = useRef(false);

  const [tries, setTries] = useState(0);

  useEffect(() => {
    if (id === undefined) return;
    let stale = false;
    void loadPhotos(id).then((list) => {
      if (stale) return;
      if (list) setPhotos(list);
      setLoad(list ? 'ok' : 'error');
    });
    return () => {
      stale = true;
    };
  }, [id, tries]);

  const reload = useCallback(() => {
    setLoad('loading');
    setTries((t) => t + 1);
  }, []);

  const run = async (kind: 'add' | 'delete', job: () => Promise<void>) => {
    if (lock.current || id === undefined) return;
    lock.current = true;
    setBusy(kind);
    try {
      await job();
    } finally {
      lock.current = false;
      setBusy(null);
    }
  };

  const add = () =>
    run('add', async () => {
      if (id === undefined || photos.length >= MAX_PHOTOS) return;
      let r: Awaited<ReturnType<typeof addPhoto>>;
      try {
        r = await addPhoto(id, photos);
      } catch {
        r = { result: 'fail' };
      }
      if (r.result === 'ok' && r.photo) {
        const added = r.photo;
        setPhotos((p) => [...p, added].sort((a, b) => a.display_order - b.display_order || a.id - b.id));
      } else if (r.result === 'too_large') toast('사진 용량이 너무 커요. 5MB 이하 사진을 골라 주세요');
      else if (r.result === 'fail') toast('사진을 올리지 못했어요. 다시 시도해 주세요');
    });

  const remove = (photo: Photo) =>
    run('delete', async () => {
      if (id === undefined) return;
      let ok = false;
      try {
        ok = await removePhoto(id, photo);
      } catch {
        ok = false;
      }
      if (ok) setPhotos((p) => p.filter((x) => x.id !== photo.id));
      else toast('사진을 지우지 못했어요. 다시 시도해 주세요');
    });

  return { photos, load, busy, reload, add, remove };
}

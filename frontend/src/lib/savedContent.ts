// 서버에 저장된 AI 아이디어와 게시물을 읽어요. 읽기 실패는 throw, 저장된 행이 없으면 null (RLS: 참여자만 읽어요).
import { supabase } from '@/lib/supabase';
import type { GeneratedContent, Ideas } from '@/lib/endpoints';

const DISCLOSURE = 'AI가 생성한 내용입니다'; // 서버의 고정 문구예요

/** 같은 created_at으로 함께 저장된 아이디어 묶음 중 선택된 행이 있는 묶음, 없으면 가장 새 묶음 */
export async function loadSavedIdeas(requestId: number): Promise<{ data: Ideas; selectedId: number | null } | null> {
  const { data, error } = await supabase
    .from('collab_contents')
    .select('id,title,idea_text,is_selected,created_at')
    .eq('collab_request_id', requestId)
    .eq('content_type', 'collab_idea')
    .order('created_at', { ascending: true })
    .order('id', { ascending: true });
  if (error) throw error;
  if (!data?.length) return null;

  const batches = new Map<string, typeof data>();
  for (const r of data) batches.set(r.created_at, [...(batches.get(r.created_at) ?? []), r]);
  const all = [...batches.values()];
  const rows = all.findLast((b) => b.some((r) => r.is_selected)) ?? all[all.length - 1];

  return {
    data: {
      ai_generated: true,
      disclosure: DISCLOSURE,
      ideas: rows.map((r) => {
        const text = (r.idea_text ?? '') as string;
        const cut = text.lastIndexOf('\n');
        return {
          idea_id: r.id,
          title: r.title,
          description: cut < 0 ? text : text.slice(0, cut),
          expected_effect: cut < 0 ? '' : text.slice(cut + 1),
        };
      }),
    },
    selectedId: rows.find((r) => r.is_selected)?.id ?? null,
  };
}

/** 가장 새 인스타그램 게시물 */
export async function loadSavedPost(requestId: number): Promise<GeneratedContent | null> {
  const { data, error } = await supabase
    .from('collab_contents')
    .select('id,title,marketing_copy,hashtags')
    .eq('collab_request_id', requestId)
    .eq('content_type', 'instagram')
    .eq('asset_format', 'post')
    .order('created_at', { ascending: false })
    .order('id', { ascending: false })
    .limit(1)
    .maybeSingle();
  if (error) throw error;
  if (!data) return null;
  return {
    ai_generated: true,
    disclosure: DISCLOSURE,
    content_id: data.id,
    format: 'post',
    title: data.title,
    body: data.marketing_copy ?? '',
    hashtags: data.hashtags ?? [],
  };
}

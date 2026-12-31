// 협업 탭이 읽는 서버 데이터. RLS가 참여자만 읽게 막아 둬요 (BR-REQ-28).
import { supabase } from '@/lib/supabase';

export type CollabItem = {
  requestId: number;
  partnerId: number;
  partnerName: string;
  partnerCategory: string;
  message: string;
  collaborationTypes: string[];
  projectTitle: string;
  ideaTitle: string;
  ideaId: number | null; // 선택된 아이디어 행 id
  stage: string; // collab_projects.stage (프로젝트가 없으면 빈 문자열)
  createdAt: string;
  respondedAt: string;
};

export type Collabs = {
  received: CollabItem[];
  sent: CollabItem[];
  matches: CollabItem[];
  doing: CollabItem[];
  past: CollabItem[];
};

const byNewest = (key: 'createdAt' | 'respondedAt') => (a: CollabItem, b: CollabItem) =>
  b[key].localeCompare(a[key]);

export async function loadCollabs(businessId: number): Promise<Collabs> {
  const reqs = await supabase
    .from('collab_requests')
    .select('id,sender_business_id,receiver_business_id,status,message,collaboration_types,created_at,responded_at')
    .in('status', ['pending', 'accepted'])
    .or(`sender_business_id.eq.${businessId},receiver_business_id.eq.${businessId}`);
  if (reqs.error) throw reqs.error;
  const rows = reqs.data ?? [];
  const out: Collabs = { received: [], sent: [], matches: [], doing: [], past: [] };
  if (!rows.length) return out;

  const partnerOf = (r: (typeof rows)[number]): number =>
    r.sender_business_id === businessId ? r.receiver_business_id : r.sender_business_id;
  const acceptedIds = rows.filter((r) => r.status === 'accepted').map((r) => r.id);

  const [partners, projects, ideas] = await Promise.all([
    supabase
      .from('business_profiles')
      .select('id,business_name,category')
      .in('id', [...new Set(rows.map(partnerOf))]),
    acceptedIds.length
      ? supabase.from('collab_projects').select('request_id,status,stage,project_title').in('request_id', acceptedIds)
      : { data: [], error: null },
    acceptedIds.length
      ? supabase
          .from('collab_contents')
          .select('id,collab_request_id,title')
          .in('collab_request_id', acceptedIds)
          .eq('content_type', 'collab_idea')
          .eq('is_selected', true)
      : { data: [], error: null },
  ]);
  if (partners.error) throw partners.error;
  if (projects.error) throw projects.error;
  if (ideas.error) throw ideas.error;

  const partnerById = new Map((partners.data ?? []).map((p) => [p.id, p]));
  const projectByReq = new Map((projects.data ?? []).map((p) => [p.request_id, p]));
  const ideaByReq = new Map((ideas.data ?? []).map((i) => [i.collab_request_id, i]));

  for (const r of rows) {
    const p = partnerById.get(partnerOf(r));
    const project = projectByReq.get(r.id);
    const item: CollabItem = {
      requestId: r.id,
      partnerId: partnerOf(r),
      partnerName: p?.business_name ?? '이름 없는 가게',
      partnerCategory: p?.category ?? '',
      message: r.message ?? '',
      collaborationTypes: r.collaboration_types ?? [],
      projectTitle: project?.project_title ?? '',
      ideaTitle: (ideaByReq.get(r.id)?.title as string | undefined) ?? '',
      ideaId: (ideaByReq.get(r.id)?.id as number | undefined) ?? null,
      stage: project?.stage ?? '',
      createdAt: r.created_at,
      respondedAt: r.responded_at ?? r.created_at,
    };
    if (r.status === 'pending') {
      (r.receiver_business_id === businessId ? out.received : out.sent).push(item);
    } else if (project?.status === 'completed') {
      out.past.push(item);
    } else if (project?.status === 'in_progress') {
      (project.stage === 'planning' ? out.matches : out.doing).push(item);
    } // 취소된 프로젝트와 프로젝트 없는 수락 요청은 건너뛰어요
  }
  out.received.sort(byNewest('createdAt'));
  out.sent.sort(byNewest('createdAt'));
  for (const k of ['matches', 'doing', 'past'] as const) out[k].sort(byNewest('respondedAt'));
  return out;
}

// 데모 9개 오퍼레이션 + /health. 경로·본문·응답 타입은 api/openapi.yaml v0.3.0 그대로예요. 계약에 없는 오퍼레이션은 넣지 않아요.
import { apiRequest } from '@/lib/api';

export type CollaborationType = 'mutual_promotion' | 'joint_product' | 'pop_up' | 'joint_event' | 'other';

// AIGeneratedMeta: AI 응답에는 항상 붙어요. 화면에서 disclosure를 보여줘야 해요.
export type AiMeta = { ai_generated: boolean; disclosure: string };

export type RecommendationItem = {
  rank: number; // 1..3, score는 없어요
  business_id: number;
  business_name: string;
  category: string;
  district: string | null;
  photo_url: string | null;
  reason_codes: string[];
  has_open_post: boolean;
  past_collaboration: boolean;
  match_id: number;
  is_example?: boolean; // 서버가 오래됐으면 없을 수 있어요. 없으면 false
};

export type RecommendationSnapshot = {
  snapshot_id: string; // E-11에서 아직 목록이 없으면 ""
  created_at: string;
  empty_reason: 'no_list_yet' | 'profile_incomplete' | 'no_eligible_candidates' | null;
  missing_fields: string[];
  items: RecommendationItem[]; // 최대 3개
};

export type MatchReasons = { reason_codes: string[] };

export type CollabRequestCreate = {
  sender_business_id: number;
  receiver_business_id: number;
  source: 'ai_recommendation' | 'collab_post' | 'profile';
  collaboration_types: CollaborationType[]; // 1개 이상
  preferred_period?: string; // 최대 50자
  message?: string; // 최대 500자
  match_id?: number;
  post_id?: number;
};
export type CollabRequestCreated = { request_id: number; status: 'pending' };

export type CollabRequestAccepted = {
  request_id: number;
  status: 'accepted';
  responded_at: string;
  project_id: number;
};

export type CollabRequestClosed = { request_id: number; status: 'rejected' | 'cancelled'; responded_at: string };

export type RequestMessageCreate = {
  sender_business_id: number;
  receiver_business_id: number;
  collaboration_types: CollaborationType[];
};
export type RequestMessageDraft = AiMeta & { draft: string };

export type Idea = { idea_id: number; title: string; description: string; expected_effect: string };
export type Ideas = AiMeta & { ideas: Idea[] }; // 정확히 3개

export type IdeaSelected = { idea_id: number; is_selected: true; stage: 'idea_ready' };

export type ContentFormat = 'post' | 'story' | 'caption';
export type GeneratedContent = AiMeta & {
  content_id: number;
  format: ContentFormat;
  title: string;
  body: string;
  hashtags: string[];
};

export type ConsentType = 'ai_external_transfer' | 'terms_of_service' | 'privacy_policy' | 'phone_collection';
export type ConsentItem = { type: ConsentType; accepted: boolean; version: string };

// GET /health — {"data": ...} 포장이 없고 인증도 필요 없어요.
export const getHealth = () =>
  apiRequest<{ status: string }>('GET', '/health', { raw: true, auth: false });

export type BusinessApplication = {
  business_number: string; // 숫자 10자리
  representative_name: string;
  business_name: string;
  opening_date?: string; // YYYY-MM-DD
};
export type VerificationStatus = 'pending' | 'verified' | 'rejected';

// post_v1_businesses (E-03) POST /v1/businesses
export const createBusiness = (body: BusinessApplication) =>
  apiRequest<{ business_id: number; verification_status: VerificationStatus }>('POST', '/v1/businesses', { body });

// post_v1_businesses_business_id_verification (E-04) POST /v1/businesses/{id}/verification — 반려된 뒤 다시 신청
export const reapplyVerification = (businessId: number, body: Omit<BusinessApplication, 'business_name'>) =>
  apiRequest<{ verification_status: VerificationStatus }>('POST', `/v1/businesses/${businessId}/verification`, { body });

// post_v1_recommendations (E-10) POST /v1/recommendations?business_id=
export const createRecommendations = (businessId: number) =>
  apiRequest<RecommendationSnapshot>('POST', '/v1/recommendations', { query: { business_id: businessId } });

// get_v1_recommendations (E-11) GET /v1/recommendations?business_id=
export const getLatestRecommendations = (businessId: number) =>
  apiRequest<RecommendationSnapshot>('GET', '/v1/recommendations', { query: { business_id: businessId } });

// get_v1_businesses_id_match_reasons (E-12) GET /v1/businesses/{id}/match-reasons?business_id=
export const getMatchReasons = (counterpartId: number, businessId: number) =>
  apiRequest<MatchReasons>('GET', `/v1/businesses/${counterpartId}/match-reasons`, { query: { business_id: businessId } });

// post_v1_collab_requests (E-13) POST /v1/collab-requests
export const createCollabRequest = (body: CollabRequestCreate) =>
  apiRequest<CollabRequestCreated>('POST', '/v1/collab-requests', { body });

// post_v1_collab_requests_id_accept (E-14) POST /v1/collab-requests/{id}/accept
export const acceptCollabRequest = (requestId: number) =>
  apiRequest<CollabRequestAccepted>('POST', `/v1/collab-requests/${requestId}/accept`);

// post_v1_collab_requests_id_reject (E-15) POST /v1/collab-requests/{id}/reject
export const rejectCollabRequest = (requestId: number) =>
  apiRequest<CollabRequestClosed>('POST', `/v1/collab-requests/${requestId}/reject`);

// post_v1_collab_requests_id_cancel (E-16) POST /v1/collab-requests/{id}/cancel
export const cancelCollabRequest = (requestId: number) =>
  apiRequest<CollabRequestClosed>('POST', `/v1/collab-requests/${requestId}/cancel`);

// post_v1_ai_request_message (E-18) POST /v1/ai/request-message
export const draftRequestMessage = (body: RequestMessageCreate) =>
  apiRequest<RequestMessageDraft>('POST', '/v1/ai/request-message', { body });

// post_v1_collab_requests_id_ideas (E-19) POST /v1/collab-requests/{id}/ideas
export const createIdeas = (requestId: number) =>
  apiRequest<Ideas>('POST', `/v1/collab-requests/${requestId}/ideas`);

// post_v1_collab_requests_id_ideas_idea_id_select (E-21) POST /v1/collab-requests/{id}/ideas/{idea_id}/select
export const selectIdea = (requestId: number, ideaId: number) =>
  apiRequest<IdeaSelected>('POST', `/v1/collab-requests/${requestId}/ideas/${ideaId}/select`);

// post_v1_collab_requests_id_contents (E-22) POST /v1/collab-requests/{id}/contents
export const createContent = (requestId: number, format: ContentFormat = 'post') =>
  apiRequest<GeneratedContent>('POST', `/v1/collab-requests/${requestId}/contents`, { body: { format } });

// post_v1_me_consents (E-23) POST /v1/me/consents — 호출한 뒤에는 supabase.auth.refreshSession()으로 토큰을 갱신해야 해요
export const recordConsents = (consents: ConsentItem[]) =>
  apiRequest<{ consents: (ConsentItem & { recorded_at: string })[] }>('POST', '/v1/me/consents', { body: { consents } });

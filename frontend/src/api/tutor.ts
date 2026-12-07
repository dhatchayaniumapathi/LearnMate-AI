/**
 * Typed AI Study Tutor & Learning Sessions API functions matching:
 * - POST   /api/v1/tutor/ask
 * - POST   /api/v1/tutor/sessions
 * - GET    /api/v1/tutor/sessions
 * - GET    /api/v1/tutor/sessions/{session_id}
 * - PATCH  /api/v1/tutor/sessions/{session_id}
 * - POST   /api/v1/tutor/sessions/{session_id}/messages
 * - DELETE /api/v1/tutor/sessions/{session_id}
 */
import { apiRequest } from '@/api/client';
import type {
  LearningSessionCreateRequest,
  LearningSessionDeleteResponse,
  LearningSessionDetailResponse,
  LearningSessionListResponse,
  LearningSessionMessageCreateRequest,
  LearningSessionTurnResponse,
  LearningSessionUpdateRequest,
  TutorAskRequest,
  TutorAskResponse,
} from '@/types/tutor';
import { buildSessionListQuery } from '@/utils/tutor';

export async function askTutor(
  payload: TutorAskRequest,
  signal?: AbortSignal,
): Promise<TutorAskResponse> {
  return apiRequest<TutorAskResponse>('/tutor/ask', {
    method: 'POST',
    body: payload,
    requiresAuth: true,
    signal,
  });
}

export async function listLearningSessions(
  params?: { limit?: number; offset?: number },
  signal?: AbortSignal,
): Promise<LearningSessionListResponse> {
  const qs = buildSessionListQuery(params?.limit, params?.offset);
  return apiRequest<LearningSessionListResponse>(`/tutor/sessions${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function createLearningSession(
  payload: LearningSessionCreateRequest = {},
  signal?: AbortSignal,
): Promise<LearningSessionDetailResponse> {
  return apiRequest<LearningSessionDetailResponse>('/tutor/sessions', {
    method: 'POST',
    body: payload,
    requiresAuth: true,
    signal,
  });
}

export async function getLearningSession(
  sessionId: string,
  signal?: AbortSignal,
): Promise<LearningSessionDetailResponse> {
  return apiRequest<LearningSessionDetailResponse>(
    `/tutor/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: 'GET',
      requiresAuth: true,
      signal,
    },
  );
}

export async function updateLearningSession(
  sessionId: string,
  payload: LearningSessionUpdateRequest,
  signal?: AbortSignal,
): Promise<LearningSessionDetailResponse> {
  return apiRequest<LearningSessionDetailResponse>(
    `/tutor/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: 'PATCH',
      body: payload,
      requiresAuth: true,
      signal,
    },
  );
}

export async function sendLearningSessionMessage(
  sessionId: string,
  payload: LearningSessionMessageCreateRequest,
  signal?: AbortSignal,
): Promise<LearningSessionTurnResponse> {
  return apiRequest<LearningSessionTurnResponse>(
    `/tutor/sessions/${encodeURIComponent(sessionId)}/messages`,
    {
      method: 'POST',
      body: payload,
      requiresAuth: true,
      signal,
    },
  );
}

export async function deleteLearningSession(
  sessionId: string,
): Promise<LearningSessionDeleteResponse> {
  return apiRequest<LearningSessionDeleteResponse>(
    `/tutor/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: 'DELETE',
      requiresAuth: true,
    },
  );
}

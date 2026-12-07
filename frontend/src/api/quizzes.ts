/**
 * Typed Quizzes & Adaptive Learning API functions matching backend endpoints:
 * - POST   /api/v1/quizzes/generate
 * - GET    /api/v1/quizzes
 * - GET    /api/v1/quizzes/{quiz_id}
 * - POST   /api/v1/quizzes/{quiz_id}/submit
 * - GET    /api/v1/quizzes/{quiz_id}/attempts
 * - GET    /api/v1/quizzes/attempts/{attempt_id}
 * - DELETE /api/v1/quizzes/{quiz_id}
 * - GET    /api/v1/adaptive/weak-topics
 * - GET    /api/v1/adaptive/overview
 * - POST   /api/v1/adaptive/practice-quiz
 */
import { apiRequest } from '@/api/client';
import type {
  AdaptiveOverviewResponse,
  AdaptivePracticeQuizRequest,
  QuizAttemptDetailResponse,
  QuizAttemptListResponse,
  QuizDeleteResponse,
  QuizGenerateRequest,
  QuizListQueryParams,
  QuizListResponse,
  QuizResponse,
  QuizSubmitRequest,
  WeakTopicsResponse,
} from '@/types/quizzes';
import { buildAdaptiveWeakTopicsQuery, buildQuizListQuery } from '@/utils/quizzes';

export async function generateQuiz(
  payload: QuizGenerateRequest,
  signal?: AbortSignal,
): Promise<QuizResponse> {
  return apiRequest<QuizResponse>('/quizzes/generate', {
    method: 'POST',
    body: payload,
    requiresAuth: true,
    signal,
  });
}

export async function listQuizzes(
  params?: QuizListQueryParams,
  signal?: AbortSignal,
): Promise<QuizListResponse> {
  const qs = buildQuizListQuery(params);
  return apiRequest<QuizListResponse>(`/quizzes${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function getQuiz(
  quizId: string,
  signal?: AbortSignal,
): Promise<QuizResponse> {
  return apiRequest<QuizResponse>(`/quizzes/${encodeURIComponent(quizId)}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function submitQuiz(
  quizId: string,
  payload: QuizSubmitRequest,
  signal?: AbortSignal,
): Promise<QuizAttemptDetailResponse> {
  return apiRequest<QuizAttemptDetailResponse>(
    `/quizzes/${encodeURIComponent(quizId)}/submit`,
    {
      method: 'POST',
      body: payload,
      requiresAuth: true,
      signal,
    },
  );
}

export async function listQuizAttempts(
  quizId: string,
  params?: { limit?: number; offset?: number },
  signal?: AbortSignal,
): Promise<QuizAttemptListResponse> {
  const qs = buildQuizListQuery(params);
  return apiRequest<QuizAttemptListResponse>(
    `/quizzes/${encodeURIComponent(quizId)}/attempts${qs}`,
    {
      method: 'GET',
      requiresAuth: true,
      signal,
    },
  );
}

export async function getQuizAttempt(
  attemptId: string,
  signal?: AbortSignal,
): Promise<QuizAttemptDetailResponse> {
  return apiRequest<QuizAttemptDetailResponse>(
    `/quizzes/attempts/${encodeURIComponent(attemptId)}`,
    {
      method: 'GET',
      requiresAuth: true,
      signal,
    },
  );
}

export async function deleteQuiz(quizId: string): Promise<QuizDeleteResponse> {
  return apiRequest<QuizDeleteResponse>(`/quizzes/${encodeURIComponent(quizId)}`, {
    method: 'DELETE',
    requiresAuth: true,
  });
}

export async function fetchWeakTopics(
  params?: {
    document_id?: string | null;
    min_weakness_score?: number;
    limit?: number;
  },
  signal?: AbortSignal,
): Promise<WeakTopicsResponse> {
  const qs = buildAdaptiveWeakTopicsQuery(params);
  return apiRequest<WeakTopicsResponse>(`/adaptive/weak-topics${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function fetchAdaptiveOverview(
  documentId?: string | null,
  signal?: AbortSignal,
): Promise<AdaptiveOverviewResponse> {
  const qs = buildAdaptiveWeakTopicsQuery(
    documentId ? { document_id: documentId } : undefined,
  );
  return apiRequest<AdaptiveOverviewResponse>(`/adaptive/overview${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function generateAdaptivePracticeQuiz(
  payload: AdaptivePracticeQuizRequest,
  signal?: AbortSignal,
): Promise<QuizResponse> {
  return apiRequest<QuizResponse>('/adaptive/practice-quiz', {
    method: 'POST',
    body: payload,
    requiresAuth: true,
    signal,
  });
}

/**
 * Typed Performance Analytics API functions aligned with Phase 6.1 backend endpoints:
 * - GET /api/v1/analytics/overview
 * - GET /api/v1/analytics/trends
 * - GET /api/v1/analytics/topics
 * - GET /api/v1/analytics/documents
 */
import { apiRequest } from '@/api/client';
import type {
  AnalyticsDocumentsResponse,
  AnalyticsOverviewResponse,
  AnalyticsQueryParams,
  AnalyticsTopicsQueryParams,
  AnalyticsTopicsResponse,
  AnalyticsTrendsResponse,
} from '@/types/analytics';
import { buildAnalyticsQueryString } from '@/utils/analytics';

export async function fetchAnalyticsOverview(
  params?: AnalyticsQueryParams,
  signal?: AbortSignal,
): Promise<AnalyticsOverviewResponse> {
  const qs = buildAnalyticsQueryString(params);
  return apiRequest<AnalyticsOverviewResponse>(`/analytics/overview${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function fetchAnalyticsTrends(
  params?: AnalyticsQueryParams,
  signal?: AbortSignal,
): Promise<AnalyticsTrendsResponse> {
  const qs = buildAnalyticsQueryString(params);
  return apiRequest<AnalyticsTrendsResponse>(`/analytics/trends${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function fetchAnalyticsTopics(
  params?: AnalyticsTopicsQueryParams,
  signal?: AbortSignal,
): Promise<AnalyticsTopicsResponse> {
  const qs = buildAnalyticsQueryString(params);
  return apiRequest<AnalyticsTopicsResponse>(`/analytics/topics${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function fetchAnalyticsDocuments(
  signal?: AbortSignal,
): Promise<AnalyticsDocumentsResponse> {
  return apiRequest<AnalyticsDocumentsResponse>('/analytics/documents', {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

import { useCallback, useEffect, useState } from 'react';
import {
  fetchAnalyticsDocuments,
  fetchAnalyticsOverview,
  fetchAnalyticsTopics,
  fetchAnalyticsTrends,
} from '@/api/analytics';
import { ApiError } from '@/api/client';
import type {
  AnalyticsDocumentsResponse,
  AnalyticsOverviewResponse,
  AnalyticsTopicsResponse,
  AnalyticsTrendsResponse,
} from '@/types/analytics';
import { resolveClientTimezone } from '@/utils/analytics';

export type AnalyticsWindowDays = 7 | 30 | 90;

export interface UseAnalyticsOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  initialWindowDays?: AnalyticsWindowDays;
}

export interface UseAnalyticsResult {
  overview: AnalyticsOverviewResponse | null;
  trends: AnalyticsTrendsResponse | null;
  topics: AnalyticsTopicsResponse | null;
  documents: AnalyticsDocumentsResponse | null;
  windowDays: AnalyticsWindowDays;
  documentId: string | null;
  timezoneName: string;
  isLoading: boolean;
  error: string | null;
  setWindowDays: (days: AnalyticsWindowDays) => void;
  setDocumentId: (docId: string | null) => void;
  refresh: () => void;
}

export function useAnalyticsData({
  isAuthenticated,
  isRestoring,
  initialWindowDays = 30,
}: UseAnalyticsOptions): UseAnalyticsResult {
  const [windowDays, setWindowDays] = useState<AnalyticsWindowDays>(initialWindowDays);
  const [documentId, setDocumentId] = useState<string | null>(null);
  const [timezoneName] = useState<string>(() => resolveClientTimezone());
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const [overview, setOverview] = useState<AnalyticsOverviewResponse | null>(null);
  const [trends, setTrends] = useState<AnalyticsTrendsResponse | null>(null);
  const [topics, setTopics] = useState<AnalyticsTopicsResponse | null>(null);
  const [documents, setDocuments] = useState<AnalyticsDocumentsResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (isRestoring) {
      return;
    }

    if (!isAuthenticated) {
      setOverview(null);
      setTrends(null);
      setTopics(null);
      setDocuments(null);
      setError(null);
      setIsLoading(false);
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setError(null);

    const commonParams = {
      window_days: windowDays,
      timezone_name: timezoneName,
      document_id: documentId,
    };

    Promise.all([
      fetchAnalyticsOverview(commonParams, controller.signal),
      fetchAnalyticsTrends(commonParams, controller.signal),
      fetchAnalyticsTopics(
        {
          document_id: documentId,
          limit: 20,
          timezone_name: timezoneName,
        },
        controller.signal,
      ),
      fetchAnalyticsDocuments(controller.signal),
    ])
      .then(([overviewRes, trendsRes, topicsRes, documentsRes]) => {
        if (controller.signal.aborted) return;
        setOverview(overviewRes);
        setTrends(trendsRes);
        setTopics(topicsRes);
        setDocuments(documentsRes);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        if (controller.signal.aborted) return;

        setOverview(null);
        setTrends(null);
        setTopics(null);
        setDocuments(null);

        if (err instanceof ApiError) {
          setError(err.message);
        } else if (err instanceof Error && err.message) {
          setError(err.message);
        } else {
          setError('Unable to load learning analytics.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [isAuthenticated, isRestoring, windowDays, documentId, timezoneName, reloadNonce]);

  return {
    overview,
    trends,
    topics,
    documents,
    windowDays,
    documentId,
    timezoneName,
    isLoading,
    error,
    setWindowDays,
    setDocumentId,
    refresh,
  };
}

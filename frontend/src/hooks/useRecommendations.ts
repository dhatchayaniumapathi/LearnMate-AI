import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  getDailyStudyPlan,
  getNextStepRecommendations,
} from '@/api/recommendations';
import type {
  NextStepRecommendationsResponse,
  StudyPlanResponse,
} from '@/types/recommendations';

export interface UseRecommendationsOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  refreshSignal?: number;
}

export interface UseRecommendationsResult {
  nextSteps: NextStepRecommendationsResponse | null;
  dailyPlan: StudyPlanResponse | null;
  documentId: string | null;
  availableMinutes: number | null;
  isLoading: boolean;
  error: string | null;
  setDocumentId: (docId: string | null) => void;
  setAvailableMinutes: (minutes: number | null) => void;
  refresh: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useRecommendations({
  isAuthenticated,
  isRestoring,
  refreshSignal = 0,
}: UseRecommendationsOptions): UseRecommendationsResult {
  const [nextSteps, setNextSteps] =
    useState<NextStepRecommendationsResponse | null>(null);
  const [dailyPlan, setDailyPlan] = useState<StudyPlanResponse | null>(null);
  const [documentId, setDocumentId] = useState<string | null>(null);
  const [availableMinutes, setAvailableMinutes] = useState<number | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const refresh = useCallback(() => setReloadNonce((n) => n + 1), []);

  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      setNextSteps(null);
      setDailyPlan(null);
      setError(null);
      setIsLoading(false);
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setError(null);

    Promise.all([
      getNextStepRecommendations(
        { document_id: documentId, limit: 15 },
        controller.signal,
      ),
      getDailyStudyPlan(
        {
          available_minutes: availableMinutes,
          document_id: documentId,
        },
        controller.signal,
      ),
    ])
      .then(([stepsRes, planRes]) => {
        if (controller.signal.aborted) return;
        setNextSteps(stepsRes);
        setDailyPlan(planRes);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setNextSteps(null);
        setDailyPlan(null);
        setError(getErrorMessage(err, 'Unable to load learning recommendations.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => controller.abort();
  }, [
    isAuthenticated,
    isRestoring,
    documentId,
    availableMinutes,
    reloadNonce,
    refreshSignal,
  ]);

  return {
    nextSteps,
    dailyPlan,
    documentId,
    availableMinutes,
    isLoading,
    error,
    setDocumentId,
    setAvailableMinutes,
    refresh,
  };
}

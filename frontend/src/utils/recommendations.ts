import type {
  DailyStudyPlanQueryParams,
  NextStepActionType,
  NextStepRecommendationsResponse,
  NextStepsQueryParams,
  RecommendationPriority,
  StudyPlanResponse,
} from '@/types/recommendations';
import type { ApiRequestFn } from '@/utils/flashcards';
import type { LearnMateNavTab } from '@/utils/planner';

export function buildNextStepsQuery(params?: NextStepsQueryParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (typeof params.limit === 'number') {
    const safeLimit = Math.min(30, Math.max(1, Math.trunc(params.limit)));
    search.set('limit', String(safeLimit));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function buildDailyStudyPlanQuery(
  params?: DailyStudyPlanQueryParams,
): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (typeof params.available_minutes === 'number') {
    const safeMinutes = Math.min(720, Math.max(5, Math.trunc(params.available_minutes)));
    search.set('available_minutes', String(safeMinutes));
  }
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function formatRecommendationActionLabel(actionType: NextStepActionType): string {
  const labels: Record<NextStepActionType, string> = {
    complete_existing_quiz: 'Complete Quiz',
    review_existing_flashcards: 'Review Flashcards',
    resume_tutor_session: 'Resume Tutor',
    generate_notes: 'Generate Notes',
    practice_quiz: 'Adaptive Quiz',
    practice_flashcards: 'Adaptive Flashcards',
    tutor_session: 'AI Tutor Session',
    upload_document: 'Upload Document',
  };
  return labels[actionType] || actionType;
}

export function formatPriorityLabel(priority: RecommendationPriority): string {
  return priority.charAt(0).toUpperCase() + priority.slice(1);
}

export function getRecommendationTargetTab(
  actionType: NextStepActionType,
): LearnMateNavTab {
  switch (actionType) {
    case 'complete_existing_quiz':
    case 'practice_quiz':
      return 'quizzes';
    case 'review_existing_flashcards':
    case 'practice_flashcards':
      return 'flashcards';
    case 'generate_notes':
      return 'notes';
    case 'resume_tutor_session':
    case 'tutor_session':
      return 'tutor';
    case 'upload_document':
      return 'documents';
  }
}

export function createRecommendationsApiHandlers(requestFn: ApiRequestFn) {
  return {
    getNextSteps(params?: NextStepsQueryParams, signal?: AbortSignal) {
      const qs = buildNextStepsQuery(params);
      return requestFn<NextStepRecommendationsResponse>(
        `/recommendations/next-steps${qs}`,
        {
          method: 'GET',
          requiresAuth: true,
          signal,
        },
      );
    },

    getDailyStudyPlan(
      params?: DailyStudyPlanQueryParams,
      signal?: AbortSignal,
    ) {
      const qs = buildDailyStudyPlanQuery(params);
      return requestFn<StudyPlanResponse>(`/recommendations/study-plan${qs}`, {
        method: 'GET',
        requiresAuth: true,
        signal,
      });
    },
  };
}

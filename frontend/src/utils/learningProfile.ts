import type {
  LearningProfileCreateRequest,
  LearningProfileDeleteResponse,
  LearningProfileResponse,
  LearningProfileUpdateRequest,
} from '@/types/learningProfile';
import type { ExplanationStyle, LearningDifficulty } from '@/types/tutor';
import type { ApiRequestFn } from '@/utils/flashcards';

export const EXPLANATION_STYLE_OPTIONS: Array<{
  value: ExplanationStyle;
  label: string;
}> = [
  { value: 'simple', label: 'Simple' },
  { value: 'detailed', label: 'Detailed' },
  { value: 'example_first', label: 'Example-First' },
  { value: 'step_by_step', label: 'Step-by-Step' },
];

export const LEARNING_DIFFICULTY_OPTIONS: Array<{
  value: LearningDifficulty;
  label: string;
}> = [
  { value: 'beginner', label: 'Beginner' },
  { value: 'intermediate', label: 'Intermediate' },
  { value: 'advanced', label: 'Advanced' },
];

export function validateLearningProfileInput(input: {
  explanationStyle: ExplanationStyle;
  difficulty: LearningDifficulty;
  dailyStudyGoalMinutes: number;
  learningGoals: string[];
  subjectsOfInterest: string[];
  preferredLanguage: string;
}):
  | { valid: true; payload: LearningProfileCreateRequest }
  | { valid: false; error: string } {
  if (
    !Number.isInteger(input.dailyStudyGoalMinutes) ||
    input.dailyStudyGoalMinutes < 5 ||
    input.dailyStudyGoalMinutes > 720
  ) {
    return {
      valid: false,
      error: 'Daily study goal must be an integer between 5 and 720 minutes.',
    };
  }

  const cleanLanguage = (input.preferredLanguage || '').trim();
  if (cleanLanguage.length < 2 || cleanLanguage.length > 50) {
    return {
      valid: false,
      error: 'Preferred language must be between 2 and 50 characters.',
    };
  }

  if (input.learningGoals.length > 20) {
    return { valid: false, error: 'Learning goals cannot exceed 20 entries.' };
  }
  if (input.subjectsOfInterest.length > 20) {
    return { valid: false, error: 'Subjects of interest cannot exceed 20 entries.' };
  }

  return {
    valid: true,
    payload: {
      preferred_explanation_style: input.explanationStyle,
      preferred_difficulty: input.difficulty,
      daily_study_goal_minutes: input.dailyStudyGoalMinutes,
      learning_goals: input.learningGoals,
      subjects_of_interest: input.subjectsOfInterest,
      preferred_language: cleanLanguage,
    },
  };
}

export function createLearningProfileApiHandlers(requestFn: ApiRequestFn) {
  return {
    getProfile(signal?: AbortSignal) {
      return requestFn<LearningProfileResponse>('/learning-profile', {
        method: 'GET',
        requiresAuth: true,
        signal,
      });
    },

    createProfile(payload: LearningProfileCreateRequest, signal?: AbortSignal) {
      return requestFn<LearningProfileResponse>('/learning-profile', {
        method: 'POST',
        body: payload,
        requiresAuth: true,
        signal,
      });
    },

    updateProfile(payload: LearningProfileUpdateRequest, signal?: AbortSignal) {
      return requestFn<LearningProfileResponse>('/learning-profile', {
        method: 'PUT',
        body: payload,
        requiresAuth: true,
        signal,
      });
    },

    deleteProfile() {
      return requestFn<LearningProfileDeleteResponse>('/learning-profile', {
        method: 'DELETE',
        requiresAuth: true,
      });
    },
  };
}

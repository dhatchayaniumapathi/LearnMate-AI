/**
 * TypeScript interfaces matching backend Next-Step Recommendations & Daily Study Plan schemas:
 * - backend/app/schemas/recommendations.py
 * - backend/app/api/v1/endpoints/recommendations.py
 */
import type { QuizDifficulty } from '@/types/analytics';
import type { ExplanationStyle, LearningDifficulty } from '@/types/tutor';

export type RecommendationPriority = 'high' | 'medium' | 'low';

export type NextStepActionType =
  | 'complete_existing_quiz'
  | 'review_existing_flashcards'
  | 'resume_tutor_session'
  | 'generate_notes'
  | 'practice_quiz'
  | 'practice_flashcards'
  | 'tutor_session'
  | 'upload_document';

export interface NextStepRecommendation {
  priority: RecommendationPriority;
  priority_score: number;
  action_type: NextStepActionType;
  title: string;
  reason: string;
  estimated_minutes: number;
  topic: string | null;
  document_id: string | null;
  source_filename: string | null;
  existing_resource_id: string | null;
  recommended_difficulty: QuizDifficulty | null;
  suggested_explanation_style: ExplanationStyle;
  suggested_language: string;
  target_endpoint: string;
  suggested_payload: Record<string, unknown>;
}

export interface NextStepRecommendationsResponse {
  profile_found: boolean;
  daily_study_goal_minutes: number;
  preferred_difficulty: LearningDifficulty;
  preferred_explanation_style: ExplanationStyle;
  preferred_language: string;
  total_recommendations: number;
  recommendations: NextStepRecommendation[];
}

export interface StudyPlanResponse {
  profile_found: boolean;
  target_minutes: number;
  total_estimated_minutes: number;
  preferred_difficulty: LearningDifficulty;
  preferred_explanation_style: ExplanationStyle;
  preferred_language: string;
  total_steps: number;
  steps: NextStepRecommendation[];
}

export interface NextStepsQueryParams {
  document_id?: string | null;
  limit?: number;
}

export interface DailyStudyPlanQueryParams {
  available_minutes?: number | null;
  document_id?: string | null;
}

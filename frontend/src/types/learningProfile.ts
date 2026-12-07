/**
 * TypeScript interfaces matching backend StudentLearningProfile schemas:
 * - backend/app/schemas/learning_profile.py
 * - backend/app/api/v1/endpoints/learning_profile.py
 */
import type { ExplanationStyle, LearningDifficulty } from '@/types/tutor';

export interface LearningProfileCreateRequest {
  preferred_explanation_style: ExplanationStyle;
  preferred_difficulty: LearningDifficulty;
  daily_study_goal_minutes: number;
  learning_goals: string[];
  subjects_of_interest: string[];
  preferred_language: string;
}

export interface LearningProfileUpdateRequest {
  preferred_explanation_style?: ExplanationStyle;
  preferred_difficulty?: LearningDifficulty;
  daily_study_goal_minutes?: number;
  learning_goals?: string[];
  subjects_of_interest?: string[];
  preferred_language?: string;
}

export interface LearningProfileResponse {
  id: string;
  user_id: string;
  preferred_explanation_style: ExplanationStyle;
  preferred_difficulty: LearningDifficulty;
  daily_study_goal_minutes: number;
  learning_goals: string[];
  subjects_of_interest: string[];
  preferred_language: string;
  created_at: string;
  updated_at: string;
}

export interface LearningProfileDeleteResponse {
  message: string;
  id: string;
}

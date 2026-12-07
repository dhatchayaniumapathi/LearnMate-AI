/**
 * TypeScript interfaces strictly matching backend Quiz & Adaptive Learning schemas:
 * - backend/app/schemas/quiz.py
 * - backend/app/schemas/adaptive.py
 */
import type {
  MasteryLevel,
  QuizDifficulty,
  QuizQuestionType,
} from '@/types/analytics';
import type { ExplanationStyle, LearningDifficulty } from '@/types/tutor';

export type RecommendationActionType =
  | 'practice_quiz'
  | 'practice_flashcards'
  | 'review_notes'
  | 'tutor_session';

export interface QuizGenerateRequest {
  document_id: string;
  question_type: QuizQuestionType;
  difficulty: QuizDifficulty;
  num_questions: number;
  topic?: string | null;
  title?: string | null;
  top_k?: number;
}

export interface QuizQuestionPublicResponse {
  id: string;
  question_text: string;
  options: string[] | null;
  question_order: number;
}

export interface QuizSummaryResponse {
  id: string;
  user_id: string;
  document_id: string;
  source_filename: string | null;
  title: string;
  topic: string | null;
  difficulty: QuizDifficulty;
  question_type: QuizQuestionType;
  question_count: number;
  created_at: string;
}

export interface QuizResponse extends QuizSummaryResponse {
  questions: QuizQuestionPublicResponse[];
}

export interface QuizListResponse {
  quizzes: QuizSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface QuizListQueryParams {
  document_id?: string | null;
  question_type?: QuizQuestionType | null;
  difficulty?: QuizDifficulty | null;
  limit?: number;
  offset?: number;
}

export interface QuizAnswerSubmitItem {
  question_id: string;
  student_answer: string;
}

export interface QuizSubmitRequest {
  answers: QuizAnswerSubmitItem[];
}

export interface QuizAnswerResultResponse {
  id: string;
  question_id: string;
  question_order: number;
  question_text: string;
  options: string[] | null;
  student_answer: string;
  correct_answer: string;
  key_concepts: string[] | null;
  explanation: string;
  is_correct: boolean;
  feedback: string | null;
}

export interface QuizAttemptSummaryResponse {
  id: string;
  quiz_id: string;
  user_id: string;
  score: number;
  total_questions: number;
  percentage: number;
  submitted_at: string;
}

export interface QuizAttemptListResponse {
  attempts: QuizAttemptSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface QuizAttemptDetailResponse extends QuizAttemptSummaryResponse {
  quiz_title: string | null;
  question_type: QuizQuestionType | null;
  difficulty: QuizDifficulty | null;
  answers: QuizAnswerResultResponse[];
}

export interface QuizDeleteResponse {
  message: string;
  id: string;
}

export interface WeakTopicItem {
  topic: string;
  mastery_level: MasteryLevel;
  weakness_score: number;
  recommended_difficulty: QuizDifficulty;
  quiz_attempts_count: number;
  questions_answered: number;
  questions_correct: number;
  quiz_accuracy: number | null;
  flashcards_total: number;
  flashcards_new: number;
  flashcards_learning: number;
  flashcards_repeated_struggle: number;
  flashcards_known: number;
  flashcard_reviews_total: number;
  document_ids: string[];
  source_filenames: string[];
  last_activity_at: string | null;
}

export interface WeakTopicsResponse {
  total_topics_analyzed: number;
  weak_topics: WeakTopicItem[];
}

export interface StudyRecommendation {
  action_type: RecommendationActionType;
  topic: string | null;
  document_id: string | null;
  recommended_difficulty: QuizDifficulty;
  title: string;
  reason: string;
  suggested_explanation_style: ExplanationStyle;
  suggested_language: string;
}

export interface AdaptiveOverviewResponse {
  total_quizzes_taken: number;
  overall_quiz_accuracy: number | null;
  total_flashcards_tracked: number;
  flashcards_known: number;
  flashcards_learning: number;
  total_topics_analyzed: number;
  weak_topics_count: number;
  moderate_topics_count: number;
  strong_topics_count: number;
  profile_found: boolean;
  preferred_difficulty: LearningDifficulty;
  preferred_explanation_style: ExplanationStyle;
  preferred_language: string;
  top_weak_topics: WeakTopicItem[];
  recommendations: StudyRecommendation[];
}

export interface AdaptivePracticeQuizRequest {
  topic?: string | null;
  document_id?: string | null;
  question_type?: QuizQuestionType;
  difficulty?: QuizDifficulty | null;
  num_questions?: number;
}

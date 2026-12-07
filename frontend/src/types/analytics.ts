/**
 * TypeScript interfaces matching backend Phase 6.1 Learning Performance Analytics schemas:
 * - backend/app/schemas/analytics.py
 * - backend/app/schemas/adaptive.py
 * - backend/app/schemas/quiz.py
 */

export type QuizDifficulty = 'easy' | 'medium' | 'hard';
export type QuizQuestionType = 'mcq' | 'true_false' | 'short_answer';
export type MasteryLevel = 'weak' | 'moderate' | 'strong';

export interface QuizCategoryBreakdown {
  category: string;
  attempts_count: number;
  questions_answered: number;
  questions_correct: number;
  accuracy_percentage: number;
}

export interface QuizAnalyticsSummary {
  total_attempts: number;
  attempts_in_window: number;
  questions_answered: number;
  questions_correct: number;
  overall_accuracy: number | null;
  recent_accuracy: number | null;
  accuracy_delta: number | null;
  by_difficulty: QuizCategoryBreakdown[];
  by_question_type: QuizCategoryBreakdown[];
}

export interface EaseDistribution {
  hard: number;
  moderate: number;
  easy: number;
}

export interface FlashcardSM2AnalyticsSummary {
  total_cards: number;
  new_cards: number;
  learning_cards: number;
  known_cards: number;
  known_rate_pct: number;
  due_now: number;
  overdue_now: number;
  average_ease_factor: number | null;
  average_interval_days: number | null;
  ease_distribution: EaseDistribution;
}

export interface TopicMasterySummary {
  total_topics: number;
  weak_count: number;
  moderate_count: number;
  strong_count: number;
}

export interface EngagementAnalyticsSummary {
  current_streak_days: number;
  longest_streak_days: number;
  active_days_in_window: number;
  goal_hit_days_in_window: number;
  tutor_sessions_count: number;
  tutor_questions_count: number;
  insufficient_context_count: number;
  insufficient_context_rate_pct: number | null;
  notes_count: number;
  documents_indexed_count: number;
}

export interface PlannerAnalyticsSummary {
  active_schedule_id: string | null;
  total_schedules: number;
  planned_minutes_in_window: number;
  completed_minutes_in_window: number;
  adherence_percentage: number | null;
  completed_items_in_window: number;
  skipped_items_in_window: number;
  missed_items_count: number;
}

export interface AnalyticsOverviewResponse {
  window_days: number;
  timezone_name: string;
  reference_date: string;
  document_id: string | null;
  profile_found: boolean;
  daily_study_goal_minutes: number;
  quiz_summary: QuizAnalyticsSummary;
  flashcard_sm2_summary: FlashcardSM2AnalyticsSummary;
  topic_summary: TopicMasterySummary;
  engagement_summary: EngagementAnalyticsSummary;
  planner_summary: PlannerAnalyticsSummary;
}

export interface DailyStudyActivityPoint {
  activity_date: string;
  quiz_attempts_count: number;
  avg_quiz_percentage: number | null;
  tutor_questions_count: number;
  cards_last_reviewed_count: number;
  notes_created_count: number;
  planner_completed_minutes: number;
  is_active_day: boolean;
}

export interface QuizScorePoint {
  attempt_id: string;
  quiz_id: string;
  quiz_title: string;
  topic: string | null;
  difficulty: QuizDifficulty;
  question_type: QuizQuestionType;
  score: number;
  total_questions: number;
  percentage: number;
  submitted_at: string;
}

export interface SM2ForecastPoint {
  forecast_date: string;
  due_count: number;
  overdue_carried_count: number;
}

export interface AnalyticsTrendsResponse {
  window_days: number;
  timezone_name: string;
  start_date: string;
  end_date: string;
  document_id: string | null;
  daily_activity: DailyStudyActivityPoint[];
  quiz_score_history: QuizScorePoint[];
  upcoming_sm2_forecast: SM2ForecastPoint[];
}

export interface TopicAnalyticsItem {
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
  mastery_percentage: number;
  due_cards: number;
  overdue_cards: number;
  avg_ease_factor: number | null;
}

export interface AnalyticsTopicsResponse {
  document_id: string | null;
  total_topics: number;
  topics: TopicAnalyticsItem[];
}

export interface DocumentAnalyticsItem {
  document_id: string;
  filename: string;
  file_type: string;
  processing_status: string;
  index_status: string;
  total_chunks: number;
  notes_count: number;
  quizzes_count: number;
  quiz_attempts_count: number;
  avg_quiz_percentage: number | null;
  flashcard_sets_count: number;
  total_flashcards: number;
  known_flashcards: number;
  flashcard_mastery_pct: number | null;
  due_flashcards: number;
  tutor_sessions_count: number;
  last_activity_at: string | null;
}

export interface AnalyticsDocumentsResponse {
  total_documents: number;
  documents: DocumentAnalyticsItem[];
}

export interface AnalyticsQueryParams {
  window_days?: number;
  timezone_name?: string;
  document_id?: string | null;
  reference_date?: string;
}

export interface AnalyticsTopicsQueryParams {
  document_id?: string | null;
  limit?: number;
  timezone_name?: string;
  reference_date?: string;
}

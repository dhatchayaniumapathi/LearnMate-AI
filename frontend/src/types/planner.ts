/**
 * TypeScript interfaces matching backend Dynamic Multi-Day Study Planner schemas:
 * - backend/app/schemas/study_planner.py
 * - backend/app/api/v1/endpoints/study_planner.py
 */
import type { RecommendationPriority } from '@/types/recommendations';

export type StudyScheduleStatus = 'active' | 'archived' | 'completed';
export type StudyScheduleItemStatus = 'pending' | 'completed' | 'skipped' | 'rescheduled';
export type StudyScheduleItemTransition = 'completed' | 'skipped';

export type StudyPlannerActionType =
  | 'sm2_due_review'
  | 'sm2_upcoming_review'
  | 'complete_existing_quiz'
  | 'review_existing_flashcards'
  | 'practice_quiz'
  | 'generate_notes'
  | 'tutor_session'
  | 'resume_tutor_session'
  | 'upload_document';

export type WeekdayKey = 'mon' | 'tue' | 'wed' | 'thu' | 'fri' | 'sat' | 'sun';

export interface StudyExamCreateRequest {
  title: string;
  subject: string;
  exam_date: string;
  priority_weight?: number;
  document_ids?: string[] | null;
  topics?: string[];
}

export interface StudyExamUpdateRequest {
  title?: string;
  subject?: string;
  exam_date?: string;
  priority_weight?: number;
  document_ids?: string[] | null;
  topics?: string[] | null;
  is_archived?: boolean;
}

export interface StudyExamResponse {
  id: string;
  user_id: string;
  title: string;
  subject: string;
  exam_date: string;
  priority_weight: number;
  document_ids: string[] | null;
  topics: string[];
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface StudyExamListResponse {
  exams: StudyExamResponse[];
  total: number;
}

export interface StudyExamDeleteResponse {
  message: string;
  id: string;
}

export interface StudyScheduleGenerateRequest {
  title?: string | null;
  start_date: string;
  end_date: string;
  daily_minutes_default?: number | null;
  weekday_minutes_overrides?: Partial<Record<WeekdayKey, number>> | null;
  timezone_name?: string;
  exam_ids?: string[] | null;
  replace_active?: boolean;
  reference_date?: string | null;
}

export interface StudyScheduleItemUpdateRequest {
  status: StudyScheduleItemTransition;
  notes?: string | null;
}

export interface StudyScheduleRegenerateRequest {
  daily_minutes_default?: number | null;
  weekday_minutes_overrides?: Partial<Record<WeekdayKey, number>> | null;
  exam_ids?: string[] | null;
  reference_date?: string | null;
}

export interface StudyScheduleRescheduleRequest {
  reference_date?: string | null;
}

export interface StudyScheduleItemResponse {
  id: string;
  schedule_id: string;
  day_id: string;
  item_order: number;
  action_type: StudyPlannerActionType;
  title: string;
  reason: string;
  topic: string | null;
  priority: RecommendationPriority;
  priority_score: number;
  estimated_minutes: number;
  exam_id: string | null;
  document_id: string | null;
  quiz_id: string | null;
  flashcard_set_id: string | null;
  learning_session_id: string | null;
  target_endpoint: string;
  suggested_payload: Record<string, unknown>;
  status: StudyScheduleItemStatus;
  original_date: string | null;
  reschedule_count: number;
  completed_at: string | null;
  skipped_at: string | null;
  notes: string | null;
  executable: boolean;
  live_due_cards: number | null;
}

export interface StudyScheduleDayResponse {
  id: string;
  plan_date: string;
  available_minutes: number;
  planned_minutes: number;
  completed_minutes: number;
  items: StudyScheduleItemResponse[];
}

export interface StudyScheduleSummaryResponse {
  id: string;
  user_id: string;
  title: string;
  status: StudyScheduleStatus;
  start_date: string;
  end_date: string;
  daily_minutes_default: number;
  weekday_minutes_overrides: Partial<Record<WeekdayKey, number>> | null;
  timezone_name: string;
  exam_ids: string[] | null;
  total_days: number;
  total_planned_minutes: number;
  total_completed_minutes: number;
  completion_percentage: number;
  missed_items_count: number;
  last_generated_at: string;
  created_at: string;
  updated_at: string;
}

export interface StudyScheduleResponse extends StudyScheduleSummaryResponse {
  days: StudyScheduleDayResponse[];
}

export interface StudyScheduleListResponse {
  schedules: StudyScheduleSummaryResponse[];
  total: number;
}

export interface StudyScheduleDeleteResponse {
  message: string;
  id: string;
}

export interface MissedRescheduleResponse {
  rescheduled_count: number;
  expired_skipped_count: number;
  unscheduled_overflow_count: number;
  schedule: StudyScheduleResponse;
}

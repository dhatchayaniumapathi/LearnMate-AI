/**
 * TypeScript interfaces strictly aligned with FastAPI Tutor & Learning Sessions schemas:
 * - backend/app/schemas/assistant.py (Citation)
 * - backend/app/schemas/learning_profile.py (ExplanationStyle, LearningDifficulty)
 * - backend/app/schemas/tutor.py
 * - backend/app/schemas/learning_session.py
 */

export type ExplanationStyle = 'simple' | 'detailed' | 'example_first' | 'step_by_step';
export type LearningDifficulty = 'beginner' | 'intermediate' | 'advanced';
export type LearningMessageRole = 'student' | 'tutor';

export interface Citation {
  document_id: string;
  filename: string;
  chunk_index: number;
  chunk_id: string | null;
  start_page: number | null;
  end_page: number | null;
  slide_number: number | null;
  section_heading: string | null;
  snippet: string;
  similarity_score: number | null;
}

export interface TutorPersonalizationContext {
  profile_found: boolean;
  explanation_style: ExplanationStyle;
  difficulty: LearningDifficulty;
  preferred_language: string;
  learning_goals: string[];
  subjects_of_interest: string[];
}

export interface TutorAskRequest {
  question: string;
  document_ids?: string[] | null;
  top_k?: number;
}

export interface TutorAskResponse {
  question: string;
  answer: string;
  citations: Citation[];
  context_found: boolean;
  personalization: TutorPersonalizationContext;
}

export interface LearningSessionCreateRequest {
  title?: string | null;
  topic?: string | null;
  document_ids?: string[] | null;
}

export interface LearningSessionUpdateRequest {
  title?: string;
  topic?: string | null;
  document_ids?: string[] | null;
}

export interface LearningSessionMessageCreateRequest {
  question: string;
  document_ids?: string[] | null;
  top_k?: number;
}

export interface LearningMessageResponse {
  id: string;
  session_id: string;
  role: LearningMessageRole;
  content: string;
  citations: Citation[] | null;
  context_found: boolean | null;
  sequence_number: number;
  created_at: string;
}

export interface LearningSessionSummaryResponse {
  id: string;
  user_id: string;
  title: string;
  topic: string | null;
  document_ids: string[] | null;
  message_count: number;
  last_message_preview: string | null;
  created_at: string;
  updated_at: string;
}

export interface LearningSessionDetailResponse extends LearningSessionSummaryResponse {
  messages: LearningMessageResponse[];
}

export interface LearningSessionListResponse {
  sessions: LearningSessionSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface LearningSessionTurnResponse {
  session_id: string;
  title: string;
  student_message: LearningMessageResponse;
  tutor_message: LearningMessageResponse;
  personalization: TutorPersonalizationContext;
}

export interface LearningSessionDeleteResponse {
  message: string;
  id: string;
}

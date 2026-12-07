/**
 * TypeScript interfaces strictly aligned with backend Flashcard & SM-2 schemas:
 * - backend/app/schemas/flashcard.py
 * - backend/app/schemas/adaptive.py (AdaptivePracticeFlashcardsRequest)
 * - backend/app/api/v1/endpoints/flashcards.py
 */

export type FlashcardType = 'question_answer' | 'term_definition' | 'concept_example';
export type FlashcardDifficulty = 'easy' | 'medium' | 'hard';
export type FlashcardReviewStatus = 'new' | 'learning' | 'known';

export interface FlashcardGenerateRequest {
  document_id?: string | null;
  topic?: string | null;
  card_type: FlashcardType;
  difficulty: FlashcardDifficulty;
  num_cards: number;
  title?: string | null;
  top_k?: number;
}

export interface AdaptivePracticeFlashcardsRequest {
  topic?: string | null;
  document_id?: string | null;
  card_type?: FlashcardType;
  difficulty?: FlashcardDifficulty | null;
  num_cards?: number;
}

export interface FlashcardResponse {
  id: string;
  set_id: string;
  front_text: string;
  back_text: string;
  hint: string | null;
  source_reference: string | null;
  card_order: number;
  status: FlashcardReviewStatus;
  review_count: number;
  last_reviewed_at: string | null;
  ease_factor: number;
  interval_days: number;
  repetitions: number;
  next_review_at: string | null;
  is_due: boolean;
  created_at: string;
}

export interface FlashcardSetSummaryResponse {
  id: string;
  user_id: string;
  document_id: string | null;
  source_filename: string | null;
  title: string;
  topic: string | null;
  card_type: FlashcardType;
  difficulty: FlashcardDifficulty;
  card_count: number;
  created_at: string;
  updated_at: string;
}

export interface FlashcardSetResponse extends FlashcardSetSummaryResponse {
  cards: FlashcardResponse[];
}

export interface FlashcardSetListResponse {
  flashcard_sets: FlashcardSetSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface FlashcardReviewRequest {
  quality?: number | null;
  status?: FlashcardReviewStatus | null;
}

export interface DueFlashcardResponse extends FlashcardResponse {
  set_title: string;
  topic: string | null;
  document_id: string | null;
}

export interface DueFlashcardsResponse {
  total_due: number;
  returned_count: number;
  cards: DueFlashcardResponse[];
}

export interface FlashcardProgressResponse {
  set_id: string;
  title: string;
  total_cards: number;
  new_cards: number;
  learning_cards: number;
  known_cards: number;
  due_cards: number;
  total_reviews: number;
  completion_percentage: number;
}

export interface FlashcardSetDeleteResponse {
  message: string;
  id: string;
}

export interface FlashcardSetListQueryParams {
  document_id?: string | null;
  card_type?: FlashcardType | null;
  difficulty?: FlashcardDifficulty | null;
  limit?: number;
  offset?: number;
}

export interface DueFlashcardsQueryParams {
  set_id?: string | null;
  document_id?: string | null;
  limit?: number;
  include_new?: boolean;
}

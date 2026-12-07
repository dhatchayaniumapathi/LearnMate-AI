/**
 * TypeScript interfaces strictly matching backend Phase 4.1 AI Notes schemas:
 * - backend/app/schemas/note.py
 * - backend/app/api/v1/endpoints/notes.py
 */

export type NoteType =
  | 'quick_summary'
  | 'detailed_notes'
  | 'topic_wise'
  | 'revision_notes';

export interface NoteGenerateRequest {
  document_id: string;
  note_type: NoteType;
  topic?: string | null;
  title?: string | null;
  top_k?: number;
}

export interface NoteResponse {
  id: string;
  user_id: string;
  document_id: string;
  source_filename: string | null;
  title: string;
  note_type: NoteType;
  content: string;
  topic: string | null;
  created_at: string;
  updated_at: string;
}

export interface NoteListResponse {
  notes: NoteResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface NoteDeleteResponse {
  message: string;
  id: string;
}

export interface NoteListQueryParams {
  document_id?: string | null;
  note_type?: NoteType | null;
  limit?: number;
  offset?: number;
}

/**
 * Typed AI Notes API functions matching Phase 4.1 backend endpoints:
 * - POST   /api/v1/notes/generate
 * - GET    /api/v1/notes
 * - GET    /api/v1/notes/{note_id}
 * - DELETE /api/v1/notes/{note_id}
 */
import { apiRequest } from '@/api/client';
import type {
  NoteDeleteResponse,
  NoteGenerateRequest,
  NoteListQueryParams,
  NoteListResponse,
  NoteResponse,
} from '@/types/notes';
import { buildNotesListQuery } from '@/utils/notes';

export async function generateNotes(
  payload: NoteGenerateRequest,
  signal?: AbortSignal,
): Promise<NoteResponse> {
  return apiRequest<NoteResponse>('/notes/generate', {
    method: 'POST',
    body: payload,
    requiresAuth: true,
    signal,
  });
}

export async function listNotes(
  params?: NoteListQueryParams,
  signal?: AbortSignal,
): Promise<NoteListResponse> {
  const qs = buildNotesListQuery(params);
  return apiRequest<NoteListResponse>(`/notes${qs}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function getNote(
  noteId: string,
  signal?: AbortSignal,
): Promise<NoteResponse> {
  return apiRequest<NoteResponse>(`/notes/${encodeURIComponent(noteId)}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function deleteNote(noteId: string): Promise<NoteDeleteResponse> {
  return apiRequest<NoteDeleteResponse>(`/notes/${encodeURIComponent(noteId)}`, {
    method: 'DELETE',
    requiresAuth: true,
  });
}

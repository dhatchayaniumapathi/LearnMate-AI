/**
 * Typed Document Management and Semantic Search API functions matching:
 * - POST   /api/v1/documents/upload
 * - GET    /api/v1/documents/
 * - GET    /api/v1/documents/{document_id}
 * - DELETE /api/v1/documents/{document_id}
 * - POST   /api/v1/documents/{document_id}/retry
 * - POST   /api/v1/search
 */
import { apiRequest } from '@/api/client';
import type {
  DocumentDeleteResponse,
  DocumentResponse,
  SearchRequest,
  SearchResponse,
} from '@/types/documents';

export async function listDocuments(signal?: AbortSignal): Promise<DocumentResponse[]> {
  return apiRequest<DocumentResponse[]>('/documents/', {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function getDocument(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  return apiRequest<DocumentResponse>(`/documents/${encodeURIComponent(documentId)}`, {
    method: 'GET',
    requiresAuth: true,
    signal,
  });
}

export async function uploadDocument(
  file: File,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  const formData = new FormData();
  formData.append('file', file);
  return apiRequest<DocumentResponse>('/documents/upload', {
    method: 'POST',
    body: formData,
    requiresAuth: true,
    signal,
  });
}

export async function deleteDocument(
  documentId: string,
): Promise<DocumentDeleteResponse> {
  return apiRequest<DocumentDeleteResponse>(
    `/documents/${encodeURIComponent(documentId)}`,
    {
      method: 'DELETE',
      requiresAuth: true,
    },
  );
}

export async function retryDocumentProcessing(
  documentId: string,
): Promise<DocumentResponse> {
  return apiRequest<DocumentResponse>(
    `/documents/${encodeURIComponent(documentId)}/retry`,
    {
      method: 'POST',
      requiresAuth: true,
    },
  );
}

export async function searchDocuments(
  payload: SearchRequest,
  signal?: AbortSignal,
): Promise<SearchResponse> {
  return apiRequest<SearchResponse>('/search', {
    method: 'POST',
    body: payload,
    requiresAuth: true,
    signal,
  });
}

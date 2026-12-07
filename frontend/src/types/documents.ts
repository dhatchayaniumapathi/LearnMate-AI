/**
 * TypeScript interfaces aligned with FastAPI Document & Semantic Search schemas:
 * - backend/app/schemas/document.py
 * - backend/app/schemas/search.py
 * - backend/app/services/pipeline_service.py
 */

export type DocumentProcessingStatus =
  | 'pending'
  | 'extracting'
  | 'chunking'
  | 'indexing'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'deleting'
  | (string & {});

export interface DocumentResponse {
  id: string;
  user_id: string;
  filename: string;
  original_filename: string;
  file_type: string;
  file_size: number;
  processing_status: DocumentProcessingStatus;
  created_at: string;
  updated_at: string;
}

export interface DocumentDeleteResponse {
  message: string;
  id: string;
}

export interface SearchRequest {
  query: string;
  top_k?: number;
  similarity_threshold?: number | null;
  document_ids?: string[] | null;
}

export interface SearchResultChunk {
  chunk_id: string;
  document_id: string;
  filename: string;
  text: string;
  similarity_score: number;
  distance: number;
  index_version: number;
  chunk_index: number;
  source_file_type: string;
  unit_type: string;
  start_page: number | null;
  end_page: number | null;
  slide_number: number | null;
  section_heading: string | null;
  token_count: number | null;
  word_count: number | null;
  character_count: number | null;
}

export interface SearchResponse {
  query: string;
  total_results: number;
  results: SearchResultChunk[];
}

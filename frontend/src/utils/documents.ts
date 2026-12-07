import type { DocumentResponse, SearchResultChunk } from '@/types/documents';

export const ALLOWED_DOCUMENT_EXTENSIONS = ['pdf', 'docx', 'pptx'] as const;
export const MAX_DOCUMENT_SIZE_MB = 20;
export const MAX_DOCUMENT_SIZE_BYTES = MAX_DOCUMENT_SIZE_MB * 1024 * 1024;
export const MAX_SEARCH_QUERY_CHARS = 2000;

const ACTIVE_PROCESSING_STATUSES = new Set([
  'pending',
  'extracting',
  'chunking',
  'indexing',
  'processing',
  'deleting',
]);

export type DocumentValidationResult =
  | { valid: true }
  | { valid: false; error: string };

/**
 * Client-side preflight matching backend document_service rules:
 * allowed extensions (.pdf, .docx, .pptx), non-empty, <= 20 MB.
 */
export function validateDocumentFile(file: {
  name: string;
  size: number;
}): DocumentValidationResult {
  const cleanName = (file.name || '').trim();
  const dotIdx = cleanName.lastIndexOf('.');
  const ext = dotIdx >= 0 ? cleanName.slice(dotIdx + 1).toLowerCase() : '';

  if (
    !ext ||
    !ALLOWED_DOCUMENT_EXTENSIONS.includes(
      ext as (typeof ALLOWED_DOCUMENT_EXTENSIONS)[number],
    )
  ) {
    return {
      valid: false,
      error: `Unsupported file type. Allowed formats: ${ALLOWED_DOCUMENT_EXTENSIONS.map((e) => `.${e}`).join(', ')}.`,
    };
  }

  if (file.size <= 0) {
    return {
      valid: false,
      error: 'Selected file is empty (0 bytes).',
    };
  }

  if (file.size > MAX_DOCUMENT_SIZE_BYTES) {
    return {
      valid: false,
      error: `File exceeds the ${MAX_DOCUMENT_SIZE_MB} MB upload limit (${formatFileSize(file.size)}).`,
    };
  }

  return { valid: true };
}

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  const mb = kb / 1024;
  return `${mb.toFixed(2)} MB`;
}

export function formatDocumentTimestamp(isoString: string): string {
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(dt);
}

export function isDocumentProcessing(status: string): boolean {
  return ACTIVE_PROCESSING_STATUSES.has((status || '').trim().toLowerCase());
}

export interface DocumentStatusMeta {
  label: string;
  stageDescription: string;
  progressPct: number;
  tone: 'neutral' | 'active' | 'success' | 'danger';
  canRetry: boolean;
  isActive: boolean;
}

export function getDocumentStatusMeta(status: string): DocumentStatusMeta {
  const normalized = (status || '').trim().toLowerCase();
  switch (normalized) {
    case 'pending':
      return {
        label: 'Queued',
        stageDescription: 'Queued for extraction & indexing',
        progressPct: 15,
        tone: 'active',
        canRetry: true,
        isActive: true,
      };
    case 'extracting':
      return {
        label: 'Extracting',
        stageDescription: 'Parsing pages, slides & structure',
        progressPct: 40,
        tone: 'active',
        canRetry: false,
        isActive: true,
      };
    case 'chunking':
      return {
        label: 'Chunking',
        stageDescription: 'Splitting semantic study chunks',
        progressPct: 65,
        tone: 'active',
        canRetry: false,
        isActive: true,
      };
    case 'indexing':
    case 'processing':
      return {
        label: 'Indexing',
        stageDescription: 'Embedding & writing vector index',
        progressPct: 85,
        tone: 'active',
        canRetry: false,
        isActive: true,
      };
    case 'completed':
      return {
        label: 'Indexed',
        stageDescription: 'Ready for semantic search & RAG',
        progressPct: 100,
        tone: 'success',
        canRetry: false,
        isActive: false,
      };
    case 'failed':
      return {
        label: 'Failed',
        stageDescription: 'Processing failed; retry available',
        progressPct: 100,
        tone: 'danger',
        canRetry: true,
        isActive: false,
      };
    case 'deleting':
      return {
        label: 'Deleting',
        stageDescription: 'Removing index vectors and file',
        progressPct: 50,
        tone: 'neutral',
        canRetry: false,
        isActive: true,
      };
    default:
      return {
        label: status || 'Unknown',
        stageDescription: `Status: ${status || 'unknown'}`,
        progressPct: 0,
        tone: 'neutral',
        canRetry: false,
        isActive: false,
      };
  }
}

export function formatChunkProvenance(chunk: SearchResultChunk): string {
  const parts: string[] = [];
  if (chunk.slide_number !== null && chunk.slide_number !== undefined) {
    parts.push(`Slide ${chunk.slide_number}`);
  } else if (chunk.start_page !== null && chunk.start_page !== undefined) {
    if (
      chunk.end_page !== null &&
      chunk.end_page !== undefined &&
      chunk.end_page !== chunk.start_page
    ) {
      parts.push(`pp. ${chunk.start_page}-${chunk.end_page}`);
    } else {
      parts.push(`p. ${chunk.start_page}`);
    }
  }
  if (chunk.section_heading && chunk.section_heading.trim()) {
    parts.push(chunk.section_heading.trim());
  }
  parts.push(`Chunk #${chunk.chunk_index}`);
  return parts.join(' • ');
}

export function formatSimilarityPct(score: number): string {
  if (!Number.isFinite(score)) return '0%';
  const pct = Math.round(Math.max(0, Math.min(1, score)) * 100);
  return `${pct}% match`;
}

export interface DocumentListFilters {
  search?: string;
  fileType?: string;
  status?: string;
}

export function filterDocumentsByMetadata(
  documents: DocumentResponse[],
  filters: DocumentListFilters,
): DocumentResponse[] {
  const searchTerm = (filters.search || '').trim().toLowerCase();
  const typeFilter = (filters.fileType || 'all').trim().toLowerCase();
  const statusFilter = (filters.status || 'all').trim().toLowerCase();

  return documents.filter((doc) => {
    if (
      searchTerm &&
      !doc.original_filename.toLowerCase().includes(searchTerm) &&
      !doc.file_type.toLowerCase().includes(searchTerm)
    ) {
      return false;
    }
    if (typeFilter !== 'all' && doc.file_type.toLowerCase() !== typeFilter) {
      return false;
    }
    if (statusFilter === 'processing') {
      return isDocumentProcessing(doc.processing_status);
    }
    if (
      statusFilter !== 'all' &&
      doc.processing_status.toLowerCase() !== statusFilter
    ) {
      return false;
    }
    return true;
  });
}

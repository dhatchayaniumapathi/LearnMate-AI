import type { NoteGenerateRequest, NoteListQueryParams, NoteResponse, NoteType } from '@/types/notes';

export const MAX_NOTE_METADATA_CHARS = 255;

export const NOTE_TYPE_OPTIONS: Array<{ value: NoteType; label: string; description: string }> = [
  {
    value: 'quick_summary',
    label: 'Quick Summary',
    description: 'Executive overview and 4–6 key takeaways',
  },
  {
    value: 'detailed_notes',
    label: 'Detailed Notes',
    description: 'Comprehensive structured headings and explanations',
  },
  {
    value: 'topic_wise',
    label: 'Topic-wise Notes',
    description: 'Thematic sections organized cleanly by concept',
  },
  {
    value: 'revision_notes',
    label: 'Revision Notes',
    description: 'High-yield definitions and exam prep points',
  },
];

export type NoteGenerateValidationResult =
  | { valid: true; payload: NoteGenerateRequest }
  | { valid: false; error: string };

export function validateNoteGenerateInput(input: {
  documentId: string;
  noteType: NoteType;
  topic?: string;
  title?: string;
  topK?: number;
}): NoteGenerateValidationResult {
  const docId = (input.documentId || '').trim();
  if (!docId) {
    return { valid: false, error: 'Please select an indexed source document.' };
  }

  const cleanTopic = (input.topic || '').trim();
  if (cleanTopic.length > MAX_NOTE_METADATA_CHARS) {
    return {
      valid: false,
      error: `Topic must be ${MAX_NOTE_METADATA_CHARS} characters or fewer.`,
    };
  }

  const cleanTitle = (input.title || '').trim();
  if (cleanTitle.length > MAX_NOTE_METADATA_CHARS) {
    return {
      valid: false,
      error: `Title must be ${MAX_NOTE_METADATA_CHARS} characters or fewer.`,
    };
  }

  const rawTopK = input.topK ?? 12;
  if (!Number.isInteger(rawTopK) || rawTopK < 1 || rawTopK > 30) {
    return { valid: false, error: 'Context chunks (top_k) must be between 1 and 30.' };
  }

  return {
    valid: true,
    payload: {
      document_id: docId,
      note_type: input.noteType,
      topic: cleanTopic || null,
      title: cleanTitle || null,
      top_k: rawTopK,
    },
  };
}

export function buildNotesListQuery(params?: NoteListQueryParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (params.note_type) {
    search.set('note_type', params.note_type);
  }
  if (typeof params.limit === 'number') {
    const safeLimit = Math.min(100, Math.max(1, Math.trunc(params.limit)));
    search.set('limit', String(safeLimit));
  }
  if (typeof params.offset === 'number') {
    const safeOffset = Math.max(0, Math.trunc(params.offset));
    search.set('offset', String(safeOffset));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function filterNotesLocally(notes: NoteResponse[], searchText: string): NoteResponse[] {
  const term = (searchText || '').trim().toLowerCase();
  if (!term) return notes;
  return notes.filter((note) => {
    const haystack = [
      note.title,
      note.topic || '',
      note.source_filename || '',
      note.content,
    ]
      .join(' ')
      .toLowerCase();
    return haystack.includes(term);
  });
}

export function formatNoteTypeLabel(noteType: NoteType): string {
  const found = NOTE_TYPE_OPTIONS.find((opt) => opt.value === noteType);
  return found ? found.label : noteType;
}

export function extractNotePreview(content: string, maxChars = 140): string {
  const plain = (content || '')
    .replace(/^#+\s+/gm, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
  if (plain.length <= maxChars) return plain;
  return `${plain.slice(0, maxChars - 3).trimEnd()}...`;
}

export function formatNoteTimestamp(isoString: string): string {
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

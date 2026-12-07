import type {
  Citation,
  ExplanationStyle,
  LearningDifficulty,
  LearningSessionSummaryResponse,
  LearningSessionTurnResponse,
} from '@/types/tutor';

export const MAX_TUTOR_QUESTION_CHARS = 2000;
export const MAX_SESSION_TITLE_CHARS = 255;

export type QuestionValidationResult =
  | { valid: true; question: string }
  | { valid: false; error: string };

/**
 * Validate a student tutor question matching FastAPI Pydantic constraints:
 * trimmed non-empty string with max length 2000.
 */
export function validateTutorQuestion(raw: string): QuestionValidationResult {
  const trimmed = (raw || '').trim();
  if (!trimmed) {
    return { valid: false, error: 'Please enter a study question.' };
  }
  if (trimmed.length > MAX_TUTOR_QUESTION_CHARS) {
    return {
      valid: false,
      error: `Question must be ${MAX_TUTOR_QUESTION_CHARS} characters or fewer.`,
    };
  }
  return { valid: true, question: trimmed };
}

export function buildSessionListQuery(limit = 20, offset = 0): string {
  const safeLimit = Math.min(100, Math.max(1, Math.trunc(limit)));
  const safeOffset = Math.max(0, Math.trunc(offset));
  const search = new URLSearchParams({
    limit: String(safeLimit),
    offset: String(safeOffset),
  });
  return `?${search.toString()}`;
}

export function formatCitationProvenance(citation: Citation): string {
  const parts: string[] = [];
  if (citation.slide_number !== null && citation.slide_number !== undefined) {
    parts.push(`Slide ${citation.slide_number}`);
  } else if (citation.start_page !== null && citation.start_page !== undefined) {
    if (
      citation.end_page !== null &&
      citation.end_page !== undefined &&
      citation.end_page !== citation.start_page
    ) {
      parts.push(`pp. ${citation.start_page}-${citation.end_page}`);
    } else {
      parts.push(`p. ${citation.start_page}`);
    }
  }
  if (citation.section_heading && citation.section_heading.trim()) {
    parts.push(citation.section_heading.trim());
  }
  parts.push(`Chunk #${citation.chunk_index}`);
  return parts.join(' • ');
}

export function formatExplanationStyle(style: ExplanationStyle): string {
  const labels: Record<ExplanationStyle, string> = {
    simple: 'Simple',
    detailed: 'Detailed',
    example_first: 'Example-First',
    step_by_step: 'Step-by-Step',
  };
  return labels[style] || style;
}

export function formatLearningDifficulty(difficulty: LearningDifficulty): string {
  const labels: Record<LearningDifficulty, string> = {
    beginner: 'Beginner',
    intermediate: 'Intermediate',
    advanced: 'Advanced',
  };
  return labels[difficulty] || difficulty;
}

export function formatSessionTimestamp(isoString: string): string {
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(dt);
}

/**
 * Update session summary list optimistically from a completed server turn response
 * and move the active session to the top (most recently updated first).
 */
export function upsertSessionSummaryFromTurn(
  sessions: LearningSessionSummaryResponse[],
  turn: LearningSessionTurnResponse,
): LearningSessionSummaryResponse[] {
  const rawPreview = turn.tutor_message.content.trim();
  const preview =
    rawPreview.length > 120 ? `${rawPreview.slice(0, 117).trimEnd()}...` : rawPreview;

  const existing = sessions.find((s) => s.id === turn.session_id);
  if (!existing) {
    return sessions;
  }

  const updated: LearningSessionSummaryResponse = {
    ...existing,
    title: turn.title,
    message_count: turn.tutor_message.sequence_number,
    last_message_preview: preview,
    updated_at: turn.tutor_message.created_at,
  };

  return [updated, ...sessions.filter((s) => s.id !== turn.session_id)];
}

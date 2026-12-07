import type { MasteryLevel, QuizDifficulty, QuizQuestionType } from '@/types/analytics';
import type {
  AdaptivePracticeQuizRequest,
  QuizAnswerSubmitItem,
  QuizGenerateRequest,
  QuizListQueryParams,
  QuizQuestionPublicResponse,
} from '@/types/quizzes';

export const MAX_QUIZ_METADATA_CHARS = 255;
export const MAX_STUDENT_ANSWER_CHARS = 4000;

export const QUESTION_TYPE_OPTIONS: Array<{ value: QuizQuestionType; label: string }> = [
  { value: 'mcq', label: 'Multiple Choice' },
  { value: 'true_false', label: 'True / False' },
  { value: 'short_answer', label: 'Short Answer' },
];

export const DIFFICULTY_OPTIONS: Array<{ value: QuizDifficulty; label: string }> = [
  { value: 'easy', label: 'Easy' },
  { value: 'medium', label: 'Medium' },
  { value: 'hard', label: 'Hard' },
];

export type QuizGenerateValidationResult =
  | { valid: true; payload: QuizGenerateRequest }
  | { valid: false; error: string };

export function validateQuizGenerateInput(input: {
  documentId: string;
  questionType: QuizQuestionType;
  difficulty: QuizDifficulty;
  numQuestions: number;
  topic?: string;
  title?: string;
  topK?: number;
}): QuizGenerateValidationResult {
  const docId = (input.documentId || '').trim();
  if (!docId) {
    return { valid: false, error: 'Please select an indexed source document.' };
  }

  if (!Number.isInteger(input.numQuestions) || input.numQuestions < 1 || input.numQuestions > 30) {
    return { valid: false, error: 'Number of questions must be between 1 and 30.' };
  }

  const cleanTopic = (input.topic || '').trim();
  if (cleanTopic.length > MAX_QUIZ_METADATA_CHARS) {
    return {
      valid: false,
      error: `Topic must be ${MAX_QUIZ_METADATA_CHARS} characters or fewer.`,
    };
  }

  const cleanTitle = (input.title || '').trim();
  if (cleanTitle.length > MAX_QUIZ_METADATA_CHARS) {
    return {
      valid: false,
      error: `Title must be ${MAX_QUIZ_METADATA_CHARS} characters or fewer.`,
    };
  }

  const rawTopK = input.topK ?? 15;
  if (!Number.isInteger(rawTopK) || rawTopK < 1 || rawTopK > 30) {
    return { valid: false, error: 'Context chunks (top_k) must be between 1 and 30.' };
  }

  return {
    valid: true,
    payload: {
      document_id: docId,
      question_type: input.questionType,
      difficulty: input.difficulty,
      num_questions: input.numQuestions,
      topic: cleanTopic || null,
      title: cleanTitle || null,
      top_k: rawTopK,
    },
  };
}

export type AdaptiveQuizValidationResult =
  | { valid: true; payload: AdaptivePracticeQuizRequest }
  | { valid: false; error: string };

export function validateAdaptivePracticeInput(input: {
  topic?: string;
  documentId?: string | null;
  questionType: QuizQuestionType;
  difficulty?: QuizDifficulty | null;
  numQuestions: number;
}): AdaptiveQuizValidationResult {
  if (!Number.isInteger(input.numQuestions) || input.numQuestions < 1 || input.numQuestions > 20) {
    return { valid: false, error: 'Adaptive quiz size must be between 1 and 20 questions.' };
  }

  const cleanTopic = (input.topic || '').trim();
  if (cleanTopic.length > MAX_QUIZ_METADATA_CHARS) {
    return {
      valid: false,
      error: `Topic must be ${MAX_QUIZ_METADATA_CHARS} characters or fewer.`,
    };
  }

  const cleanDocId = (input.documentId || '').trim();

  return {
    valid: true,
    payload: {
      topic: cleanTopic || null,
      document_id: cleanDocId || null,
      question_type: input.questionType,
      difficulty: input.difficulty ?? null,
      num_questions: input.numQuestions,
    },
  };
}

export function buildQuizListQuery(params?: QuizListQueryParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (params.question_type) {
    search.set('question_type', params.question_type);
  }
  if (params.difficulty) {
    search.set('difficulty', params.difficulty);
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

export function buildAdaptiveWeakTopicsQuery(params?: {
  document_id?: string | null;
  min_weakness_score?: number;
  limit?: number;
}): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (typeof params.min_weakness_score === 'number') {
    const clamped = Math.min(1, Math.max(0, params.min_weakness_score));
    search.set('min_weakness_score', String(clamped));
  }
  if (typeof params.limit === 'number') {
    const clampedLimit = Math.min(50, Math.max(1, Math.trunc(params.limit)));
    search.set('limit', String(clampedLimit));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function buildQuizSubmissionPayload(
  questions: QuizQuestionPublicResponse[],
  answersByQuestionId: Record<string, string>,
): { answers: QuizAnswerSubmitItem[]; unansweredCount: number } {
  const ordered = [...questions].sort((a, b) => a.question_order - b.question_order);
  let unansweredCount = 0;

  const answers: QuizAnswerSubmitItem[] = ordered.map((q) => {
    const raw = (answersByQuestionId[q.id] ?? '').trim();
    if (!raw) {
      unansweredCount += 1;
    }
    return {
      question_id: q.id,
      student_answer: raw.slice(0, MAX_STUDENT_ANSWER_CHARS),
    };
  });

  return { answers, unansweredCount };
}

export function formatQuestionTypeLabel(questionType: QuizQuestionType): string {
  const found = QUESTION_TYPE_OPTIONS.find((opt) => opt.value === questionType);
  return found ? found.label : questionType;
}

export function formatDifficultyLabel(difficulty: QuizDifficulty): string {
  const found = DIFFICULTY_OPTIONS.find((opt) => opt.value === difficulty);
  return found ? found.label : difficulty;
}

export function formatMasteryBadgeLabel(level: MasteryLevel): string {
  return level.charAt(0).toUpperCase() + level.slice(1);
}

export function formatQuizTimestamp(isoString: string): string {
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(dt);
}

import type {
  AdaptivePracticeFlashcardsRequest,
  DueFlashcardsQueryParams,
  FlashcardDifficulty,
  FlashcardGenerateRequest,
  FlashcardResponse,
  FlashcardReviewStatus,
  FlashcardSetListQueryParams,
  FlashcardSetResponse,
  FlashcardType,
} from '@/types/flashcards';

export const MAX_FLASHCARD_METADATA_CHARS = 255;

export const FLASHCARD_TYPE_OPTIONS: Array<{ value: FlashcardType; label: string }> = [
  { value: 'question_answer', label: 'Question & Answer' },
  { value: 'term_definition', label: 'Term & Definition' },
  { value: 'concept_example', label: 'Concept & Example' },
];

export const FLASHCARD_DIFFICULTY_OPTIONS: Array<{
  value: FlashcardDifficulty;
  label: string;
}> = [
  { value: 'easy', label: 'Easy' },
  { value: 'medium', label: 'Medium' },
  { value: 'hard', label: 'Hard' },
];

export interface SM2QualityOption {
  quality: number;
  shortLabel: string;
  description: string;
  passesRecall: boolean;
}

/**
 * Standard 0-5 SM-2 recall rating scale matching backend schema:
 * 0 = blackout to 5 = perfect recall (q < 3 resets schedule; q >= 3 advances schedule).
 */
export const SM2_QUALITY_OPTIONS: readonly SM2QualityOption[] = [
  {
    quality: 0,
    shortLabel: 'Blackout',
    description: 'Complete failure to recall',
    passesRecall: false,
  },
  {
    quality: 1,
    shortLabel: 'Incorrect',
    description: 'Wrong answer; recognized on reveal',
    passesRecall: false,
  },
  {
    quality: 2,
    shortLabel: 'Near Miss',
    description: 'Incorrect, though almost remembered',
    passesRecall: false,
  },
  {
    quality: 3,
    shortLabel: 'Hard Pass',
    description: 'Recalled correctly with effort',
    passesRecall: true,
  },
  {
    quality: 4,
    shortLabel: 'Good',
    description: 'Correct after brief hesitation',
    passesRecall: true,
  },
  {
    quality: 5,
    shortLabel: 'Perfect',
    description: 'Effortless immediate recall',
    passesRecall: true,
  },
];

export type FlashcardGenerateValidationResult =
  | { valid: true; payload: FlashcardGenerateRequest }
  | { valid: false; error: string };

export function validateFlashcardGenerateInput(input: {
  documentId?: string | null;
  topic?: string;
  cardType: FlashcardType;
  difficulty: FlashcardDifficulty;
  numCards: number;
  title?: string;
  topK?: number;
}): FlashcardGenerateValidationResult {
  const cleanDocId = (input.documentId || '').trim() || null;
  const cleanTopic = (input.topic || '').trim() || null;

  if (!cleanDocId && !cleanTopic) {
    return {
      valid: false,
      error: 'Please select a source document or enter a topic.',
    };
  }
  if (cleanTopic && cleanTopic.length > MAX_FLASHCARD_METADATA_CHARS) {
    return {
      valid: false,
      error: `Topic must be ${MAX_FLASHCARD_METADATA_CHARS} characters or fewer.`,
    };
  }

  const cleanTitle = (input.title || '').trim() || null;
  if (cleanTitle && cleanTitle.length > MAX_FLASHCARD_METADATA_CHARS) {
    return {
      valid: false,
      error: `Title must be ${MAX_FLASHCARD_METADATA_CHARS} characters or fewer.`,
    };
  }

  if (!Number.isInteger(input.numCards) || input.numCards < 1 || input.numCards > 30) {
    return {
      valid: false,
      error: 'Number of flashcards must be between 1 and 30.',
    };
  }

  const rawTopK = input.topK ?? 15;
  if (!Number.isInteger(rawTopK) || rawTopK < 1 || rawTopK > 30) {
    return {
      valid: false,
      error: 'Context chunks (top_k) must be between 1 and 30.',
    };
  }

  return {
    valid: true,
    payload: {
      document_id: cleanDocId,
      topic: cleanTopic,
      card_type: input.cardType,
      difficulty: input.difficulty,
      num_cards: input.numCards,
      title: cleanTitle,
      top_k: rawTopK,
    },
  };
}

export type AdaptiveFlashcardsValidationResult =
  | { valid: true; payload: AdaptivePracticeFlashcardsRequest }
  | { valid: false; error: string };

export function validateAdaptiveFlashcardsInput(input: {
  topic?: string;
  documentId?: string | null;
  cardType: FlashcardType;
  difficulty?: FlashcardDifficulty | null;
  numCards: number;
}): AdaptiveFlashcardsValidationResult {
  const cleanTopic = (input.topic || '').trim() || null;
  if (cleanTopic && cleanTopic.length > MAX_FLASHCARD_METADATA_CHARS) {
    return {
      valid: false,
      error: `Topic must be ${MAX_FLASHCARD_METADATA_CHARS} characters or fewer.`,
    };
  }

  if (!Number.isInteger(input.numCards) || input.numCards < 1 || input.numCards > 20) {
    return {
      valid: false,
      error: 'Adaptive flashcard deck size must be between 1 and 20.',
    };
  }

  const cleanDocId = (input.documentId || '').trim() || null;

  return {
    valid: true,
    payload: {
      topic: cleanTopic,
      document_id: cleanDocId,
      card_type: input.cardType,
      difficulty: input.difficulty ?? null,
      num_cards: input.numCards,
    },
  };
}

export function validateReviewQuality(
  quality: unknown,
): { valid: true; quality: number } | { valid: false; error: string } {
  if (
    typeof quality !== 'number' ||
    !Number.isInteger(quality) ||
    quality < 0 ||
    quality > 5
  ) {
    return {
      valid: false,
      error: 'SM-2 recall quality rating must be an integer between 0 and 5.',
    };
  }
  return { valid: true, quality };
}

export function buildFlashcardSetListQuery(params?: FlashcardSetListQueryParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (params.card_type) {
    search.set('card_type', params.card_type);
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

export function buildDueFlashcardsQuery(params?: DueFlashcardsQueryParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.set_id && params.set_id.trim()) {
    search.set('set_id', params.set_id.trim());
  }
  if (params.document_id && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (typeof params.limit === 'number') {
    const safeLimit = Math.min(200, Math.max(1, Math.trunc(params.limit)));
    search.set('limit', String(safeLimit));
  }
  if (typeof params.include_new === 'boolean') {
    search.set('include_new', String(params.include_new));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function isCardOverdue(
  nextReviewAt: string | null,
  nowMs: number = Date.now(),
): boolean {
  if (!nextReviewAt) return false;
  const dueMs = Date.parse(nextReviewAt);
  if (Number.isNaN(dueMs)) return false;
  return dueMs < nowMs;
}

export function clampCardIndex(index: number, length: number): number {
  if (length <= 0) return 0;
  return Math.min(length - 1, Math.max(0, index));
}

export function stepCardIndex(current: number, delta: -1 | 1, length: number): number {
  if (length <= 0) return 0;
  return clampCardIndex(current + delta, length);
}

export function replaceReviewedCardInSet(
  set: FlashcardSetResponse | null,
  updatedCard: FlashcardResponse,
): FlashcardSetResponse | null {
  if (!set || set.id !== updatedCard.set_id) return set;
  return {
    ...set,
    cards: set.cards.map((card) => (card.id === updatedCard.id ? updatedCard : card)),
  };
}

export function formatFlashcardTypeLabel(cardType: FlashcardType): string {
  const found = FLASHCARD_TYPE_OPTIONS.find((opt) => opt.value === cardType);
  return found ? found.label : cardType;
}

export function formatFlashcardDifficultyLabel(difficulty: FlashcardDifficulty): string {
  const found = FLASHCARD_DIFFICULTY_OPTIONS.find((opt) => opt.value === difficulty);
  return found ? found.label : difficulty;
}

export function formatReviewStatusLabel(status: FlashcardReviewStatus): string {
  const labels: Record<FlashcardReviewStatus, string> = {
    new: 'New',
    learning: 'Learning',
    known: 'Known',
  };
  return labels[status] || status;
}

export function formatFlashcardTimestamp(isoString: string | null): string {
  if (!isoString) return 'Not scheduled';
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

export type StudyMode = 'due_queue' | 'deck';

export interface FlashcardStudyState {
  currentIndex: number;
  isFlipped: boolean;
  showHint: boolean;
}

export type FlashcardStudyAction =
  | { type: 'RESET' }
  | { type: 'TOGGLE_FLIP' }
  | { type: 'TOGGLE_HINT' }
  | { type: 'NEXT'; length: number }
  | { type: 'PREV'; length: number }
  | { type: 'CLAMP'; length: number }
  | { type: 'SET_INDEX'; index: number; length: number };

export const INITIAL_STUDY_STATE: FlashcardStudyState = {
  currentIndex: 0,
  isFlipped: false,
  showHint: false,
};

export function flashcardStudyReducer(
  state: FlashcardStudyState,
  action: FlashcardStudyAction,
): FlashcardStudyState {
  switch (action.type) {
    case 'RESET':
      return INITIAL_STUDY_STATE;
    case 'TOGGLE_FLIP':
      return { ...state, isFlipped: !state.isFlipped };
    case 'TOGGLE_HINT':
      return { ...state, showHint: !state.showHint };
    case 'NEXT':
      return {
        currentIndex: stepCardIndex(state.currentIndex, 1, action.length),
        isFlipped: false,
        showHint: false,
      };
    case 'PREV':
      return {
        currentIndex: stepCardIndex(state.currentIndex, -1, action.length),
        isFlipped: false,
        showHint: false,
      };
    case 'CLAMP':
      return {
        ...state,
        currentIndex: clampCardIndex(state.currentIndex, action.length),
      };
    case 'SET_INDEX':
      return {
        currentIndex: clampCardIndex(action.index, action.length),
        isFlipped: false,
        showHint: false,
      };
    default:
      return state;
  }
}

export type ApiRequestFn = <T>(
  path: string,
  options?: {
    method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
    body?: unknown;
    headers?: Record<string, string>;
    signal?: AbortSignal;
    requiresAuth?: boolean;
    skipAuthRetry?: boolean;
  },
) => Promise<T>;

export function createFlashcardApiHandlers(requestFn: ApiRequestFn) {
  return {
    generateFlashcards(
      payload: FlashcardGenerateRequest,
      signal?: AbortSignal,
    ): Promise<FlashcardSetResponse> {
      return requestFn<FlashcardSetResponse>('/flashcards/generate', {
        method: 'POST',
        body: payload,
        requiresAuth: true,
        signal,
      });
    },

    generateAdaptiveFlashcards(
      payload: AdaptivePracticeFlashcardsRequest,
      signal?: AbortSignal,
    ): Promise<FlashcardSetResponse> {
      return requestFn<FlashcardSetResponse>('/adaptive/practice-flashcards', {
        method: 'POST',
        body: payload,
        requiresAuth: true,
        signal,
      });
    },

    listFlashcardSets(
      params?: FlashcardSetListQueryParams,
      signal?: AbortSignal,
    ) {
      const qs = buildFlashcardSetListQuery(params);
      return requestFn<
        import('@/types/flashcards').FlashcardSetListResponse
      >(`/flashcards${qs}`, {
        method: 'GET',
        requiresAuth: true,
        signal,
      });
    },

    getDueFlashcards(params?: DueFlashcardsQueryParams, signal?: AbortSignal) {
      const qs = buildDueFlashcardsQuery(params);
      return requestFn<import('@/types/flashcards').DueFlashcardsResponse>(
        `/flashcards/due${qs}`,
        {
          method: 'GET',
          requiresAuth: true,
          signal,
        },
      );
    },

    getFlashcardSetProgress(setId: string, signal?: AbortSignal) {
      return requestFn<
        import('@/types/flashcards').FlashcardProgressResponse
      >(`/flashcards/${encodeURIComponent(setId)}/progress`, {
        method: 'GET',
        requiresAuth: true,
        signal,
      });
    },

    getFlashcardSet(setId: string, signal?: AbortSignal) {
      return requestFn<FlashcardSetResponse>(
        `/flashcards/${encodeURIComponent(setId)}`,
        {
          method: 'GET',
          requiresAuth: true,
          signal,
        },
      );
    },

    reviewFlashcard(
      setId: string,
      cardId: string,
      payload: import('@/types/flashcards').FlashcardReviewRequest,
      signal?: AbortSignal,
    ): Promise<FlashcardResponse> {
      return requestFn<FlashcardResponse>(
        `/flashcards/${encodeURIComponent(setId)}/cards/${encodeURIComponent(cardId)}/review`,
        {
          method: 'PATCH',
          body: payload,
          requiresAuth: true,
          signal,
        },
      );
    },

    deleteFlashcardSet(setId: string) {
      return requestFn<
        import('@/types/flashcards').FlashcardSetDeleteResponse
      >(`/flashcards/${encodeURIComponent(setId)}`, {
        method: 'DELETE',
        requiresAuth: true,
      });
    },
  };
}

export interface SubmitReviewWorkflowResult {
  updatedCard: FlashcardResponse;
  dueQueue: import('@/types/flashcards').DueFlashcardsResponse;
  progress: import('@/types/flashcards').FlashcardProgressResponse | null;
}

/**
 * Execute an authoritative SM-2 review submission and immediately refresh the
 * backend due-card queue and optional set progress without client-side scheduling math.
 */
export async function submitFlashcardReviewWorkflow(args: {
  setId: string;
  cardId: string;
  quality: number;
  reviewCardFn: (
    setId: string,
    cardId: string,
    payload: import('@/types/flashcards').FlashcardReviewRequest,
  ) => Promise<FlashcardResponse>;
  fetchDueFn: () => Promise<import('@/types/flashcards').DueFlashcardsResponse>;
  fetchProgressFn?: (
    setId: string,
  ) => Promise<import('@/types/flashcards').FlashcardProgressResponse>;
}): Promise<SubmitReviewWorkflowResult> {
  const validation = validateReviewQuality(args.quality);
  if (!validation.valid) {
    throw new Error(validation.error);
  }

  const updatedCard = await args.reviewCardFn(args.setId, args.cardId, {
    quality: validation.quality,
  });

  const [dueQueue, progress] = await Promise.all([
    args.fetchDueFn(),
    args.fetchProgressFn
      ? args.fetchProgressFn(args.setId).catch(() => null)
      : Promise.resolve(null),
  ]);

  return { updatedCard, dueQueue, progress };
}

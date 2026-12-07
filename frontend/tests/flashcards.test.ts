import assert from 'node:assert/strict';
import test from 'node:test';
import {
  INITIAL_STUDY_STATE,
  SM2_QUALITY_OPTIONS,
  buildDueFlashcardsQuery,
  buildFlashcardSetListQuery,
  createFlashcardApiHandlers,
  flashcardStudyReducer,
  isCardOverdue,
  replaceReviewedCardInSet,
  submitFlashcardReviewWorkflow,
  validateAdaptiveFlashcardsInput,
  validateFlashcardGenerateInput,
  validateReviewQuality,
} from '../src/utils/flashcards.ts';
import type {
  DueFlashcardsResponse,
  FlashcardProgressResponse,
  FlashcardResponse,
  FlashcardSetResponse,
} from '../src/types/flashcards.ts';

function makeCard(overrides: Partial<FlashcardResponse> = {}): FlashcardResponse {
  return {
    id: 'card-1',
    set_id: 'set-1',
    front_text: 'What does ATP synthase do?',
    back_text: 'Synthesizes ATP from ADP and Pi using the proton gradient.',
    hint: 'Inner mitochondrial membrane enzyme',
    source_reference: 'bio_ch3.pdf (p. 7)',
    card_order: 1,
    status: 'new',
    review_count: 0,
    last_reviewed_at: null,
    ease_factor: 2.5,
    interval_days: 0,
    repetitions: 0,
    next_review_at: null,
    is_due: true,
    created_at: '2026-12-07T08:00:00Z',
    ...overrides,
  };
}

function makeSet(cards: FlashcardResponse[] = [makeCard()]): FlashcardSetResponse {
  return {
    id: 'set-1',
    user_id: 'user-1',
    document_id: 'doc-1',
    source_filename: 'bio_ch3.pdf',
    title: 'Cellular Energetics',
    topic: 'ATP Synthesis',
    card_type: 'question_answer',
    difficulty: 'medium',
    card_count: cards.length,
    created_at: '2026-12-07T08:00:00Z',
    updated_at: '2026-12-07T08:00:00Z',
    cards,
  };
}

test('validateFlashcardGenerateInput and validateAdaptiveFlashcardsInput match backend constraints', () => {
  // Requires at least one of document_id or topic
  assert.equal(
    validateFlashcardGenerateInput({
      documentId: '   ',
      topic: '   ',
      cardType: 'question_answer',
      difficulty: 'medium',
      numCards: 5,
    }).valid,
    false,
  );

  // Topic-only standard generation allowed
  assert.deepEqual(
    validateFlashcardGenerateInput({
      documentId: '',
      topic: '  Krebs Cycle ',
      cardType: 'term_definition',
      difficulty: 'hard',
      numCards: 10,
      title: '   ',
      topK: 15,
    }),
    {
      valid: true,
      payload: {
        document_id: null,
        topic: 'Krebs Cycle',
        card_type: 'term_definition',
        difficulty: 'hard',
        num_cards: 10,
        title: null,
        top_k: 15,
      },
    },
  );

  // Adaptive limits 1..20 cards
  assert.equal(
    validateAdaptiveFlashcardsInput({
      cardType: 'concept_example',
      numCards: 21,
    }).valid,
    false,
  );
  assert.deepEqual(
    validateAdaptiveFlashcardsInput({
      topic: '',
      documentId: 'doc-1',
      cardType: 'concept_example',
      difficulty: null,
      numCards: 5,
    }),
    {
      valid: true,
      payload: {
        topic: null,
        document_id: 'doc-1',
        card_type: 'concept_example',
        difficulty: null,
        num_cards: 5,
      },
    },
  );
});

test('SM-2 rating mapping and validateReviewQuality enforce integer scale 0..5', () => {
  assert.deepEqual(
    SM2_QUALITY_OPTIONS.map((o) => ({ q: o.quality, pass: o.passesRecall })),
    [
      { q: 0, pass: false },
      { q: 1, pass: false },
      { q: 2, pass: false },
      { q: 3, pass: true },
      { q: 4, pass: true },
      { q: 5, pass: true },
    ],
  );

  assert.deepEqual(validateReviewQuality(0), { valid: true, quality: 0 });
  assert.deepEqual(validateReviewQuality(5), { valid: true, quality: 5 });
  assert.equal(validateReviewQuality(-1).valid, false);
  assert.equal(validateReviewQuality(6).valid, false);
  assert.equal(validateReviewQuality(3.5).valid, false);
  assert.equal(validateReviewQuality(true).valid, false);
});

test('buildFlashcardSetListQuery, buildDueFlashcardsQuery, and isCardOverdue work accurately', () => {
  assert.equal(
    buildFlashcardSetListQuery({
      document_id: 'doc-2',
      card_type: 'concept_example',
      difficulty: 'easy',
      limit: 50,
      offset: 0,
    }),
    '?document_id=doc-2&card_type=concept_example&difficulty=easy&limit=50&offset=0',
  );

  assert.equal(
    buildDueFlashcardsQuery({
      set_id: 'set-1',
      document_id: 'doc-2',
      limit: 300,
      include_new: false,
    }),
    '?set_id=set-1&document_id=doc-2&limit=200&include_new=false',
  );

  const nowMs = Date.parse('2026-12-07T12:00:00Z');
  assert.equal(isCardOverdue(null, nowMs), false);
  assert.equal(isCardOverdue('2026-12-07T11:59:00Z', nowMs), true);
  assert.equal(isCardOverdue('2026-12-08T12:00:00Z', nowMs), false);
});

test('createFlashcardApiHandlers constructs exact backend endpoints, methods, and payloads', async () => {
  const calls: Array<{ path: string; method?: string; body?: unknown; requiresAuth?: boolean }> =
    [];

  const mockRequest = async <T>(
    path: string,
    options?: {
      method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
      body?: unknown;
      requiresAuth?: boolean;
    },
  ): Promise<T> => {
    calls.push({
      path,
      method: options?.method,
      body: options?.body,
      requiresAuth: options?.requiresAuth,
    });
    return {} as T;
  };

  const api = createFlashcardApiHandlers(mockRequest);

  await api.listFlashcardSets({ document_id: 'doc-1', limit: 20, offset: 0 });
  await api.getDueFlashcards({ limit: 50, include_new: true });
  await api.getFlashcardSet('set-1');
  await api.getFlashcardSetProgress('set-1');
  await api.reviewFlashcard('set-1', 'card-1', { quality: 4 });
  await api.generateAdaptiveFlashcards({ card_type: 'concept_example', num_cards: 5 });
  await api.deleteFlashcardSet('set-1');

  assert.deepEqual(
    calls.map((c) => [c.method, c.path, c.requiresAuth]),
    [
      ['GET', '/flashcards?document_id=doc-1&limit=20&offset=0', true],
      ['GET', '/flashcards/due?limit=50&include_new=true', true],
      ['GET', '/flashcards/set-1', true],
      ['GET', '/flashcards/set-1/progress', true],
      ['PATCH', '/flashcards/set-1/cards/card-1/review', true],
      ['POST', '/adaptive/practice-flashcards', true],
      ['DELETE', '/flashcards/set-1', true],
    ],
  );
  assert.deepEqual(calls[4].body, { quality: 4 });
});

test('flashcardStudyReducer preserves reveal/hint toggles and clamps navigation cleanly', () => {
  let state = INITIAL_STUDY_STATE;
  state = flashcardStudyReducer(state, { type: 'TOGGLE_HINT' });
  state = flashcardStudyReducer(state, { type: 'TOGGLE_FLIP' });
  assert.deepEqual(state, { currentIndex: 0, isFlipped: true, showHint: true });

  state = flashcardStudyReducer(state, { type: 'NEXT', length: 3 });
  assert.deepEqual(state, { currentIndex: 1, isFlipped: false, showHint: false });

  state = flashcardStudyReducer(state, { type: 'NEXT', length: 3 });
  assert.equal(state.currentIndex, 2);

  // Queue shrinks to 2 cards -> clamps safely
  state = flashcardStudyReducer(state, { type: 'CLAMP', length: 2 });
  assert.equal(state.currentIndex, 1);

  state = flashcardStudyReducer(state, { type: 'PREV', length: 2 });
  assert.equal(state.currentIndex, 0);
});

test('submitFlashcardReviewWorkflow submits SM-2 rating, refreshes due queue & progress, and handles errors', async () => {
  const scheduledCard = makeCard({
    status: 'learning',
    review_count: 1,
    ease_factor: 2.6,
    interval_days: 1,
    repetitions: 1,
    next_review_at: '2026-12-08T12:00:00Z',
    last_reviewed_at: '2026-12-07T12:00:00Z',
    is_due: false,
  });
  const refreshedDue: DueFlashcardsResponse = {
    total_due: 0,
    returned_count: 0,
    cards: [],
  };
  const refreshedProgress: FlashcardProgressResponse = {
    set_id: 'set-1',
    title: 'Cellular Energetics',
    total_cards: 1,
    new_cards: 0,
    learning_cards: 1,
    known_cards: 0,
    due_cards: 0,
    total_reviews: 1,
    completion_percentage: 0,
  };

  let dueFetched = 0;
  let progressFetched = 0;

  const result = await submitFlashcardReviewWorkflow({
    setId: 'set-1',
    cardId: 'card-1',
    quality: 5,
    reviewCardFn: async (setId, cardId, payload) => {
      assert.equal(setId, 'set-1');
      assert.equal(cardId, 'card-1');
      assert.deepEqual(payload, { quality: 5 });
      return scheduledCard;
    },
    fetchDueFn: async () => {
      dueFetched += 1;
      return refreshedDue;
    },
    fetchProgressFn: async (setId) => {
      assert.equal(setId, 'set-1');
      progressFetched += 1;
      return refreshedProgress;
    },
  });

  assert.equal(dueFetched, 1);
  assert.equal(progressFetched, 1);
  assert.equal(result.updatedCard.interval_days, 1);
  assert.equal(result.updatedCard.ease_factor, 2.6);
  assert.equal(result.dueQueue.total_due, 0);
  assert.equal(result.progress?.learning_cards, 1);

  const updatedSet = replaceReviewedCardInSet(makeSet(), result.updatedCard);
  assert.equal(updatedSet?.cards[0].status, 'learning');

  // Invalid rating fails fast without hitting backend
  let calledReviewOnInvalid = false;
  await assert.rejects(
    submitFlashcardReviewWorkflow({
      setId: 'set-1',
      cardId: 'card-1',
      quality: 9,
      reviewCardFn: async () => {
        calledReviewOnInvalid = true;
        return scheduledCard;
      },
      fetchDueFn: async () => refreshedDue,
    }),
    /between 0 and 5/,
  );
  assert.equal(calledReviewOnInvalid, false);

  // Backend review error stops before refreshing due queue
  let calledDueAfterError = false;
  await assert.rejects(
    submitFlashcardReviewWorkflow({
      setId: 'set-1',
      cardId: 'missing-card',
      quality: 4,
      reviewCardFn: async () => {
        throw new Error('Flashcard not found in this set.');
      },
      fetchDueFn: async () => {
        calledDueAfterError = true;
        return refreshedDue;
      },
    }),
    /Flashcard not found/,
  );
  assert.equal(calledDueAfterError, false);
});

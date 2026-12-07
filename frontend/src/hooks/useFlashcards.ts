import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  deleteFlashcardSet,
  generateAdaptiveFlashcards,
  generateFlashcards,
  getDueFlashcards,
  getFlashcardSet,
  getFlashcardSetProgress,
  listFlashcardSets,
  reviewFlashcard,
} from '@/api/flashcards';
import { fetchWeakTopics } from '@/api/quizzes';
import type {
  DueFlashcardResponse,
  DueFlashcardsResponse,
  FlashcardDifficulty,
  FlashcardProgressResponse,
  FlashcardResponse,
  FlashcardSetResponse,
  FlashcardSetSummaryResponse,
  FlashcardType,
} from '@/types/flashcards';
import type { WeakTopicItem } from '@/types/quizzes';
import {
  INITIAL_STUDY_STATE,
  StudyMode,
  flashcardStudyReducer,
  replaceReviewedCardInSet,
  submitFlashcardReviewWorkflow,
  validateAdaptiveFlashcardsInput,
  validateFlashcardGenerateInput,
} from '@/utils/flashcards';

export interface SessionReviewEntry {
  card: FlashcardResponse;
  quality: number;
  recordedAt: string;
}

export interface UseFlashcardsOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  onFlashcardActivity?: () => void;
}

export interface UseFlashcardsResult {
  flashcardSets: FlashcardSetSummaryResponse[];
  totalSets: number;
  activeSet: FlashcardSetResponse | null;
  activeSetId: string | null;
  setProgress: FlashcardProgressResponse | null;
  dueQueue: DueFlashcardsResponse | null;
  weakTopics: WeakTopicItem[];
  studyMode: StudyMode;
  includeNewInDue: boolean;
  studyCards: Array<FlashcardResponse | DueFlashcardResponse>;
  currentCard: FlashcardResponse | DueFlashcardResponse | null;
  currentIndex: number;
  isFlipped: boolean;
  showHint: boolean;
  lastReviewResult: FlashcardResponse | null;
  sessionReviews: SessionReviewEntry[];
  documentFilterId: string | null;
  cardTypeFilter: FlashcardType | null;
  difficultyFilter: FlashcardDifficulty | null;
  isLoadingSets: boolean;
  isLoadingSetDetail: boolean;
  isLoadingDue: boolean;
  isGenerating: boolean;
  isSubmittingReview: boolean;
  deletingSetIds: Record<string, boolean>;
  setsError: string | null;
  setDetailError: string | null;
  dueError: string | null;
  generateError: string | null;
  reviewError: string | null;
  setDocumentFilterId: (docId: string | null) => void;
  setCardTypeFilter: (cardType: FlashcardType | null) => void;
  setDifficultyFilter: (difficulty: FlashcardDifficulty | null) => void;
  setStudyMode: (mode: StudyMode) => void;
  setIncludeNewInDue: (includeNew: boolean) => void;
  refreshAll: () => void;
  refreshDueQueue: () => void;
  selectSet: (setId: string) => void;
  startDailyDueReview: () => void;
  toggleFlip: () => void;
  toggleHint: () => void;
  nextCard: () => void;
  prevCard: () => void;
  jumpToCard: (index: number) => void;
  generateStandard: (input: {
    documentId?: string | null;
    topic?: string;
    cardType: FlashcardType;
    difficulty: FlashcardDifficulty;
    numCards: number;
    title?: string;
    topK?: number;
  }) => Promise<FlashcardSetResponse | null>;
  generateAdaptive: (input: {
    topic?: string;
    documentId?: string | null;
    cardType: FlashcardType;
    difficulty?: FlashcardDifficulty | null;
    numCards: number;
  }) => Promise<FlashcardSetResponse | null>;
  cancelGeneration: () => void;
  submitReview: (quality: number) => Promise<FlashcardResponse | null>;
  removeSet: (setId: string) => Promise<boolean>;
  clearGenerateError: () => void;
  clearReviewError: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useFlashcards({
  isAuthenticated,
  isRestoring,
  onFlashcardActivity,
}: UseFlashcardsOptions): UseFlashcardsResult {
  const [flashcardSets, setFlashcardSets] = useState<FlashcardSetSummaryResponse[]>([]);
  const [totalSets, setTotalSets] = useState<number>(0);
  const [activeSetId, setActiveSetId] = useState<string | null>(null);
  const [activeSet, setActiveSet] = useState<FlashcardSetResponse | null>(null);
  const [setProgress, setSetProgress] = useState<FlashcardProgressResponse | null>(null);
  const [dueQueue, setDueQueue] = useState<DueFlashcardsResponse | null>(null);
  const [weakTopics, setWeakTopics] = useState<WeakTopicItem[]>([]);

  const [studyMode, setStudyModeState] = useState<StudyMode>('deck');
  const [includeNewInDue, setIncludeNewInDue] = useState<boolean>(true);
  const [studyState, dispatchStudy] = useReducer(
    flashcardStudyReducer,
    INITIAL_STUDY_STATE,
  );
  const [lastReviewResult, setLastReviewResult] = useState<FlashcardResponse | null>(null);
  const [sessionReviews, setSessionReviews] = useState<SessionReviewEntry[]>([]);

  const [documentFilterId, setDocumentFilterId] = useState<string | null>(null);
  const [cardTypeFilter, setCardTypeFilter] = useState<FlashcardType | null>(null);
  const [difficultyFilter, setDifficultyFilter] =
    useState<FlashcardDifficulty | null>(null);

  const [isLoadingSets, setIsLoadingSets] = useState<boolean>(false);
  const [isLoadingSetDetail, setIsLoadingSetDetail] = useState<boolean>(false);
  const [isLoadingDue, setIsLoadingDue] = useState<boolean>(false);
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [isSubmittingReview, setIsSubmittingReview] = useState<boolean>(false);
  const [deletingSetIds, setDeletingSetIds] = useState<Record<string, boolean>>({});

  const [setsError, setSetsError] = useState<string | null>(null);
  const [setDetailError, setSetDetailError] = useState<string | null>(null);
  const [dueError, setDueError] = useState<string | null>(null);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const [reloadNonce, setReloadNonce] = useState<number>(0);
  const [dueReloadNonce, setDueReloadNonce] = useState<number>(0);

  const flashcardSetsRef = useRef<FlashcardSetSummaryResponse[]>([]);
  flashcardSetsRef.current = flashcardSets;

  const activeSetIdRef = useRef<string | null>(null);
  activeSetIdRef.current = activeSetId;

  const skipNextDeckFetchIdRef = useRef<string | null>(null);
  const onActivityRef = useRef(onFlashcardActivity);
  onActivityRef.current = onFlashcardActivity;

  const generateInFlightRef = useRef<boolean>(false);
  const reviewInFlightRef = useRef<boolean>(false);
  const generateControllerRef = useRef<AbortController | null>(null);
  const setDetailControllerRef = useRef<AbortController | null>(null);

  const refreshAll = useCallback(() => {
    setReloadNonce((n) => n + 1);
    setDueReloadNonce((n) => n + 1);
  }, []);

  const refreshDueQueue = useCallback(() => {
    setDueReloadNonce((n) => n + 1);
  }, []);

  const clearGenerateError = useCallback(() => setGenerateError(null), []);
  const clearReviewError = useCallback(() => setReviewError(null), []);

  const cancelGeneration = useCallback(() => {
    generateControllerRef.current?.abort();
    generateControllerRef.current = null;
    generateInFlightRef.current = false;
    setIsGenerating(false);
  }, []);

  // Load flashcard decks list & weak topics
  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      generateControllerRef.current?.abort();
      if (skipNextDeckFetchIdRef.current === activeSetId) {
      skipNextDeckFetchIdRef.current = null;
      return;
    }

    setDetailControllerRef.current?.abort();
      generateInFlightRef.current = false;
      reviewInFlightRef.current = false;
      setFlashcardSets([]);
      setTotalSets(0);
      setActiveSetId(null);
      setActiveSet(null);
      setSetProgress(null);
      setDueQueue(null);
      setWeakTopics([]);
      setLastReviewResult(null);
      setSessionReviews([]);
      setSetsError(null);
      setSetDetailError(null);
      setDueError(null);
      setGenerateError(null);
      setReviewError(null);
      setIsLoadingSets(false);
      setIsLoadingSetDetail(false);
      setIsLoadingDue(false);
      setIsGenerating(false);
      setIsSubmittingReview(false);
      dispatchStudy({ type: 'RESET' });
      return;
    }

    const controller = new AbortController();
    setIsLoadingSets(true);
    setSetsError(null);

    Promise.all([
      listFlashcardSets(
        {
          document_id: documentFilterId,
          card_type: cardTypeFilter,
          difficulty: difficultyFilter,
          limit: 50,
          offset: 0,
        },
        controller.signal,
      ),
      fetchWeakTopics(
        { document_id: documentFilterId, min_weakness_score: 0.2, limit: 10 },
        controller.signal,
      ).catch(() => ({ total_topics_analyzed: 0, weak_topics: [] })),
    ])
      .then(([listRes, weakRes]) => {
        if (controller.signal.aborted) return;
        setFlashcardSets(listRes.flashcard_sets);
        setTotalSets(listRes.total);
        setWeakTopics(weakRes.weak_topics);

        const currentId = activeSetIdRef.current;
        if (currentId && listRes.flashcard_sets.some((s) => s.id === currentId)) {
          return;
        }
        if (listRes.flashcard_sets.length > 0) {
          setActiveSetId(listRes.flashcard_sets[0].id);
        } else {
          setActiveSetId(null);
          setActiveSet(null);
          setSetProgress(null);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setSetsError(getErrorMessage(err, 'Unable to load flashcard decks.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingSets(false);
        }
      });

    return () => controller.abort();
  }, [
    isAuthenticated,
    isRestoring,
    documentFilterId,
    cardTypeFilter,
    difficultyFilter,
    reloadNonce,
  ]);

  // Load due cards queue
  useEffect(() => {
    if (isRestoring || !isAuthenticated) return;

    const controller = new AbortController();
    setIsLoadingDue(true);
    setDueError(null);

    getDueFlashcards(
      {
        document_id: documentFilterId,
        limit: 100,
        include_new: includeNewInDue,
      },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setDueQueue(res);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setDueError(getErrorMessage(err, 'Unable to load due flashcard queue.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingDue(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, documentFilterId, includeNewInDue, dueReloadNonce]);

  // Load selected deck detail + progress
  useEffect(() => {
    if (!isAuthenticated || isRestoring || !activeSetId) {
      if (!activeSetId) {
        setActiveSet(null);
        setSetProgress(null);
        setSetDetailError(null);
      }
      return;
    }

    if (skipNextDeckFetchIdRef.current === activeSetId) {
      skipNextDeckFetchIdRef.current = null;
      return;
    }

    setDetailControllerRef.current?.abort();
    const controller = new AbortController();
    setDetailControllerRef.current = controller;

    setIsLoadingSetDetail(true);
    setSetDetailError(null);

    Promise.all([
      getFlashcardSet(activeSetId, controller.signal),
      getFlashcardSetProgress(activeSetId, controller.signal),
    ])
      .then(([setDetail, progress]) => {
        if (controller.signal.aborted) return;
        setActiveSet(setDetail);
        setSetProgress(progress);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setActiveSet(null);
        setSetProgress(null);
        setSetDetailError(getErrorMessage(err, 'Unable to load flashcard deck details.'));
      })
      .finally(() => {
        if (setDetailControllerRef.current === controller) {
          setIsLoadingSetDetail(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, activeSetId]);

  useEffect(() => {
    return () => {
      generateControllerRef.current?.abort();
      if (skipNextDeckFetchIdRef.current === activeSetId) {
      skipNextDeckFetchIdRef.current = null;
      return;
    }

    setDetailControllerRef.current?.abort();
    };
  }, []);

  const studyCards = useMemo(() => {
    if (studyMode === 'due_queue') {
      return dueQueue?.cards ?? [];
    }
    return activeSet?.cards ?? [];
  }, [studyMode, dueQueue, activeSet]);

  // Keep index clamped safely if cards count changes without clearing study state needlessly
  useEffect(() => {
    dispatchStudy({ type: 'CLAMP', length: studyCards.length });
  }, [studyCards.length]);

  const currentCard =
    studyCards.length > 0 && studyState.currentIndex < studyCards.length
      ? studyCards[studyState.currentIndex]
      : null;

  const setStudyMode = useCallback((mode: StudyMode) => {
    setStudyModeState(mode);
    setReviewError(null);
    dispatchStudy({ type: 'RESET' });
  }, []);

  const selectSet = useCallback((setId: string) => {
    setStudyModeState('deck');
    setSetDetailError(null);
    setReviewError(null);
    setActiveSetId(setId);
    dispatchStudy({ type: 'RESET' });
  }, []);

  const startDailyDueReview = useCallback(() => {
    setStudyModeState('due_queue');
    setReviewError(null);
    dispatchStudy({ type: 'RESET' });
    setDueReloadNonce((n) => n + 1);
  }, []);

  const toggleFlip = useCallback(() => dispatchStudy({ type: 'TOGGLE_FLIP' }), []);
  const toggleHint = useCallback(() => dispatchStudy({ type: 'TOGGLE_HINT' }), []);
  const nextCard = useCallback(
    () => dispatchStudy({ type: 'NEXT', length: studyCards.length }),
    [studyCards.length],
  );
  const prevCard = useCallback(
    () => dispatchStudy({ type: 'PREV', length: studyCards.length }),
    [studyCards.length],
  );
  const jumpToCard = useCallback(
    (index: number) =>
      dispatchStudy({ type: 'SET_INDEX', index, length: studyCards.length }),
    [studyCards.length],
  );

  const handleGeneratedDeckSuccess = (created: FlashcardSetResponse) => {
    setDetailControllerRef.current?.abort();
    skipNextDeckFetchIdRef.current = created.id;
    setFlashcardSets((prev) => [created, ...prev.filter((s) => s.id !== created.id)]);
    setTotalSets((prev) => prev + 1);
    setActiveSetId(created.id);
    setActiveSet(created);
    setStudyModeState('deck');
    dispatchStudy({ type: 'RESET' });
    setDueReloadNonce((n) => n + 1);
    getFlashcardSetProgress(created.id)
      .then((prog) => setSetProgress(prog))
      .catch(() => {});
  };

  const generateStandard = useCallback(
    async (input: {
      documentId?: string | null;
      topic?: string;
      cardType: FlashcardType;
      difficulty: FlashcardDifficulty;
      numCards: number;
      title?: string;
      topK?: number;
    }): Promise<FlashcardSetResponse | null> => {
      if (!isAuthenticated) {
        setGenerateError('Please sign in to generate flashcards.');
        return null;
      }
      if (generateInFlightRef.current) return null;

      const validation = validateFlashcardGenerateInput(input);
      if (!validation.valid) {
        setGenerateError(validation.error);
        return null;
      }

      const controller = new AbortController();
      generateControllerRef.current = controller;
      generateInFlightRef.current = true;
      setIsGenerating(true);
      setGenerateError(null);

      try {
        const created = await generateFlashcards(validation.payload, controller.signal);
        if (controller.signal.aborted) return null;
        handleGeneratedDeckSuccess(created);
        onActivityRef.current?.();
        return created;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setGenerateError('Flashcard generation cancelled.');
          return null;
        }
        if (controller.signal.aborted) return null;
        setGenerateError(getErrorMessage(err, 'Failed to generate flashcard deck.'));
        return null;
      } finally {
        if (generateControllerRef.current === controller) {
          generateControllerRef.current = null;
        }
        generateInFlightRef.current = false;
        setIsGenerating(false);
      }
    },
    [isAuthenticated],
  );

  const generateAdaptive = useCallback(
    async (input: {
      topic?: string;
      documentId?: string | null;
      cardType: FlashcardType;
      difficulty?: FlashcardDifficulty | null;
      numCards: number;
    }): Promise<FlashcardSetResponse | null> => {
      if (!isAuthenticated) {
        setGenerateError('Please sign in to generate adaptive flashcards.');
        return null;
      }
      if (generateInFlightRef.current) return null;

      const validation = validateAdaptiveFlashcardsInput(input);
      if (!validation.valid) {
        setGenerateError(validation.error);
        return null;
      }

      const controller = new AbortController();
      generateControllerRef.current = controller;
      generateInFlightRef.current = true;
      setIsGenerating(true);
      setGenerateError(null);

      try {
        const created = await generateAdaptiveFlashcards(
          validation.payload,
          controller.signal,
        );
        if (controller.signal.aborted) return null;
        handleGeneratedDeckSuccess(created);
        onActivityRef.current?.();
        return created;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setGenerateError('Adaptive flashcard generation cancelled.');
          return null;
        }
        if (controller.signal.aborted) return null;
        setGenerateError(
          getErrorMessage(err, 'Failed to generate adaptive flashcards.'),
        );
        return null;
      } finally {
        if (generateControllerRef.current === controller) {
          generateControllerRef.current = null;
        }
        generateInFlightRef.current = false;
        setIsGenerating(false);
      }
    },
    [isAuthenticated],
  );

  const submitReview = useCallback(
    async (quality: number): Promise<FlashcardResponse | null> => {
      if (!isAuthenticated || !currentCard) return null;
      if (reviewInFlightRef.current) return null;

      reviewInFlightRef.current = true;
      setIsSubmittingReview(true);
      setReviewError(null);

      try {
        const result = await submitFlashcardReviewWorkflow({
          setId: currentCard.set_id,
          cardId: currentCard.id,
          quality,
          reviewCardFn: reviewFlashcard,
          fetchDueFn: () =>
            getDueFlashcards({
              document_id: documentFilterId,
              limit: 100,
              include_new: includeNewInDue,
            }),
          fetchProgressFn:
            activeSetIdRef.current === currentCard.set_id
              ? getFlashcardSetProgress
              : undefined,
        });

        setLastReviewResult(result.updatedCard);
        setSessionReviews((prev) => [
          {
            card: result.updatedCard,
            quality,
            recordedAt:
              result.updatedCard.last_reviewed_at || new Date().toISOString(),
          },
          ...prev,
        ]);
        setDueQueue(result.dueQueue);
        setActiveSet((prev) => replaceReviewedCardInSet(prev, result.updatedCard));
        if (result.progress && activeSetIdRef.current === currentCard.set_id) {
          setSetProgress(result.progress);
        }

        if (studyMode === 'due_queue') {
          dispatchStudy({
            type: 'SET_INDEX',
            index: studyState.currentIndex,
            length: result.dueQueue.cards.length,
          });
        } else {
          dispatchStudy({
            type: 'NEXT',
            length: activeSet?.cards.length ?? 0,
          });
        }

        onActivityRef.current?.();
        return result.updatedCard;
      } catch (err: unknown) {
        setReviewError(
          getErrorMessage(err, 'Failed to record flashcard SM-2 review.'),
        );
        return null;
      } finally {
        reviewInFlightRef.current = false;
        setIsSubmittingReview(false);
      }
    },
    [
      isAuthenticated,
      currentCard,
      documentFilterId,
      includeNewInDue,
      studyMode,
      studyState.currentIndex,
      activeSet?.cards.length,
    ],
  );

  const removeSet = useCallback(
    async (setId: string): Promise<boolean> => {
      if (!isAuthenticated) return false;
      setSetsError(null);
      setDeletingSetIds((prev) => ({ ...prev, [setId]: true }));
      try {
        await deleteFlashcardSet(setId);
        const remaining = flashcardSetsRef.current.filter((s) => s.id !== setId);
        const nextSetId = remaining.length > 0 ? remaining[0].id : null;
        setFlashcardSets(remaining);
        setTotalSets((prev) => Math.max(0, prev - 1));
        if (activeSetIdRef.current === setId) {
          setActiveSetId(nextSetId);
          if (!nextSetId) {
            setActiveSet(null);
            setSetProgress(null);
          }
        }
        setDueReloadNonce((n) => n + 1);
        onActivityRef.current?.();
        return true;
      } catch (err: unknown) {
        setSetsError(getErrorMessage(err, 'Failed to delete flashcard deck.'));
        return false;
      } finally {
        setDeletingSetIds((prev) => {
          const next = { ...prev };
          delete next[setId];
          return next;
        });
      }
    },
    [isAuthenticated],
  );

  return {
    flashcardSets,
    totalSets,
    activeSet,
    activeSetId,
    setProgress,
    dueQueue,
    weakTopics,
    studyMode,
    includeNewInDue,
    studyCards,
    currentCard,
    currentIndex: studyState.currentIndex,
    isFlipped: studyState.isFlipped,
    showHint: studyState.showHint,
    lastReviewResult,
    sessionReviews,
    documentFilterId,
    cardTypeFilter,
    difficultyFilter,
    isLoadingSets,
    isLoadingSetDetail,
    isLoadingDue,
    isGenerating,
    isSubmittingReview,
    deletingSetIds,
    setsError,
    setDetailError,
    dueError,
    generateError,
    reviewError,
    setDocumentFilterId,
    setCardTypeFilter,
    setDifficultyFilter,
    setStudyMode,
    setIncludeNewInDue,
    refreshAll,
    refreshDueQueue,
    selectSet,
    startDailyDueReview,
    toggleFlip,
    toggleHint,
    nextCard,
    prevCard,
    jumpToCard,
    generateStandard,
    generateAdaptive,
    cancelGeneration,
    submitReview,
    removeSet,
    clearGenerateError,
    clearReviewError,
  };
}

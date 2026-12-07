import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  deleteQuiz,
  fetchAdaptiveOverview,
  fetchWeakTopics,
  generateAdaptivePracticeQuiz,
  generateQuiz,
  getQuiz,
  getQuizAttempt,
  listQuizAttempts,
  listQuizzes,
  submitQuiz,
} from '@/api/quizzes';
import type { QuizDifficulty, QuizQuestionType } from '@/types/analytics';
import type {
  AdaptiveOverviewResponse,
  QuizAttemptDetailResponse,
  QuizAttemptSummaryResponse,
  QuizResponse,
  QuizSummaryResponse,
  WeakTopicItem,
} from '@/types/quizzes';
import {
  buildQuizSubmissionPayload,
  validateAdaptivePracticeInput,
  validateQuizGenerateInput,
} from '@/utils/quizzes';

export interface UseQuizzesOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  onQuizActivity?: () => void;
}

export interface UseQuizzesResult {
  quizzes: QuizSummaryResponse[];
  totalQuizzes: number;
  adaptiveOverview: AdaptiveOverviewResponse | null;
  weakTopics: WeakTopicItem[];
  activeQuiz: QuizResponse | null;
  activeQuizId: string | null;
  answersByQuestionId: Record<string, string>;
  attempts: QuizAttemptSummaryResponse[];
  activeAttempt: QuizAttemptDetailResponse | null;
  documentFilterId: string | null;
  typeFilter: QuizQuestionType | null;
  difficultyFilter: QuizDifficulty | null;
  isLoadingList: boolean;
  isLoadingQuiz: boolean;
  isLoadingAdaptive: boolean;
  isLoadingAttempt: boolean;
  isGenerating: boolean;
  isSubmitting: boolean;
  deletingQuizIds: Record<string, boolean>;
  listError: string | null;
  quizError: string | null;
  generateError: string | null;
  submitError: string | null;
  adaptiveError: string | null;
  setDocumentFilterId: (docId: string | null) => void;
  setTypeFilter: (questionType: QuizQuestionType | null) => void;
  setDifficultyFilter: (difficulty: QuizDifficulty | null) => void;
  refresh: () => void;
  selectQuiz: (quizId: string) => void;
  setAnswer: (questionId: string, answer: string) => void;
  retakeQuiz: () => void;
  viewAttemptDetail: (attemptId: string) => void;
  generateStandard: (input: {
    documentId: string;
    questionType: QuizQuestionType;
    difficulty: QuizDifficulty;
    numQuestions: number;
    topic?: string;
    title?: string;
    topK?: number;
  }) => Promise<QuizResponse | null>;
  generateAdaptive: (input: {
    topic?: string;
    documentId?: string | null;
    questionType: QuizQuestionType;
    difficulty?: QuizDifficulty | null;
    numQuestions: number;
  }) => Promise<QuizResponse | null>;
  cancelGeneration: () => void;
  submitActiveQuiz: () => Promise<QuizAttemptDetailResponse | null>;
  removeQuiz: (quizId: string) => Promise<boolean>;
  clearGenerateError: () => void;
  clearSubmitError: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useQuizzes({
  isAuthenticated,
  isRestoring,
  onQuizActivity,
}: UseQuizzesOptions): UseQuizzesResult {
  const [quizzes, setQuizzes] = useState<QuizSummaryResponse[]>([]);
  const [totalQuizzes, setTotalQuizzes] = useState<number>(0);
  const [adaptiveOverview, setAdaptiveOverview] =
    useState<AdaptiveOverviewResponse | null>(null);
  const [weakTopics, setWeakTopics] = useState<WeakTopicItem[]>([]);

  const [activeQuizId, setActiveQuizId] = useState<string | null>(null);
  const [activeQuiz, setActiveQuiz] = useState<QuizResponse | null>(null);
  const [answersByQuestionId, setAnswersByQuestionId] = useState<Record<string, string>>({});
  const [attempts, setAttempts] = useState<QuizAttemptSummaryResponse[]>([]);
  const [activeAttempt, setActiveAttempt] =
    useState<QuizAttemptDetailResponse | null>(null);

  const [documentFilterId, setDocumentFilterId] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState<QuizQuestionType | null>(null);
  const [difficultyFilter, setDifficultyFilter] = useState<QuizDifficulty | null>(null);

  const [isLoadingList, setIsLoadingList] = useState<boolean>(false);
  const [isLoadingQuiz, setIsLoadingQuiz] = useState<boolean>(false);
  const [isLoadingAdaptive, setIsLoadingAdaptive] = useState<boolean>(false);
  const [isLoadingAttempt, setIsLoadingAttempt] = useState<boolean>(false);
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [deletingQuizIds, setDeletingQuizIds] = useState<Record<string, boolean>>({});

  const [listError, setListError] = useState<string | null>(null);
  const [quizError, setQuizError] = useState<string | null>(null);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [adaptiveError, setAdaptiveError] = useState<string | null>(null);

  const [reloadNonce, setReloadNonce] = useState<number>(0);
  const [adaptiveReloadNonce, setAdaptiveReloadNonce] = useState<number>(0);

  const quizzesRef = useRef<QuizSummaryResponse[]>([]);
  quizzesRef.current = quizzes;

  const activeQuizIdRef = useRef<string | null>(null);
  activeQuizIdRef.current = activeQuizId;

  const skipNextQuizFetchIdRef = useRef<string | null>(null);
  const onQuizActivityRef = useRef(onQuizActivity);
  onQuizActivityRef.current = onQuizActivity;

  const generateInFlightRef = useRef<boolean>(false);
  const submitInFlightRef = useRef<boolean>(false);
  const generateControllerRef = useRef<AbortController | null>(null);
  const quizControllerRef = useRef<AbortController | null>(null);
  const attemptControllerRef = useRef<AbortController | null>(null);

  const refresh = useCallback(() => {
    setReloadNonce((n) => n + 1);
    setAdaptiveReloadNonce((n) => n + 1);
  }, []);

  const clearGenerateError = useCallback(() => setGenerateError(null), []);
  const clearSubmitError = useCallback(() => setSubmitError(null), []);

  const cancelGeneration = useCallback(() => {
    generateControllerRef.current?.abort();
    generateControllerRef.current = null;
    generateInFlightRef.current = false;
    setIsGenerating(false);
  }, []);

  // Load quizzes list
  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      generateControllerRef.current?.abort();
      if (skipNextQuizFetchIdRef.current === activeQuizId) {
      skipNextQuizFetchIdRef.current = null;
      return;
    }

    quizControllerRef.current?.abort();
      attemptControllerRef.current?.abort();
      generateInFlightRef.current = false;
      submitInFlightRef.current = false;
      setQuizzes([]);
      setTotalQuizzes(0);
      setAdaptiveOverview(null);
      setWeakTopics([]);
      setActiveQuizId(null);
      setActiveQuiz(null);
      setAnswersByQuestionId({});
      setAttempts([]);
      setActiveAttempt(null);
      setListError(null);
      setQuizError(null);
      setGenerateError(null);
      setSubmitError(null);
      setAdaptiveError(null);
      setIsLoadingList(false);
      setIsLoadingQuiz(false);
      setIsLoadingAdaptive(false);
      setIsGenerating(false);
      setIsSubmitting(false);
      return;
    }

    const controller = new AbortController();
    setIsLoadingList(true);
    setListError(null);

    listQuizzes(
      {
        document_id: documentFilterId,
        question_type: typeFilter,
        difficulty: difficultyFilter,
        limit: 50,
        offset: 0,
      },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setQuizzes(res.quizzes);
        setTotalQuizzes(res.total);

        const currentId = activeQuizIdRef.current;
        if (currentId && res.quizzes.some((q) => q.id === currentId)) {
          return;
        }
        if (res.quizzes.length > 0) {
          setActiveQuizId(res.quizzes[0].id);
        } else {
          setActiveQuizId(null);
          setActiveQuiz(null);
          setAttempts([]);
          setActiveAttempt(null);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setListError(getErrorMessage(err, 'Unable to load your quizzes.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingList(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, documentFilterId, typeFilter, difficultyFilter, reloadNonce]);

  // Load adaptive overview and weak topics
  useEffect(() => {
    if (isRestoring || !isAuthenticated) return;

    const controller = new AbortController();
    setIsLoadingAdaptive(true);
    setAdaptiveError(null);

    Promise.all([
      fetchAdaptiveOverview(documentFilterId, controller.signal),
      fetchWeakTopics(
        { document_id: documentFilterId, min_weakness_score: 0.2, limit: 15 },
        controller.signal,
      ),
    ])
      .then(([overviewRes, weakRes]) => {
        if (controller.signal.aborted) return;
        setAdaptiveOverview(overviewRes);
        setWeakTopics(weakRes.weak_topics);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setAdaptiveError(
          getErrorMessage(err, 'Unable to load adaptive weak-topic diagnostics.'),
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingAdaptive(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, documentFilterId, adaptiveReloadNonce]);

  // Load full quiz questions and prior attempts when activeQuizId changes
  useEffect(() => {
    if (!isAuthenticated || isRestoring || !activeQuizId) {
      if (!activeQuizId) {
        setActiveQuiz(null);
        setAttempts([]);
        setActiveAttempt(null);
        setQuizError(null);
      }
      return;
    }

    if (skipNextQuizFetchIdRef.current === activeQuizId) {
      skipNextQuizFetchIdRef.current = null;
      return;
    }

    quizControllerRef.current?.abort();
    const controller = new AbortController();
    quizControllerRef.current = controller;

    setIsLoadingQuiz(true);
    setQuizError(null);
    setSubmitError(null);
    setAnswersByQuestionId({});
    setActiveAttempt(null);

    Promise.all([
      getQuiz(activeQuizId, controller.signal),
      listQuizAttempts(activeQuizId, { limit: 20, offset: 0 }, controller.signal),
    ])
      .then(([quizDetail, attemptList]) => {
        if (controller.signal.aborted) return;
        setActiveQuiz(quizDetail);
        setAttempts(attemptList.attempts);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setActiveQuiz(null);
        setAttempts([]);
        setQuizError(getErrorMessage(err, 'Unable to load quiz questions.'));
      })
      .finally(() => {
        if (quizControllerRef.current === controller) {
          setIsLoadingQuiz(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, activeQuizId]);

  useEffect(() => {
    return () => {
      generateControllerRef.current?.abort();
      if (skipNextQuizFetchIdRef.current === activeQuizId) {
      skipNextQuizFetchIdRef.current = null;
      return;
    }

    quizControllerRef.current?.abort();
      attemptControllerRef.current?.abort();
    };
  }, []);

  const selectQuiz = useCallback((quizId: string) => {
    setQuizError(null);
    setSubmitError(null);
    setActiveAttempt(null);
    setActiveQuizId(quizId);
  }, []);

  const setAnswer = useCallback((questionId: string, answer: string) => {
    setAnswersByQuestionId((prev) => ({
      ...prev,
      [questionId]: answer,
    }));
  }, []);

  const retakeQuiz = useCallback(() => {
    setActiveAttempt(null);
    setAnswersByQuestionId({});
    setSubmitError(null);
  }, []);

  const viewAttemptDetail = useCallback(
    (attemptId: string) => {
      if (!isAuthenticated) return;
      attemptControllerRef.current?.abort();
      const controller = new AbortController();
      attemptControllerRef.current = controller;

      setIsLoadingAttempt(true);
      setSubmitError(null);

      getQuizAttempt(attemptId, controller.signal)
        .then((detail) => {
          if (controller.signal.aborted) return;
          setActiveAttempt(detail);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return;
          if (controller.signal.aborted) return;
          setSubmitError(getErrorMessage(err, 'Unable to load graded quiz attempt.'));
        })
        .finally(() => {
          if (attemptControllerRef.current === controller) {
            setIsLoadingAttempt(false);
          }
        });
    },
    [isAuthenticated],
  );

  const handleGeneratedQuizSuccess = (created: QuizResponse) => {
    quizControllerRef.current?.abort();
    skipNextQuizFetchIdRef.current = created.id;
    setQuizzes((prev) => [created, ...prev.filter((q) => q.id !== created.id)]);
    setTotalQuizzes((prev) => prev + 1);
    setActiveQuizId(created.id);
    setActiveQuiz(created);
    setAttempts([]);
    setActiveAttempt(null);
    setAnswersByQuestionId({});
    setSubmitError(null);
  };

  const generateStandard = useCallback(
    async (input: {
      documentId: string;
      questionType: QuizQuestionType;
      difficulty: QuizDifficulty;
      numQuestions: number;
      topic?: string;
      title?: string;
      topK?: number;
    }): Promise<QuizResponse | null> => {
      if (!isAuthenticated) {
        setGenerateError('Please sign in to generate a quiz.');
        return null;
      }
      if (generateInFlightRef.current) return null;

      const validation = validateQuizGenerateInput(input);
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
        const created = await generateQuiz(validation.payload, controller.signal);
        if (controller.signal.aborted) return null;
        handleGeneratedQuizSuccess(created);
        return created;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setGenerateError('Quiz generation cancelled.');
          return null;
        }
        if (controller.signal.aborted) return null;
        setGenerateError(getErrorMessage(err, 'Failed to generate quiz.'));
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
      questionType: QuizQuestionType;
      difficulty?: QuizDifficulty | null;
      numQuestions: number;
    }): Promise<QuizResponse | null> => {
      if (!isAuthenticated) {
        setGenerateError('Please sign in to generate an adaptive practice quiz.');
        return null;
      }
      if (generateInFlightRef.current) return null;

      const validation = validateAdaptivePracticeInput(input);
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
        const created = await generateAdaptivePracticeQuiz(
          validation.payload,
          controller.signal,
        );
        if (controller.signal.aborted) return null;
        handleGeneratedQuizSuccess(created);
        return created;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setGenerateError('Adaptive quiz generation cancelled.');
          return null;
        }
        if (controller.signal.aborted) return null;
        setGenerateError(
          getErrorMessage(err, 'Failed to generate adaptive practice quiz.'),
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

  const submitActiveQuiz = useCallback(async (): Promise<QuizAttemptDetailResponse | null> => {
    if (!isAuthenticated || !activeQuiz) return null;
    if (submitInFlightRef.current) return null;

    const { answers, unansweredCount } = buildQuizSubmissionPayload(
      activeQuiz.questions,
      answersByQuestionId,
    );
    if (unansweredCount > 0) {
      setSubmitError(
        `Please answer all remaining questions (${unansweredCount} unanswered) before submitting.`,
      );
      return null;
    }

    submitInFlightRef.current = true;
    setIsSubmitting(true);
    setSubmitError(null);

    try {
      const graded = await submitQuiz(activeQuiz.id, { answers });
      setActiveAttempt(graded);
      setAttempts((prev) => [
        {
          id: graded.id,
          quiz_id: graded.quiz_id,
          user_id: graded.user_id,
          score: graded.score,
          total_questions: graded.total_questions,
          percentage: graded.percentage,
          submitted_at: graded.submitted_at,
        },
        ...prev.filter((a) => a.id !== graded.id),
      ]);
      setAdaptiveReloadNonce((n) => n + 1);
      onQuizActivityRef.current?.();
      return graded;
    } catch (err: unknown) {
      setSubmitError(getErrorMessage(err, 'Failed to submit quiz answers.'));
      return null;
    } finally {
      submitInFlightRef.current = false;
      setIsSubmitting(false);
    }
  }, [isAuthenticated, activeQuiz, answersByQuestionId]);

  const removeQuiz = useCallback(
    async (quizId: string): Promise<boolean> => {
      if (!isAuthenticated) return false;
      setListError(null);
      setDeletingQuizIds((prev) => ({ ...prev, [quizId]: true }));
      try {
        await deleteQuiz(quizId);
        const remaining = quizzesRef.current.filter((q) => q.id !== quizId);
        const nextQuizId = remaining.length > 0 ? remaining[0].id : null;
        setQuizzes(remaining);
        setTotalQuizzes((prev) => Math.max(0, prev - 1));
        if (activeQuizIdRef.current === quizId) {
          setActiveQuizId(nextQuizId);
          if (!nextQuizId) {
            setActiveQuiz(null);
            setAttempts([]);
            setActiveAttempt(null);
          }
        }
        setAdaptiveReloadNonce((n) => n + 1);
        onQuizActivityRef.current?.();
        return true;
      } catch (err: unknown) {
        setListError(getErrorMessage(err, 'Failed to delete quiz.'));
        return false;
      } finally {
        setDeletingQuizIds((prev) => {
          const next = { ...prev };
          delete next[quizId];
          return next;
        });
      }
    },
    [isAuthenticated],
  );

  return {
    quizzes,
    totalQuizzes,
    adaptiveOverview,
    weakTopics,
    activeQuiz,
    activeQuizId,
    answersByQuestionId,
    attempts,
    activeAttempt,
    documentFilterId,
    typeFilter,
    difficultyFilter,
    isLoadingList,
    isLoadingQuiz,
    isLoadingAdaptive,
    isLoadingAttempt,
    isGenerating,
    isSubmitting,
    deletingQuizIds,
    listError,
    quizError,
    generateError,
    submitError,
    adaptiveError,
    setDocumentFilterId,
    setTypeFilter,
    setDifficultyFilter,
    refresh,
    selectQuiz,
    setAnswer,
    retakeQuiz,
    viewAttemptDetail,
    generateStandard,
    generateAdaptive,
    cancelGeneration,
    submitActiveQuiz,
    removeQuiz,
    clearGenerateError,
    clearSubmitError,
  };
}

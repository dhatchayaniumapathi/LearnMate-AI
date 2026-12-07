import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  askTutor,
  createLearningSession,
  deleteLearningSession,
  getLearningSession,
  listLearningSessions,
  sendLearningSessionMessage,
  updateLearningSession,
} from '@/api/tutor';
import type {
  LearningSessionCreateRequest,
  LearningSessionDetailResponse,
  LearningSessionSummaryResponse,
  LearningSessionUpdateRequest,
  TutorAskResponse,
  TutorPersonalizationContext,
} from '@/types/tutor';
import {
  upsertSessionSummaryFromTurn,
  validateTutorQuestion,
} from '@/utils/tutor';

export type TutorMode = 'session' | 'quick_ask';

export interface UseTutorSessionsOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  onTutorActivity?: () => void;
}

export interface UseTutorSessionsResult {
  mode: TutorMode;
  sessions: LearningSessionSummaryResponse[];
  totalSessions: number;
  activeSession: LearningSessionDetailResponse | null;
  activeSessionId: string | null;
  lastPersonalization: TutorPersonalizationContext | null;
  quickAskTurns: TutorAskResponse[];
  isLoadingSessions: boolean;
  isLoadingDetail: boolean;
  isSending: boolean;
  isCreatingSession: boolean;
  isUpdatingSession: boolean;
  deletingSessionIds: Record<string, boolean>;
  sessionsError: string | null;
  detailError: string | null;
  sendError: string | null;
  setMode: (mode: TutorMode) => void;
  refreshSessions: () => void;
  selectSession: (sessionId: string) => void;
  startNewDraftSession: () => void;
  createSession: (
    payload?: LearningSessionCreateRequest,
  ) => Promise<LearningSessionDetailResponse | null>;
  updateSession: (
    sessionId: string,
    payload: LearningSessionUpdateRequest,
  ) => Promise<LearningSessionDetailResponse | null>;
  removeSession: (sessionId: string) => Promise<boolean>;
  sendQuestion: (
    rawQuestion: string,
    options?: { documentIds?: string[]; topK?: number },
  ) => Promise<boolean>;
  cancelActiveRequest: () => void;
  clearSendError: () => void;
  clearQuickAskHistory: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useTutorSessions({
  isAuthenticated,
  isRestoring,
  onTutorActivity,
}: UseTutorSessionsOptions): UseTutorSessionsResult {
  const [mode, setMode] = useState<TutorMode>('session');
  const [sessions, setSessions] = useState<LearningSessionSummaryResponse[]>([]);
  const [totalSessions, setTotalSessions] = useState<number>(0);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeSession, setActiveSession] =
    useState<LearningSessionDetailResponse | null>(null);
  const [lastPersonalization, setLastPersonalization] =
    useState<TutorPersonalizationContext | null>(null);
  const [quickAskTurns, setQuickAskTurns] = useState<TutorAskResponse[]>([]);

  const [isLoadingSessions, setIsLoadingSessions] = useState<boolean>(false);
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false);
  const [isSending, setIsSending] = useState<boolean>(false);
  const [isCreatingSession, setIsCreatingSession] = useState<boolean>(false);
  const [isUpdatingSession, setIsUpdatingSession] = useState<boolean>(false);
  const [deletingSessionIds, setDeletingSessionIds] = useState<Record<string, boolean>>({});

  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const onTutorActivityRef = useRef(onTutorActivity);
  onTutorActivityRef.current = onTutorActivity;

  const sessionsRef = useRef<LearningSessionSummaryResponse[]>([]);
  sessionsRef.current = sessions;

  const activeSessionIdRef = useRef<string | null>(null);
  activeSessionIdRef.current = activeSessionId;

  const skipNextDetailFetchIdRef = useRef<string | null>(null);
  const sendInFlightRef = useRef<boolean>(false);
  const activeSendControllerRef = useRef<AbortController | null>(null);
  const activeDetailControllerRef = useRef<AbortController | null>(null);

  const clearSendError = useCallback(() => setSendError(null), []);
  const clearQuickAskHistory = useCallback(() => setQuickAskTurns([]), []);

  const refreshSessions = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  const cancelActiveRequest = useCallback(() => {
    activeSendControllerRef.current?.abort();
    activeSendControllerRef.current = null;
    sendInFlightRef.current = false;
    setIsSending(false);
  }, []);

  // Load sessions list when authenticated
  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      activeSendControllerRef.current?.abort();
      activeDetailControllerRef.current?.abort();
      sendInFlightRef.current = false;
      setSessions([]);
      setTotalSessions(0);
      setActiveSessionId(null);
      setActiveSession(null);
      setLastPersonalization(null);
      setQuickAskTurns([]);
      setSessionsError(null);
      setDetailError(null);
      setSendError(null);
      setIsLoadingSessions(false);
      setIsLoadingDetail(false);
      setIsSending(false);
      return;
    }

    const controller = new AbortController();
    setIsLoadingSessions(true);
    setSessionsError(null);

    listLearningSessions({ limit: 50, offset: 0 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setSessions(res.sessions);
        setTotalSessions(res.total);

        const currentId = activeSessionIdRef.current;
        if (currentId && res.sessions.some((s) => s.id === currentId)) {
          return;
        }
        if (res.sessions.length > 0) {
          setActiveSessionId(res.sessions[0].id);
        } else {
          setActiveSessionId(null);
          setActiveSession(null);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setSessionsError(
          getErrorMessage(err, 'Unable to load your learning sessions.'),
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingSessions(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, reloadNonce]);

  // Fetch full history when activeSessionId changes
  useEffect(() => {
    if (!isAuthenticated || isRestoring || !activeSessionId) {
      if (!activeSessionId) {
        setActiveSession(null);
        setDetailError(null);
      }
      return;
    }

    if (skipNextDetailFetchIdRef.current === activeSessionId) {
      skipNextDetailFetchIdRef.current = null;
      return;
    }

    // Avoid re-fetching if detail matches current session & reload wasn't forced
    activeDetailControllerRef.current?.abort();
    const controller = new AbortController();
    activeDetailControllerRef.current = controller;

    setIsLoadingDetail(true);
    setDetailError(null);

    getLearningSession(activeSessionId, controller.signal)
      .then((detail) => {
        if (controller.signal.aborted) return;
        setActiveSession(detail);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setActiveSession(null);
        setDetailError(
          getErrorMessage(err, 'Unable to load conversation history for this session.'),
        );
      })
      .finally(() => {
        if (activeDetailControllerRef.current === controller) {
          setIsLoadingDetail(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, activeSessionId]);

  // Clean up controllers on unmount
  useEffect(() => {
    return () => {
      activeSendControllerRef.current?.abort();
      activeDetailControllerRef.current?.abort();
    };
  }, []);

  const selectSession = useCallback((sessionId: string) => {
    setMode('session');
    setSendError(null);
    setDetailError(null);
    setActiveSessionId(sessionId);
  }, []);

  const startNewDraftSession = useCallback(() => {
    setMode('session');
    setSendError(null);
    setDetailError(null);
    setActiveSessionId(null);
    setActiveSession(null);
  }, []);

  const createSession = useCallback(
    async (
      payload: LearningSessionCreateRequest = {},
    ): Promise<LearningSessionDetailResponse | null> => {
      if (!isAuthenticated) {
        setSendError('Please sign in to create a learning session.');
        return null;
      }
      setIsCreatingSession(true);
      setSendError(null);
      try {
        const created = await createLearningSession(payload);
        activeDetailControllerRef.current?.abort();
        skipNextDetailFetchIdRef.current = created.id;
        setSessions((prev) => [created, ...prev.filter((s) => s.id !== created.id)]);
        setTotalSessions((prev) => prev + 1);
        setActiveSessionId(created.id);
        setActiveSession(created);
        setMode('session');
        return created;
      } catch (err: unknown) {
        setSendError(getErrorMessage(err, 'Failed to create learning session.'));
        return null;
      } finally {
        setIsCreatingSession(false);
      }
    },
    [isAuthenticated],
  );

  const updateSession = useCallback(
    async (
      sessionId: string,
      payload: LearningSessionUpdateRequest,
    ): Promise<LearningSessionDetailResponse | null> => {
      if (!isAuthenticated) return null;
      setIsUpdatingSession(true);
      setSendError(null);
      try {
        const updated = await updateLearningSession(sessionId, payload);
        setSessions((prev) =>
          prev.map((s) => (s.id === sessionId ? { ...s, ...updated } : s)),
        );
        if (activeSessionIdRef.current === sessionId) {
          setActiveSession(updated);
        }
        return updated;
      } catch (err: unknown) {
        setSendError(getErrorMessage(err, 'Failed to update learning session.'));
        return null;
      } finally {
        setIsUpdatingSession(false);
      }
    },
    [isAuthenticated],
  );

  const removeSession = useCallback(
    async (sessionId: string): Promise<boolean> => {
      if (!isAuthenticated) return false;
      setSendError(null);
      setDeletingSessionIds((prev) => ({ ...prev, [sessionId]: true }));
      try {
        await deleteLearningSession(sessionId);
        const remaining = sessionsRef.current.filter((s) => s.id !== sessionId);
        const nextSelected = remaining.length > 0 ? remaining[0].id : null;
        setSessions(remaining);
        setTotalSessions((prev) => Math.max(0, prev - 1));
        if (activeSessionIdRef.current === sessionId) {
          setActiveSessionId(nextSelected);
          if (!nextSelected) {
            setActiveSession(null);
          }
        }
        return true;
      } catch (err: unknown) {
        setSendError(getErrorMessage(err, 'Failed to delete learning session.'));
        return false;
      } finally {
        setDeletingSessionIds((prev) => {
          const next = { ...prev };
          delete next[sessionId];
          return next;
        });
      }
    },
    [isAuthenticated],
  );

  const sendQuestion = useCallback(
    async (
      rawQuestion: string,
      options?: { documentIds?: string[]; topK?: number },
    ): Promise<boolean> => {
      if (!isAuthenticated) {
        setSendError('Please sign in to ask the AI Study Tutor.');
        return false;
      }

      // Duplicate submission guard
      if (sendInFlightRef.current) {
        return false;
      }

      const validation = validateTutorQuestion(rawQuestion);
      if (!validation.valid) {
        setSendError(validation.error);
        return false;
      }

      const cleanQuestion = validation.question;
      const docIds =
        options?.documentIds && options.documentIds.length > 0
          ? options.documentIds
          : null;
      const topK = options?.topK ?? 5;

      const controller = new AbortController();
      activeSendControllerRef.current = controller;
      sendInFlightRef.current = true;
      setIsSending(true);
      setSendError(null);

      try {
        if (mode === 'quick_ask') {
          const reply = await askTutor(
            {
              question: cleanQuestion,
              document_ids: docIds,
              top_k: topK,
            },
            controller.signal,
          );
          if (controller.signal.aborted) return false;
          setQuickAskTurns((prev) => [...prev, reply]);
          setLastPersonalization(reply.personalization);
          onTutorActivityRef.current?.();
          return true;
        }

        // Persistent session mode: auto-create session if none active
        let targetSessionId = activeSessionIdRef.current;
        let createdSession: LearningSessionDetailResponse | null = null;
        if (!targetSessionId) {
          createdSession = await createLearningSession(
            { document_ids: docIds },
            controller.signal,
          );
          if (controller.signal.aborted) return false;
          targetSessionId = createdSession.id;
          activeDetailControllerRef.current?.abort();
          skipNextDetailFetchIdRef.current = createdSession.id;
          setSessions((prev) => [
            createdSession!,
            ...prev.filter((s) => s.id !== createdSession!.id),
          ]);
          setTotalSessions((prev) => prev + 1);
          setActiveSessionId(createdSession.id);
          setActiveSession(createdSession);
        }

        const turn = await sendLearningSessionMessage(
          targetSessionId,
          {
            question: cleanQuestion,
            document_ids: docIds,
            top_k: topK,
          },
          controller.signal,
        );
        if (controller.signal.aborted) return false;

        setLastPersonalization(turn.personalization);
        setSessions((prev) => upsertSessionSummaryFromTurn(prev, turn));
        setActiveSession((prev) => {
          const base = prev && prev.id === turn.session_id ? prev : createdSession;
          if (!base) return prev;
          return {
            ...base,
            title: turn.title,
            message_count: turn.tutor_message.sequence_number,
            last_message_preview: turn.tutor_message.content.slice(0, 120),
            updated_at: turn.tutor_message.created_at,
            messages: [...base.messages, turn.student_message, turn.tutor_message],
          };
        });

        onTutorActivityRef.current?.();
        return true;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setSendError('Request cancelled.');
          return false;
        }
        if (controller.signal.aborted) return false;
        setSendError(
          getErrorMessage(err, 'Failed to get response from the AI Study Tutor.'),
        );
        return false;
      } finally {
        if (activeSendControllerRef.current === controller) {
          activeSendControllerRef.current = null;
        }
        sendInFlightRef.current = false;
        setIsSending(false);
      }
    },
    [isAuthenticated, mode],
  );

  return {
    mode,
    sessions,
    totalSessions,
    activeSession,
    activeSessionId,
    lastPersonalization,
    quickAskTurns,
    isLoadingSessions,
    isLoadingDetail,
    isSending,
    isCreatingSession,
    isUpdatingSession,
    deletingSessionIds,
    sessionsError,
    detailError,
    sendError,
    setMode,
    refreshSessions,
    selectSession,
    startNewDraftSession,
    createSession,
    updateSession,
    removeSession,
    sendQuestion,
    cancelActiveRequest,
    clearSendError,
    clearQuickAskHistory,
  };
}

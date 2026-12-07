import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  createStudyExam,
  deleteStudyExam,
  deleteStudySchedule,
  generateStudySchedule,
  getActiveStudySchedule,
  getStudySchedule,
  listStudyExams,
  listStudySchedules,
  regenerateStudySchedule,
  rescheduleMissedStudyItems,
  updateStudyExam,
  updateStudyScheduleItem,
} from '@/api/planner';
import type {
  MissedRescheduleResponse,
  StudyExamResponse,
  StudyScheduleItemTransition,
  StudyScheduleResponse,
  StudyScheduleSummaryResponse,
  WeekdayKey,
} from '@/types/planner';
import {
  getLocalTodayIsoDate,
  validateExamCreateInput,
  validateScheduleGenerateInput,
  validateTaskUpdateInput,
} from '@/utils/planner';

export interface UseStudyPlannerOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  onPlannerChanged?: () => void;
}

export interface UseStudyPlannerResult {
  exams: StudyExamResponse[];
  schedules: StudyScheduleSummaryResponse[];
  currentSchedule: StudyScheduleResponse | null;
  includeArchivedExams: boolean;
  lastRescheduleSummary: MissedRescheduleResponse | null;
  isLoading: boolean;
  isLoadingSchedule: boolean;
  isCreatingExam: boolean;
  isGeneratingSchedule: boolean;
  isRescheduling: boolean;
  isRegenerating: boolean;
  busyExamIds: Record<string, boolean>;
  busyItemIds: Record<string, boolean>;
  busyScheduleIds: Record<string, boolean>;
  loadError: string | null;
  actionError: string | null;
  setIncludeArchivedExams: (val: boolean) => void;
  refresh: () => void;
  selectSchedule: (scheduleId: string) => void;
  createExam: (input: {
    title: string;
    subject: string;
    examDate: string;
    priorityWeight: number;
    documentIds?: string[];
    topicsText?: string;
  }) => Promise<StudyExamResponse | null>;
  toggleArchiveExam: (exam: StudyExamResponse) => Promise<boolean>;
  removeExam: (examId: string) => Promise<boolean>;
  generateSchedule: (input: {
    title?: string;
    startDate: string;
    endDate: string;
    dailyMinutesDefault?: number | null;
    weekdayOverrides?: Partial<Record<WeekdayKey, number>> | null;
    timezoneName?: string;
    examIds?: string[] | null;
    replaceActive?: boolean;
  }) => Promise<StudyScheduleResponse | null>;
  cancelGeneration: () => void;
  removeSchedule: (scheduleId: string) => Promise<boolean>;
  updateTaskStatus: (
    itemId: string,
    status: StudyScheduleItemTransition,
    notes?: string,
  ) => Promise<boolean>;
  rescheduleMissed: () => Promise<MissedRescheduleResponse | null>;
  regenerateActive: (dailyMinutesOverride?: number | null) => Promise<boolean>;
  clearActionError: () => void;
  clearRescheduleSummary: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useStudyPlanner({
  isAuthenticated,
  isRestoring,
  onPlannerChanged,
}: UseStudyPlannerOptions): UseStudyPlannerResult {
  const [exams, setExams] = useState<StudyExamResponse[]>([]);
  const [schedules, setSchedules] = useState<StudyScheduleSummaryResponse[]>([]);
  const [currentSchedule, setCurrentSchedule] =
    useState<StudyScheduleResponse | null>(null);
  const [includeArchivedExams, setIncludeArchivedExams] = useState<boolean>(false);
  const [lastRescheduleSummary, setLastRescheduleSummary] =
    useState<MissedRescheduleResponse | null>(null);

  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isLoadingSchedule, setIsLoadingSchedule] = useState<boolean>(false);
  const [isCreatingExam, setIsCreatingExam] = useState<boolean>(false);
  const [isGeneratingSchedule, setIsGeneratingSchedule] = useState<boolean>(false);
  const [isRescheduling, setIsRescheduling] = useState<boolean>(false);
  const [isRegenerating, setIsRegenerating] = useState<boolean>(false);

  const [busyExamIds, setBusyExamIds] = useState<Record<string, boolean>>({});
  const [busyItemIds, setBusyItemIds] = useState<Record<string, boolean>>({});
  const [busyScheduleIds, setBusyScheduleIds] = useState<Record<string, boolean>>({});

  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const onPlannerChangedRef = useRef(onPlannerChanged);
  onPlannerChangedRef.current = onPlannerChanged;

  const schedulesRef = useRef<StudyScheduleSummaryResponse[]>([]);
  schedulesRef.current = schedules;

  const currentScheduleRef = useRef<StudyScheduleResponse | null>(null);
  currentScheduleRef.current = currentSchedule;

  const generateInFlightRef = useRef<boolean>(false);
  const examInFlightRef = useRef<boolean>(false);
  const generateControllerRef = useRef<AbortController | null>(null);
  const scheduleControllerRef = useRef<AbortController | null>(null);

  const refresh = useCallback(() => setReloadNonce((n) => n + 1), []);
  const clearActionError = useCallback(() => setActionError(null), []);
  const clearRescheduleSummary = useCallback(() => setLastRescheduleSummary(null), []);

  const cancelGeneration = useCallback(() => {
    generateControllerRef.current?.abort();
    generateControllerRef.current = null;
    generateInFlightRef.current = false;
    setIsGeneratingSchedule(false);
  }, []);

  // Load exams, schedules list, and active schedule
  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      generateControllerRef.current?.abort();
      scheduleControllerRef.current?.abort();
      generateInFlightRef.current = false;
      examInFlightRef.current = false;
      setExams([]);
      setSchedules([]);
      setCurrentSchedule(null);
      setLastRescheduleSummary(null);
      setLoadError(null);
      setActionError(null);
      setIsLoading(false);
      setIsLoadingSchedule(false);
      setIsGeneratingSchedule(false);
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setLoadError(null);

    const todayIso = getLocalTodayIsoDate();

    Promise.all([
      listStudyExams(includeArchivedExams, controller.signal),
      listStudySchedules(controller.signal),
      getActiveStudySchedule(todayIso, controller.signal).catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) {
          return null;
        }
        throw err;
      }),
    ])
      .then(([examsRes, schedulesRes, activeRes]) => {
        if (controller.signal.aborted) return;
        setExams(examsRes.exams);
        setSchedules(schedulesRes.schedules);
        if (activeRes) {
          setCurrentSchedule(activeRes);
        } else if (schedulesRes.schedules.length > 0) {
          // If no active schedule exists (e.g. archived/completed), load newest saved schedule
          return getStudySchedule(
            schedulesRes.schedules[0].id,
            todayIso,
            controller.signal,
          ).then((detail) => {
            if (!controller.signal.aborted) setCurrentSchedule(detail);
          });
        } else {
          setCurrentSchedule(null);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setLoadError(getErrorMessage(err, 'Unable to load study planner data.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, includeArchivedExams, reloadNonce]);

  useEffect(() => {
    return () => {
      generateControllerRef.current?.abort();
      scheduleControllerRef.current?.abort();
    };
  }, []);

  const syncUpdatedSchedule = (updated: StudyScheduleResponse) => {
    setCurrentSchedule(updated);
    setSchedules((prev) => [
      updated,
      ...prev.filter((s) => s.id !== updated.id),
    ]);
  };

  const selectSchedule = useCallback(
    (scheduleId: string) => {
      if (!isAuthenticated) return;
      scheduleControllerRef.current?.abort();
      const controller = new AbortController();
      scheduleControllerRef.current = controller;

      setIsLoadingSchedule(true);
      setActionError(null);

      getStudySchedule(scheduleId, getLocalTodayIsoDate(), controller.signal)
        .then((detail) => {
          if (controller.signal.aborted) return;
          setCurrentSchedule(detail);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return;
          if (controller.signal.aborted) return;
          setActionError(getErrorMessage(err, 'Unable to load selected schedule.'));
        })
        .finally(() => {
          if (scheduleControllerRef.current === controller) {
            setIsLoadingSchedule(false);
          }
        });
    },
    [isAuthenticated],
  );

  const createExam = useCallback(
    async (input: {
      title: string;
      subject: string;
      examDate: string;
      priorityWeight: number;
      documentIds?: string[];
      topicsText?: string;
    }): Promise<StudyExamResponse | null> => {
      if (!isAuthenticated || examInFlightRef.current) return null;

      const validation = validateExamCreateInput(input);
      if (!validation.valid) {
        setActionError(validation.error);
        return null;
      }

      examInFlightRef.current = true;
      setIsCreatingExam(true);
      setActionError(null);

      try {
        const created = await createStudyExam(validation.payload);
        setExams((prev) => [created, ...prev.filter((e) => e.id !== created.id)]);
        return created;
      } catch (err: unknown) {
        setActionError(getErrorMessage(err, 'Failed to create exam target.'));
        return null;
      } finally {
        examInFlightRef.current = false;
        setIsCreatingExam(false);
      }
    },
    [isAuthenticated],
  );

  const toggleArchiveExam = useCallback(
    async (exam: StudyExamResponse): Promise<boolean> => {
      if (!isAuthenticated) return false;
      setActionError(null);
      setBusyExamIds((prev) => ({ ...prev, [exam.id]: true }));
      try {
        const updated = await updateStudyExam(exam.id, {
          is_archived: !exam.is_archived,
        });
        setExams((prev) => {
          if (!includeArchivedExams && updated.is_archived) {
            return prev.filter((e) => e.id !== updated.id);
          }
          return prev.map((e) => (e.id === updated.id ? updated : e));
        });
        return true;
      } catch (err: unknown) {
        setActionError(getErrorMessage(err, 'Failed to update exam target.'));
        return false;
      } finally {
        setBusyExamIds((prev) => {
          const next = { ...prev };
          delete next[exam.id];
          return next;
        });
      }
    },
    [isAuthenticated, includeArchivedExams],
  );

  const removeExam = useCallback(
    async (examId: string): Promise<boolean> => {
      if (!isAuthenticated) return false;
      setActionError(null);
      setBusyExamIds((prev) => ({ ...prev, [examId]: true }));
      try {
        await deleteStudyExam(examId);
        setExams((prev) => prev.filter((e) => e.id !== examId));
        return true;
      } catch (err: unknown) {
        setActionError(getErrorMessage(err, 'Failed to delete exam target.'));
        return false;
      } finally {
        setBusyExamIds((prev) => {
          const next = { ...prev };
          delete next[examId];
          return next;
        });
      }
    },
    [isAuthenticated],
  );

  const generateSchedule = useCallback(
    async (input: {
      title?: string;
      startDate: string;
      endDate: string;
      dailyMinutesDefault?: number | null;
      weekdayOverrides?: Partial<Record<WeekdayKey, number>> | null;
      timezoneName?: string;
      examIds?: string[] | null;
      replaceActive?: boolean;
    }): Promise<StudyScheduleResponse | null> => {
      if (!isAuthenticated) {
        setActionError('Please sign in to generate a study schedule.');
        return null;
      }
      if (generateInFlightRef.current) return null;

      const validation = validateScheduleGenerateInput(input);
      if (!validation.valid) {
        setActionError(validation.error);
        return null;
      }

      const controller = new AbortController();
      generateControllerRef.current = controller;
      generateInFlightRef.current = true;
      setIsGeneratingSchedule(true);
      setActionError(null);
      setLastRescheduleSummary(null);

      try {
        const created = await generateStudySchedule(
          validation.payload,
          controller.signal,
        );
        if (controller.signal.aborted) return null;
        syncUpdatedSchedule(created);
        // Refresh schedule list summaries if replace_active archived older ones
        listStudySchedules()
          .then((res) => setSchedules(res.schedules))
          .catch(() => {});
        onPlannerChangedRef.current?.();
        return created;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setActionError('Schedule generation cancelled.');
          return null;
        }
        if (controller.signal.aborted) return null;
        setActionError(getErrorMessage(err, 'Failed to generate study schedule.'));
        return null;
      } finally {
        if (generateControllerRef.current === controller) {
          generateControllerRef.current = null;
        }
        generateInFlightRef.current = false;
        setIsGeneratingSchedule(false);
      }
    },
    [isAuthenticated],
  );

  const removeSchedule = useCallback(
    async (scheduleId: string): Promise<boolean> => {
      if (!isAuthenticated) return false;
      setActionError(null);
      setBusyScheduleIds((prev) => ({ ...prev, [scheduleId]: true }));
      try {
        await deleteStudySchedule(scheduleId);
        const remaining = schedulesRef.current.filter((s) => s.id !== scheduleId);
        const fallbackId = remaining.length > 0 ? remaining[0].id : null;
        setSchedules(remaining);
        if (currentScheduleRef.current?.id === scheduleId) {
          if (fallbackId) {
            selectSchedule(fallbackId);
          } else {
            setCurrentSchedule(null);
          }
        }
        onPlannerChangedRef.current?.();
        return true;
      } catch (err: unknown) {
        setActionError(getErrorMessage(err, 'Failed to delete study schedule.'));
        return false;
      } finally {
        setBusyScheduleIds((prev) => {
          const next = { ...prev };
          delete next[scheduleId];
          return next;
        });
      }
    },
    [isAuthenticated, selectSchedule],
  );

  const updateTaskStatus = useCallback(
    async (
      itemId: string,
      status: StudyScheduleItemTransition,
      notes?: string,
    ): Promise<boolean> => {
      const schedule = currentScheduleRef.current;
      if (!isAuthenticated || !schedule) return false;

      const validation = validateTaskUpdateInput(status, notes);
      if (!validation.valid) {
        setActionError(validation.error);
        return false;
      }

      setActionError(null);
      setBusyItemIds((prev) => ({ ...prev, [itemId]: true }));
      try {
        const updated = await updateStudyScheduleItem(
          schedule.id,
          itemId,
          validation.payload,
        );
        syncUpdatedSchedule(updated);
        onPlannerChangedRef.current?.();
        return true;
      } catch (err: unknown) {
        setActionError(getErrorMessage(err, 'Failed to update study task status.'));
        return false;
      } finally {
        setBusyItemIds((prev) => {
          const next = { ...prev };
          delete next[itemId];
          return next;
        });
      }
    },
    [isAuthenticated],
  );

  const rescheduleMissed = useCallback(async (): Promise<MissedRescheduleResponse | null> => {
    const schedule = currentScheduleRef.current;
    if (!isAuthenticated || !schedule || isRescheduling) return null;

    setIsRescheduling(true);
    setActionError(null);
    try {
      const res = await rescheduleMissedStudyItems(schedule.id, {
        reference_date: getLocalTodayIsoDate(),
      });
      setLastRescheduleSummary(res);
      syncUpdatedSchedule(res.schedule);
      onPlannerChangedRef.current?.();
      return res;
    } catch (err: unknown) {
      setActionError(getErrorMessage(err, 'Failed to reschedule missed tasks.'));
      return null;
    } finally {
      setIsRescheduling(false);
    }
  }, [isAuthenticated, isRescheduling]);

  const regenerateActive = useCallback(
    async (dailyMinutesOverride?: number | null): Promise<boolean> => {
      const schedule = currentScheduleRef.current;
      if (!isAuthenticated || !schedule || isRegenerating) return false;

      setIsRegenerating(true);
      setActionError(null);
      try {
        const updated = await regenerateStudySchedule(schedule.id, {
          daily_minutes_default: dailyMinutesOverride ?? undefined,
          reference_date: getLocalTodayIsoDate(),
        });
        syncUpdatedSchedule(updated);
        onPlannerChangedRef.current?.();
        return true;
      } catch (err: unknown) {
        setActionError(getErrorMessage(err, 'Failed to regenerate future schedule slots.'));
        return false;
      } finally {
        setIsRegenerating(false);
      }
    },
    [isAuthenticated, isRegenerating],
  );

  return {
    exams,
    schedules,
    currentSchedule,
    includeArchivedExams,
    lastRescheduleSummary,
    isLoading,
    isLoadingSchedule,
    isCreatingExam,
    isGeneratingSchedule,
    isRescheduling,
    isRegenerating,
    busyExamIds,
    busyItemIds,
    busyScheduleIds,
    loadError,
    actionError,
    setIncludeArchivedExams,
    refresh,
    selectSchedule,
    createExam,
    toggleArchiveExam,
    removeExam,
    generateSchedule,
    cancelGeneration,
    removeSchedule,
    updateTaskStatus,
    rescheduleMissed,
    regenerateActive,
    clearActionError,
    clearRescheduleSummary,
  };
}

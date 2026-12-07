import type {
  MissedRescheduleResponse,
  StudyExamCreateRequest,
  StudyExamDeleteResponse,
  StudyExamListResponse,
  StudyExamResponse,
  StudyExamUpdateRequest,
  StudyPlannerActionType,
  StudyScheduleDayResponse,
  StudyScheduleDeleteResponse,
  StudyScheduleGenerateRequest,
  StudyScheduleItemStatus,
  StudyScheduleItemTransition,
  StudyScheduleItemUpdateRequest,
  StudyScheduleListResponse,
  StudyScheduleRegenerateRequest,
  StudyScheduleRescheduleRequest,
  StudyScheduleResponse,
  WeekdayKey,
} from '@/types/planner';
import type { ApiRequestFn } from '@/utils/flashcards';

export const MAX_SCHEDULE_SPAN_DAYS = 90;
export const MAX_PLANNER_TITLE_CHARS = 255;
export const MAX_TASK_NOTES_CHARS = 500;
export const VALID_WEEKDAY_KEYS: readonly WeekdayKey[] = [
  'mon',
  'tue',
  'wed',
  'thu',
  'fri',
  'sat',
  'sun',
];

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function parseIsoCalendarDate(isoDate: string): Date | null {
  if (!ISO_DATE_RE.test(isoDate)) return null;
  const [y, m, d] = isoDate.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (
    dt.getUTCFullYear() !== y ||
    dt.getUTCMonth() !== m - 1 ||
    dt.getUTCDate() !== d
  ) {
    return null;
  }
  return dt;
}

export function getLocalTodayIsoDate(now: Date = new Date()): string {
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

export function addDaysToIsoDate(isoDate: string, days: number): string {
  const parsed = parseIsoCalendarDate(isoDate);
  if (!parsed) return isoDate;
  parsed.setUTCDate(parsed.getUTCDate() + days);
  return parsed.toISOString().slice(0, 10);
}

export function formatCalendarDate(isoDate: string): string {
  const dt = parseIsoCalendarDate(isoDate);
  if (!dt) return isoDate;
  return new Intl.DateTimeFormat('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(dt);
}

export function parseCommaTags(
  raw: string,
  maxItems = 20,
  maxItemLength = 200,
): string[] {
  const entries = (raw || '')
    .split(/[\n,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of entries) {
    const key = item.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(item.slice(0, maxItemLength));
    if (out.length >= maxItems) break;
  }
  return out;
}

export function validateExamCreateInput(input: {
  title: string;
  subject: string;
  examDate: string;
  priorityWeight: number;
  documentIds?: string[];
  topicsText?: string;
}):
  | { valid: true; payload: StudyExamCreateRequest }
  | { valid: false; error: string } {
  const cleanTitle = (input.title || '').trim().replace(/\s+/g, ' ');
  if (!cleanTitle) {
    return { valid: false, error: 'Exam title is required.' };
  }
  if (cleanTitle.length > MAX_PLANNER_TITLE_CHARS) {
    return {
      valid: false,
      error: `Exam title must be ${MAX_PLANNER_TITLE_CHARS} characters or fewer.`,
    };
  }

  const cleanSubject = (input.subject || '').trim().replace(/\s+/g, ' ');
  if (!cleanSubject) {
    return { valid: false, error: 'Exam subject is required.' };
  }
  if (cleanSubject.length > MAX_PLANNER_TITLE_CHARS) {
    return {
      valid: false,
      error: `Subject must be ${MAX_PLANNER_TITLE_CHARS} characters or fewer.`,
    };
  }

  if (!parseIsoCalendarDate((input.examDate || '').trim())) {
    return { valid: false, error: 'Please select a valid exam date (YYYY-MM-DD).' };
  }

  if (
    !Number.isInteger(input.priorityWeight) ||
    input.priorityWeight < 1 ||
    input.priorityWeight > 5
  ) {
    return { valid: false, error: 'Exam priority weight must be between 1 and 5.' };
  }

  const topics = parseCommaTags(input.topicsText || '', 20, 200);
  const docIds =
    input.documentIds && input.documentIds.length > 0
      ? Array.from(new Set(input.documentIds)).slice(0, 20)
      : null;

  return {
    valid: true,
    payload: {
      title: cleanTitle,
      subject: cleanSubject,
      exam_date: input.examDate.trim(),
      priority_weight: input.priorityWeight,
      document_ids: docIds,
      topics,
    },
  };
}

export function validateScheduleGenerateInput(input: {
  title?: string;
  startDate: string;
  endDate: string;
  dailyMinutesDefault?: number | null;
  weekdayOverrides?: Partial<Record<WeekdayKey, number>> | null;
  timezoneName?: string;
  examIds?: string[] | null;
  replaceActive?: boolean;
}):
  | { valid: true; payload: StudyScheduleGenerateRequest }
  | { valid: false; error: string } {
  const startDt = parseIsoCalendarDate((input.startDate || '').trim());
  const endDt = parseIsoCalendarDate((input.endDate || '').trim());

  if (!startDt || !endDt) {
    return { valid: false, error: 'Please provide valid start and end dates.' };
  }

  const diffDays = Math.round((endDt.getTime() - startDt.getTime()) / 86400000) + 1;
  if (diffDays < 1) {
    return { valid: false, error: 'End date must be on or after start date.' };
  }
  if (diffDays > MAX_SCHEDULE_SPAN_DAYS) {
    return {
      valid: false,
      error: `Schedule span cannot exceed ${MAX_SCHEDULE_SPAN_DAYS} days.`,
    };
  }

  const cleanTitle = (input.title || '').trim().replace(/\s+/g, ' ') || null;
  if (cleanTitle && cleanTitle.length > MAX_PLANNER_TITLE_CHARS) {
    return {
      valid: false,
      error: `Schedule title must be ${MAX_PLANNER_TITLE_CHARS} characters or fewer.`,
    };
  }

  if (input.dailyMinutesDefault !== undefined && input.dailyMinutesDefault !== null) {
    if (
      !Number.isInteger(input.dailyMinutesDefault) ||
      input.dailyMinutesDefault < 5 ||
      input.dailyMinutesDefault > 720
    ) {
      return {
        valid: false,
        error: 'Daily study minutes must be between 5 and 720.',
      };
    }
  }

  let cleanedOverrides: Partial<Record<WeekdayKey, number>> | null = null;
  if (input.weekdayOverrides) {
    const entries: Partial<Record<WeekdayKey, number>> = {};
    for (const key of VALID_WEEKDAY_KEYS) {
      const val = input.weekdayOverrides[key];
      if (val === undefined) continue;
      if (!Number.isInteger(val) || (val !== 0 && (val < 5 || val > 720))) {
        return {
          valid: false,
          error: `Weekday override for '${key.toUpperCase()}' must be 0 (rest day) or 5–720 minutes.`,
        };
      }
      entries[key] = val;
    }
    if (Object.keys(entries).length > 0) {
      cleanedOverrides = entries;
    }
  }

  const tz = (input.timezoneName || 'UTC').trim() || 'UTC';
  if (tz.length > 64) {
    return { valid: false, error: 'Timezone identifier is invalid.' };
  }

  const examIds =
    input.examIds && input.examIds.length > 0
      ? Array.from(new Set(input.examIds)).slice(0, 20)
      : null;

  return {
    valid: true,
    payload: {
      title: cleanTitle,
      start_date: input.startDate.trim(),
      end_date: input.endDate.trim(),
      daily_minutes_default: input.dailyMinutesDefault ?? null,
      weekday_minutes_overrides: cleanedOverrides,
      timezone_name: tz,
      exam_ids: examIds,
      replace_active: input.replaceActive ?? true,
    },
  };
}

export function validateTaskUpdateInput(
  status: StudyScheduleItemTransition,
  notes?: string,
):
  | { valid: true; payload: StudyScheduleItemUpdateRequest }
  | { valid: false; error: string } {
  if (status !== 'completed' && status !== 'skipped') {
    return { valid: false, error: 'Task transition must be completed or skipped.' };
  }
  const cleanNotes = (notes || '').trim() || null;
  if (cleanNotes && cleanNotes.length > MAX_TASK_NOTES_CHARS) {
    return {
      valid: false,
      error: `Notes must be ${MAX_TASK_NOTES_CHARS} characters or fewer.`,
    };
  }
  return { valid: true, payload: { status, notes: cleanNotes } };
}

export type ScheduleDayBucket = 'overdue' | 'today' | 'upcoming' | 'completed_past';

export function classifyScheduleDay(
  day: StudyScheduleDayResponse,
  todayIso: string,
): ScheduleDayBucket {
  if (day.plan_date === todayIso) {
    return 'today';
  }
  if (day.plan_date < todayIso) {
    const hasPending = day.items.some((item) => item.status === 'pending');
    return hasPending ? 'overdue' : 'completed_past';
  }
  return 'upcoming';
}

export function formatPlannerActionLabel(actionType: StudyPlannerActionType): string {
  const labels: Record<StudyPlannerActionType, string> = {
    sm2_due_review: 'SM-2 Due Review',
    sm2_upcoming_review: 'SM-2 Scheduled Review',
    complete_existing_quiz: 'Finish Saved Quiz',
    review_existing_flashcards: 'Review Flashcard Deck',
    practice_quiz: 'Adaptive Practice Quiz',
    generate_notes: 'Generate Study Notes',
    tutor_session: 'Start AI Tutor Session',
    resume_tutor_session: 'Resume AI Tutor Session',
    upload_document: 'Upload Course Materials',
  };
  return labels[actionType] || actionType;
}

export function formatTaskStatusLabel(status: StudyScheduleItemStatus): string {
  const labels: Record<StudyScheduleItemStatus, string> = {
    pending: 'Pending',
    completed: 'Completed',
    skipped: 'Skipped',
    rescheduled: 'Rescheduled',
  };
  return labels[status] || status;
}

export type LearnMateNavTab =
  | 'dashboard'
  | 'tutor'
  | 'documents'
  | 'notes'
  | 'quizzes'
  | 'flashcards'
  | 'planner'
  | 'analytics';

export function getPlannerActionTargetTab(
  actionType: StudyPlannerActionType,
): LearnMateNavTab {
  switch (actionType) {
    case 'sm2_due_review':
    case 'sm2_upcoming_review':
    case 'review_existing_flashcards':
      return 'flashcards';
    case 'complete_existing_quiz':
    case 'practice_quiz':
      return 'quizzes';
    case 'generate_notes':
      return 'notes';
    case 'tutor_session':
    case 'resume_tutor_session':
      return 'tutor';
    case 'upload_document':
      return 'documents';
  }
}

export function buildReferenceDateQuery(referenceDate?: string | null): string {
  if (!referenceDate || !referenceDate.trim()) return '';
  return `?${new URLSearchParams({ reference_date: referenceDate.trim() }).toString()}`;
}

export function createPlannerApiHandlers(requestFn: ApiRequestFn) {
  return {
    createExam(payload: StudyExamCreateRequest, signal?: AbortSignal) {
      return requestFn<StudyExamResponse>('/study-planner/exams', {
        method: 'POST',
        body: payload,
        requiresAuth: true,
        signal,
      });
    },

    listExams(includeArchived = false, signal?: AbortSignal) {
      const qs = `?${new URLSearchParams({ include_archived: String(includeArchived) }).toString()}`;
      return requestFn<StudyExamListResponse>(`/study-planner/exams${qs}`, {
        method: 'GET',
        requiresAuth: true,
        signal,
      });
    },

    updateExam(
      examId: string,
      payload: StudyExamUpdateRequest,
      signal?: AbortSignal,
    ) {
      return requestFn<StudyExamResponse>(
        `/study-planner/exams/${encodeURIComponent(examId)}`,
        {
          method: 'PATCH',
          body: payload,
          requiresAuth: true,
          signal,
        },
      );
    },

    deleteExam(examId: string) {
      return requestFn<StudyExamDeleteResponse>(
        `/study-planner/exams/${encodeURIComponent(examId)}`,
        {
          method: 'DELETE',
          requiresAuth: true,
        },
      );
    },

    generateSchedule(
      payload: StudyScheduleGenerateRequest,
      signal?: AbortSignal,
    ) {
      return requestFn<StudyScheduleResponse>('/study-planner/schedules/generate', {
        method: 'POST',
        body: payload,
        requiresAuth: true,
        signal,
      });
    },

    listSchedules(signal?: AbortSignal) {
      return requestFn<StudyScheduleListResponse>('/study-planner/schedules', {
        method: 'GET',
        requiresAuth: true,
        signal,
      });
    },

    getActiveSchedule(referenceDate?: string | null, signal?: AbortSignal) {
      const qs = buildReferenceDateQuery(referenceDate);
      return requestFn<StudyScheduleResponse>(
        `/study-planner/schedules/active${qs}`,
        {
          method: 'GET',
          requiresAuth: true,
          signal,
        },
      );
    },

    getSchedule(
      scheduleId: string,
      referenceDate?: string | null,
      signal?: AbortSignal,
    ) {
      const qs = buildReferenceDateQuery(referenceDate);
      return requestFn<StudyScheduleResponse>(
        `/study-planner/schedules/${encodeURIComponent(scheduleId)}${qs}`,
        {
          method: 'GET',
          requiresAuth: true,
          signal,
        },
      );
    },

    deleteSchedule(scheduleId: string) {
      return requestFn<StudyScheduleDeleteResponse>(
        `/study-planner/schedules/${encodeURIComponent(scheduleId)}`,
        {
          method: 'DELETE',
          requiresAuth: true,
        },
      );
    },

    updateScheduleItem(
      scheduleId: string,
      itemId: string,
      payload: StudyScheduleItemUpdateRequest,
    ) {
      return requestFn<StudyScheduleResponse>(
        `/study-planner/schedules/${encodeURIComponent(scheduleId)}/items/${encodeURIComponent(itemId)}`,
        {
          method: 'PATCH',
          body: payload,
          requiresAuth: true,
        },
      );
    },

    rescheduleMissed(
      scheduleId: string,
      payload?: StudyScheduleRescheduleRequest,
    ) {
      return requestFn<MissedRescheduleResponse>(
        `/study-planner/schedules/${encodeURIComponent(scheduleId)}/reschedule-missed`,
        {
          method: 'POST',
          body: payload ?? {},
          requiresAuth: true,
        },
      );
    },

    regenerateSchedule(
      scheduleId: string,
      payload?: StudyScheduleRegenerateRequest,
    ) {
      return requestFn<StudyScheduleResponse>(
        `/study-planner/schedules/${encodeURIComponent(scheduleId)}/regenerate`,
        {
          method: 'POST',
          body: payload ?? {},
          requiresAuth: true,
        },
      );
    },
  };
}

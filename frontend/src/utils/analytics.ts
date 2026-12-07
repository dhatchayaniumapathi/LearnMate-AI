import type {
  AnalyticsDocumentsResponse,
  AnalyticsOverviewResponse,
  AnalyticsQueryParams,
  AnalyticsTopicsQueryParams,
  AnalyticsTopicsResponse,
  AnalyticsTrendsResponse,
  DailyStudyActivityPoint,
} from '@/types/analytics';

/**
 * Resolve the browser's IANA timezone when available, falling back to UTC.
 */
export function resolveClientTimezone(): string {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (typeof tz === 'string' && tz.trim().length > 0 && tz.trim().length <= 64) {
      return tz.trim();
    }
  } catch {
    // Fallback to UTC when Intl timezone resolution is unavailable
  }
  return 'UTC';
}

/**
 * Build deterministic URL query strings omitting undefined/null/empty fields.
 */
export function buildAnalyticsQueryString(
  params?: AnalyticsQueryParams | AnalyticsTopicsQueryParams,
): string {
  if (!params) return '';
  const search = new URLSearchParams();

  if ('window_days' in params && typeof params.window_days === 'number') {
    search.set('window_days', String(params.window_days));
  }
  if ('limit' in params && typeof params.limit === 'number') {
    search.set('limit', String(params.limit));
  }
  if (typeof params.timezone_name === 'string' && params.timezone_name.trim()) {
    search.set('timezone_name', params.timezone_name.trim());
  }
  if (typeof params.document_id === 'string' && params.document_id.trim()) {
    search.set('document_id', params.document_id.trim());
  }
  if (typeof params.reference_date === 'string' && params.reference_date.trim()) {
    search.set('reference_date', params.reference_date.trim());
  }

  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  return `${value.toFixed(digits)}%`;
}

export function formatAccuracyDelta(delta: number | null | undefined): {
  label: string;
  tone: 'positive' | 'negative' | 'neutral';
} {
  if (delta === null || delta === undefined || Number.isNaN(delta)) {
    return { label: 'No prior baseline yet', tone: 'neutral' };
  }
  const rounded = Number(delta.toFixed(1));
  if (rounded > 0) {
    return { label: `+${rounded.toFixed(1)} pts vs prior period`, tone: 'positive' };
  }
  if (rounded < 0) {
    return { label: `${rounded.toFixed(1)} pts vs prior period`, tone: 'negative' };
  }
  return { label: '0.0 pts vs prior period', tone: 'neutral' };
}

export function formatShortDate(isoDate: string): string {
  const parts = isoDate.split('-');
  if (parts.length !== 3) return isoDate;
  const year = Number(parts[0]);
  const month = Number(parts[1]);
  const day = Number(parts[2]);
  if (!year || !month || !day) return isoDate;
  const dt = new Date(Date.UTC(year, month - 1, day));
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(dt);
}

export function formatCategoryLabel(category: string): string {
  const normalized = category.trim().toLowerCase();
  const mapped: Record<string, string> = {
    mcq: 'Multiple Choice',
    true_false: 'True / False',
    short_answer: 'Short Answer',
    easy: 'Easy',
    medium: 'Medium',
    hard: 'Hard',
  };
  return mapped[normalized] || category.replace(/_/g, ' ');
}

/**
 * Compute a single normalized engagement score per calendar day for activity bar height.
 */
export function computeDailyActivityScore(point: DailyStudyActivityPoint): number {
  return (
    point.quiz_attempts_count * 3 +
    point.tutor_questions_count * 2 +
    point.cards_last_reviewed_count +
    point.notes_created_count * 2 +
    Math.round(point.planner_completed_minutes / 15)
  );
}

/**
 * True when an authenticated student has zero study activity across all tracked subsystems.
 */
export function isOverviewEmpty(
  overview: AnalyticsOverviewResponse,
  trends?: AnalyticsTrendsResponse | null,
  topics?: AnalyticsTopicsResponse | null,
  documents?: AnalyticsDocumentsResponse | null,
): boolean {
  const hasOverviewActivity =
    overview.quiz_summary.total_attempts > 0 ||
    overview.flashcard_sm2_summary.total_cards > 0 ||
    overview.topic_summary.total_topics > 0 ||
    overview.engagement_summary.tutor_sessions_count > 0 ||
    overview.engagement_summary.notes_count > 0 ||
    overview.engagement_summary.documents_indexed_count > 0 ||
    overview.planner_summary.total_schedules > 0;

  if (hasOverviewActivity) return false;
  if (topics && topics.total_topics > 0) return false;
  if (documents && documents.total_documents > 0) return false;
  if (trends && trends.quiz_score_history.length > 0) return false;
  return true;
}

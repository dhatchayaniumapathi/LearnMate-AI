import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildAnalyticsQueryString,
  computeDailyActivityScore,
  formatAccuracyDelta,
  formatCategoryLabel,
  formatPercent,
  formatShortDate,
  isOverviewEmpty,
  resolveClientTimezone,
} from '../src/utils/analytics.ts';
import type { AnalyticsOverviewResponse } from '../src/types/analytics.ts';

function makeEmptyOverview(): AnalyticsOverviewResponse {
  return {
    window_days: 30,
    timezone_name: 'UTC',
    reference_date: '2026-12-05',
    document_id: null,
    profile_found: false,
    daily_study_goal_minutes: 30,
    quiz_summary: {
      total_attempts: 0,
      attempts_in_window: 0,
      questions_answered: 0,
      questions_correct: 0,
      overall_accuracy: null,
      recent_accuracy: null,
      accuracy_delta: null,
      by_difficulty: [],
      by_question_type: [],
    },
    flashcard_sm2_summary: {
      total_cards: 0,
      new_cards: 0,
      learning_cards: 0,
      known_cards: 0,
      known_rate_pct: 0,
      due_now: 0,
      overdue_now: 0,
      average_ease_factor: null,
      average_interval_days: null,
      ease_distribution: { hard: 0, moderate: 0, easy: 0 },
    },
    topic_summary: {
      total_topics: 0,
      weak_count: 0,
      moderate_count: 0,
      strong_count: 0,
    },
    engagement_summary: {
      current_streak_days: 0,
      longest_streak_days: 0,
      active_days_in_window: 0,
      goal_hit_days_in_window: 0,
      tutor_sessions_count: 0,
      tutor_questions_count: 0,
      insufficient_context_count: 0,
      insufficient_context_rate_pct: null,
      notes_count: 0,
      documents_indexed_count: 0,
    },
    planner_summary: {
      active_schedule_id: null,
      total_schedules: 0,
      planned_minutes_in_window: 0,
      completed_minutes_in_window: 0,
      adherence_percentage: null,
      completed_items_in_window: 0,
      skipped_items_in_window: 0,
      missed_items_count: 0,
    },
  };
}

test('buildAnalyticsQueryString omits null/empty parameters and preserves valid filters', () => {
  assert.equal(buildAnalyticsQueryString(undefined), '');
  assert.equal(
    buildAnalyticsQueryString({
      window_days: 30,
      timezone_name: 'Asia/Kolkata',
      document_id: null,
      reference_date: '',
    }),
    '?window_days=30&timezone_name=Asia%2FKolkata',
  );
  assert.equal(
    buildAnalyticsQueryString({
      document_id: '11111111-1111-1111-1111-111111111111',
      limit: 20,
      timezone_name: 'UTC',
    }),
    '?limit=20&timezone_name=UTC&document_id=11111111-1111-1111-1111-111111111111',
  );
});

test('formatters format percentages, deltas, short dates, and categories safely', () => {
  assert.equal(formatPercent(null, 1), '—');
  assert.equal(formatPercent(84.26, 1), '84.3%');
  assert.deepEqual(formatAccuracyDelta(null), {
    label: 'No prior baseline yet',
    tone: 'neutral',
  });
  assert.deepEqual(formatAccuracyDelta(6.5), {
    label: '+6.5 pts vs prior period',
    tone: 'positive',
  });
  assert.deepEqual(formatAccuracyDelta(-3.2), {
    label: '-3.2 pts vs prior period',
    tone: 'negative',
  });
  assert.equal(formatShortDate('2026-12-05'), 'Dec 5');
  assert.equal(formatCategoryLabel('short_answer'), 'Short Answer');
  assert.equal(formatCategoryLabel('true_false'), 'True / False');
});

test('isOverviewEmpty detects empty users vs users with study activity', () => {
  const empty = makeEmptyOverview();
  assert.equal(isOverviewEmpty(empty), true);

  const active = makeEmptyOverview();
  active.quiz_summary.total_attempts = 1;
  assert.equal(isOverviewEmpty(active), false);
});

test('computeDailyActivityScore and resolveClientTimezone produce valid outputs', () => {
  const score = computeDailyActivityScore({
    activity_date: '2026-12-05',
    quiz_attempts_count: 1,
    avg_quiz_percentage: 80,
    tutor_questions_count: 2,
    cards_last_reviewed_count: 5,
    notes_created_count: 1,
    planner_completed_minutes: 30,
    is_active_day: true,
  });
  assert.equal(score, 16);
  const tz = resolveClientTimezone();
  assert.ok(tz.length > 0 && tz.length <= 64);
});

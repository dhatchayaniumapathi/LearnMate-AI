import {
  Activity,
  Bot,
  CalendarCheck,
  CheckCircle2,
  Files,
  Flame,
  HelpCircle,
  Layers,
} from 'lucide-react';
import type { AnalyticsOverviewResponse, QuizCategoryBreakdown } from '@/types/analytics';
import {
  formatAccuracyDelta,
  formatCategoryLabel,
  formatPercent,
} from '@/utils/analytics';

interface AnalyticsOverviewSectionProps {
  overview: AnalyticsOverviewResponse;
}

function CategoryBreakdownList({
  title,
  items,
}: {
  title: string;
  items: QuizCategoryBreakdown[];
}) {
  return (
    <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
      <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-4">
        {title}
      </h4>
      {items.length === 0 ? (
        <p className="text-xs text-slate-400 py-4 text-center">
          No quiz attempts recorded in this breakdown yet.
        </p>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <div key={item.category} className="space-y-1.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-700">
                  {formatCategoryLabel(item.category)}
                </span>
                <span className="text-slate-500">
                  <span className="font-bold text-slate-800">
                    {item.accuracy_percentage.toFixed(1)}%
                  </span>{' '}
                  ({item.questions_correct}/{item.questions_answered} • {item.attempts_count}{' '}
                  {item.attempts_count === 1 ? 'attempt' : 'attempts'})
                </span>
              </div>
              <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                <div
                  className="h-full rounded-full bg-brand-600 transition-all duration-300"
                  style={{ width: `${Math.min(100, Math.max(0, item.accuracy_percentage))}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function AnalyticsOverviewSection({ overview }: AnalyticsOverviewSectionProps) {
  const { quiz_summary, flashcard_sm2_summary, engagement_summary, planner_summary } = overview;
  const deltaInfo = formatAccuracyDelta(quiz_summary.accuracy_delta);

  const easeTotal =
    flashcard_sm2_summary.ease_distribution.hard +
    flashcard_sm2_summary.ease_distribution.moderate +
    flashcard_sm2_summary.ease_distribution.easy;

  return (
    <section aria-labelledby="analytics-overview-heading" className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3
            id="analytics-overview-heading"
            className="text-sm font-bold text-slate-900 flex items-center gap-2"
          >
            <Activity className="h-4 w-4 text-brand-600" />
            Overview
          </h3>
          <p className="text-xs text-slate-400">
            Last {overview.window_days} days • Daily goal {overview.daily_study_goal_minutes} min
            {!overview.profile_found ? ' (default goal)' : ''}
          </p>
        </div>
      </div>

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {/* Streak & Consistency */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium text-slate-400">Study Streak</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">
                {engagement_summary.current_streak_days}{' '}
                {engagement_summary.current_streak_days === 1 ? 'Day' : 'Days'}
              </p>
            </div>
            <div className="h-10 w-10 rounded-xl bg-amber-50 text-amber-500 flex items-center justify-center">
              <Flame className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
            <span>Best: {engagement_summary.longest_streak_days}d</span>
            <span>
              {engagement_summary.active_days_in_window} active •{' '}
              {engagement_summary.goal_hit_days_in_window} goal hits
            </span>
          </div>
        </div>

        {/* Quiz Accuracy */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium text-slate-400">Quiz Accuracy</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">
                {formatPercent(quiz_summary.overall_accuracy, 1)}
              </p>
            </div>
            <div className="h-10 w-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
              <HelpCircle className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between gap-2 text-[11px]">
            <span
              className={
                deltaInfo.tone === 'positive'
                  ? 'text-emerald-600 font-semibold'
                  : deltaInfo.tone === 'negative'
                    ? 'text-rose-600 font-semibold'
                    : 'text-slate-400'
              }
            >
              {deltaInfo.label}
            </span>
            <span className="text-slate-500 shrink-0">
              {quiz_summary.attempts_in_window} attempts
            </span>
          </div>
        </div>

        {/* SM-2 Retention */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium text-slate-400">SM-2 Cards Due</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">
                {flashcard_sm2_summary.due_now} Cards
              </p>
            </div>
            <div className="h-10 w-10 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center">
              <Layers className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
            <span className={flashcard_sm2_summary.overdue_now > 0 ? 'text-amber-600 font-semibold' : ''}>
              {flashcard_sm2_summary.overdue_now} overdue
            </span>
            <span>
              {flashcard_sm2_summary.known_cards}/{flashcard_sm2_summary.total_cards} known (
              {flashcard_sm2_summary.known_rate_pct.toFixed(0)}%)
            </span>
          </div>
        </div>

        {/* Planner Adherence */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium text-slate-400">Planner Adherence</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">
                {formatPercent(planner_summary.adherence_percentage, 0)}
              </p>
            </div>
            <div className="h-10 w-10 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
              <CalendarCheck className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
            <span>
              {planner_summary.completed_minutes_in_window}/{planner_summary.planned_minutes_in_window} min
            </span>
            <span>
              {planner_summary.completed_items_in_window} done • {planner_summary.missed_items_count} missed
            </span>
          </div>
        </div>
      </div>

      {/* SM-2 Ease & Engagement Strip */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              SM-2 Retention & Ease Distribution
            </h4>
            <span className="text-[11px] text-slate-500">
              Avg EF:{' '}
              <strong className="text-slate-800">
                {flashcard_sm2_summary.average_ease_factor !== null
                  ? flashcard_sm2_summary.average_ease_factor.toFixed(2)
                  : '—'}
              </strong>{' '}
              • Avg Interval:{' '}
              <strong className="text-slate-800">
                {flashcard_sm2_summary.average_interval_days !== null
                  ? `${flashcard_sm2_summary.average_interval_days.toFixed(1)}d`
                  : '—'}
              </strong>
            </span>
          </div>

          {easeTotal === 0 ? (
            <p className="text-xs text-slate-400 py-2">
              No flashcards generated or reviewed yet.
            </p>
          ) : (
            <>
              <div className="h-3 rounded-full bg-slate-100 overflow-hidden flex">
                <div
                  className="bg-rose-500"
                  style={{
                    width: `${(flashcard_sm2_summary.ease_distribution.hard / easeTotal) * 100}%`,
                  }}
                  title={`Hard (<1.8): ${flashcard_sm2_summary.ease_distribution.hard}`}
                />
                <div
                  className="bg-amber-400"
                  style={{
                    width: `${(flashcard_sm2_summary.ease_distribution.moderate / easeTotal) * 100}%`,
                  }}
                  title={`Moderate (1.8-2.39): ${flashcard_sm2_summary.ease_distribution.moderate}`}
                />
                <div
                  className="bg-emerald-500"
                  style={{
                    width: `${(flashcard_sm2_summary.ease_distribution.easy / easeTotal) * 100}%`,
                  }}
                  title={`Easy (>=2.4): ${flashcard_sm2_summary.ease_distribution.easy}`}
                />
              </div>
              <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-rose-500" />
                  Hard (&lt;1.8): <strong>{flashcard_sm2_summary.ease_distribution.hard}</strong>
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
                  Moderate: <strong>{flashcard_sm2_summary.ease_distribution.moderate}</strong>
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
                  Easy (&ge;2.4): <strong>{flashcard_sm2_summary.ease_distribution.easy}</strong>
                </span>
                <span className="ml-auto text-slate-400">
                  New {flashcard_sm2_summary.new_cards} • Learning {flashcard_sm2_summary.learning_cards}
                </span>
              </div>
            </>
          )}
        </div>

        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-3">
            Tutor, Notes & Document Grounding
          </h4>
          <div className="grid grid-cols-3 gap-3 text-center">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-center gap-1 text-[11px] text-slate-400">
                <Bot className="h-3.5 w-3.5 text-indigo-500" />
                Tutor Qs
              </div>
              <p className="text-lg font-bold text-slate-900 mt-1">
                {engagement_summary.tutor_questions_count}
              </p>
              <p className="text-[10px] text-slate-400">
                {engagement_summary.tutor_sessions_count} sessions
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-center gap-1 text-[11px] text-slate-400">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                Notes Created
              </div>
              <p className="text-lg font-bold text-slate-900 mt-1">
                {engagement_summary.notes_count}
              </p>
              <p className="text-[10px] text-slate-400">
                {engagement_summary.insufficient_context_rate_pct !== null
                  ? `${engagement_summary.insufficient_context_rate_pct.toFixed(0)}% low-ctx`
                  : 'Grounded'}
              </p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
              <div className="flex items-center justify-center gap-1 text-[11px] text-slate-400">
                <Files className="h-3.5 w-3.5 text-brand-500" />
                Indexed Docs
              </div>
              <p className="text-lg font-bold text-slate-900 mt-1">
                {engagement_summary.documents_indexed_count}
              </p>
              <p className="text-[10px] text-slate-400">Ready for RAG</p>
            </div>
          </div>
        </div>
      </div>

      {/* Quiz Accuracy Breakdowns */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <CategoryBreakdownList
          title="Quiz Accuracy by Difficulty"
          items={quiz_summary.by_difficulty}
        />
        <CategoryBreakdownList
          title="Quiz Accuracy by Question Format"
          items={quiz_summary.by_question_type}
        />
      </div>
    </section>
  );
}

import { CalendarClock, LineChart, TrendingUp } from 'lucide-react';
import type { AnalyticsTrendsResponse } from '@/types/analytics';
import {
  computeDailyActivityScore,
  formatCategoryLabel,
  formatShortDate,
} from '@/utils/analytics';

interface AnalyticsTrendsSectionProps {
  trends: AnalyticsTrendsResponse;
}

export function AnalyticsTrendsSection({ trends }: AnalyticsTrendsSectionProps) {
  const { daily_activity, quiz_score_history, upcoming_sm2_forecast } = trends;

  const activityScores = daily_activity.map((point) => ({
    point,
    score: computeDailyActivityScore(point),
  }));
  const maxActivityScore = Math.max(
    1,
    ...activityScores.map((entry) => entry.score),
  );
  const hasAnyActivity = activityScores.some(
    (entry) => entry.point.is_active_day || entry.score > 0,
  );

  const maxForecastTotal = Math.max(
    1,
    ...upcoming_sm2_forecast.map((pt) => pt.due_count + pt.overdue_carried_count),
  );
  const totalForecastDue = upcoming_sm2_forecast.reduce(
    (acc, pt) => acc + pt.due_count + pt.overdue_carried_count,
    0,
  );

  // Build SVG polyline points for chronological quiz scores
  const recentQuizzes = quiz_score_history.slice(-12);
  const svgWidth = 360;
  const svgHeight = 110;
  const padX = 16;
  const padY = 12;
  const plotW = svgWidth - padX * 2;
  const plotH = svgHeight - padY * 2;

  const scoreCoords = recentQuizzes.map((pt, idx) => {
    const x =
      recentQuizzes.length === 1
        ? svgWidth / 2
        : padX + (idx / (recentQuizzes.length - 1)) * plotW;
    const clampedPct = Math.min(100, Math.max(0, pt.percentage));
    const y = padY + ((100 - clampedPct) / 100) * plotH;
    return { x, y, pt };
  });

  const polylinePoints = scoreCoords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');

  return (
    <section aria-labelledby="analytics-trends-heading" className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3
            id="analytics-trends-heading"
            className="text-sm font-bold text-slate-900 flex items-center gap-2"
          >
            <TrendingUp className="h-4 w-4 text-brand-600" />
            Trends &amp; Forecast
          </h3>
          <p className="text-xs text-slate-400">
            {formatShortDate(trends.start_date)} – {formatShortDate(trends.end_date)} ({trends.timezone_name})
          </p>
        </div>
      </div>

      {/* Daily Activity Heatmap / Bar Timeline */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Daily Study Activity
            </h4>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Combines quiz attempts, tutor Q&amp;A, flashcard reviews, notes, and planner minutes
            </p>
          </div>
          <span className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-slate-100 text-slate-600">
            {daily_activity.filter((d) => d.is_active_day).length} / {daily_activity.length} active days
          </span>
        </div>

        {!hasAnyActivity ? (
          <div className="py-8 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
            <p className="text-xs font-semibold text-slate-600">
              No study activity recorded in this {trends.window_days}-day window
            </p>
            <p className="text-[11px] text-slate-400 mt-1">
              Complete a quiz, review flashcards, ask the AI tutor, or log planner minutes to populate daily bars.
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            <div
              className="h-28 flex items-end gap-1 pt-2"
              role="img"
              aria-label="Daily study activity bar chart"
            >
              {activityScores.map(({ point, score }) => {
                const heightPct =
                  score > 0
                    ? Math.max(14, Math.round((score / maxActivityScore) * 100))
                    : point.is_active_day
                      ? 14
                      : 6;
                const tooltip = [
                  `${point.activity_date}`,
                  `Quizzes: ${point.quiz_attempts_count}`,
                  `Tutor Qs: ${point.tutor_questions_count}`,
                  `Cards: ${point.cards_last_reviewed_count}`,
                  `Notes: ${point.notes_created_count}`,
                  `Planner: ${point.planner_completed_minutes}m`,
                ].join(' | ');

                return (
                  <div
                    key={point.activity_date}
                    title={tooltip}
                    className="flex-1 min-w-[4px] h-full flex items-end"
                  >
                    <div
                      className={`w-full rounded-t transition-colors ${
                        point.is_active_day
                          ? 'bg-brand-600 hover:bg-brand-700'
                          : 'bg-slate-200 hover:bg-slate-300'
                      }`}
                      style={{ height: `${heightPct}%` }}
                    />
                  </div>
                );
              })}
            </div>
            <div className="flex items-center justify-between text-[10px] text-slate-400">
              <span>{formatShortDate(trends.start_date)}</span>
              <span>{formatShortDate(trends.end_date)}</span>
            </div>
          </div>
        )}
      </div>

      {/* Quiz Score History + 7-Day SM-2 Forecast */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Quiz Score History */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <LineChart className="h-3.5 w-3.5 text-emerald-600" />
              Quiz Score History
            </h4>
            <span className="text-[11px] text-slate-400">
              {quiz_score_history.length}{' '}
              {quiz_score_history.length === 1 ? 'attempt' : 'attempts'}
            </span>
          </div>

          {recentQuizzes.length === 0 ? (
            <div className="py-8 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
              <p className="text-xs font-semibold text-slate-600">No quiz attempts yet</p>
              <p className="text-[11px] text-slate-400 mt-1">
                Submit a practice quiz to track score progression over time.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="rounded-xl bg-slate-50/80 border border-slate-100 p-3">
                <svg
                  viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                  className="w-full h-28 overflow-visible"
                  role="img"
                  aria-label="Quiz score history trend line"
                >
                  {[0, 50, 100].map((pct) => {
                    const y = padY + ((100 - pct) / 100) * plotH;
                    return (
                      <g key={pct}>
                        <line
                          x1={padX}
                          y1={y}
                          x2={svgWidth - padX}
                          y2={y}
                          stroke="#e2e8f0"
                          strokeDasharray="3 3"
                          strokeWidth="1"
                        />
                        <text x={0} y={y + 3} fontSize="9" fill="#94a3b8">
                          {pct}%
                        </text>
                      </g>
                    );
                  })}
                  {scoreCoords.length > 1 && (
                    <polyline
                      fill="none"
                      stroke="#026fc6"
                      strokeWidth="2.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={polylinePoints}
                    />
                  )}
                  {scoreCoords.map(({ x, y, pt }) => (
                    <circle
                      key={pt.attempt_id}
                      cx={x}
                      cy={y}
                      r="4"
                      fill="#026fc6"
                      stroke="#ffffff"
                      strokeWidth="1.5"
                    >
                      <title>
                        {pt.quiz_title}: {pt.percentage.toFixed(1)}% ({pt.score}/{pt.total_questions})
                      </title>
                    </circle>
                  ))}
                </svg>
              </div>

              <div className="space-y-2 max-h-44 overflow-y-auto pr-1">
                {recentQuizzes
                  .slice()
                  .reverse()
                  .slice(0, 5)
                  .map((attempt) => (
                    <div
                      key={attempt.attempt_id}
                      className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-xs"
                    >
                      <div className="min-w-0">
                        <p className="font-semibold text-slate-800 truncate">
                          {attempt.quiz_title}
                        </p>
                        <p className="text-[11px] text-slate-400 truncate">
                          {attempt.topic || 'General'} • {formatCategoryLabel(attempt.difficulty)} •{' '}
                          {formatCategoryLabel(attempt.question_type)}
                        </p>
                      </div>
                      <span className="shrink-0 font-bold text-slate-800 px-2 py-1 rounded-lg bg-white border border-slate-200">
                        {attempt.percentage.toFixed(0)}% ({attempt.score}/{attempt.total_questions})
                      </span>
                    </div>
                  ))}
              </div>
            </div>
          )}
        </div>

        {/* Upcoming 7-Day SM-2 Forecast */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <CalendarClock className="h-3.5 w-3.5 text-indigo-600" />
              7-Day SM-2 Review Forecast
            </h4>
            <span className="text-[11px] text-slate-400">
              {totalForecastDue} total due
            </span>
          </div>

          {upcoming_sm2_forecast.length === 0 || totalForecastDue === 0 ? (
            <div className="py-8 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
              <p className="text-xs font-semibold text-slate-600">
                No SM-2 flashcard reviews scheduled over the next 7 days
              </p>
              <p className="text-[11px] text-slate-400 mt-1">
                Generate a flashcard deck or review cards to see upcoming spaced-repetition workload.
              </p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {upcoming_sm2_forecast.map((day, idx) => {
                const total = day.due_count + day.overdue_carried_count;
                const dueWidth = (day.due_count / maxForecastTotal) * 100;
                const overdueWidth = (day.overdue_carried_count / maxForecastTotal) * 100;
                return (
                  <div key={day.forecast_date} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-700">
                        {idx === 0 ? `Today (${formatShortDate(day.forecast_date)})` : formatShortDate(day.forecast_date)}
                      </span>
                      <span className="text-[11px] text-slate-500">
                        <strong className="text-slate-800">{total}</strong>{' '}
                        {total === 1 ? 'card' : 'cards'}
                        {day.overdue_carried_count > 0
                          ? ` (${day.overdue_carried_count} overdue)`
                          : ''}
                      </span>
                    </div>
                    <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden flex">
                      {day.overdue_carried_count > 0 && (
                        <div
                          className="bg-amber-500"
                          style={{ width: `${overdueWidth}%` }}
                          title={`Overdue carried: ${day.overdue_carried_count}`}
                        />
                      )}
                      {day.due_count > 0 && (
                        <div
                          className="bg-indigo-500"
                          style={{ width: `${dueWidth}%` }}
                          title={`Scheduled due: ${day.due_count}`}
                        />
                      )}
                    </div>
                  </div>
                );
              })}
              <div className="flex items-center gap-4 pt-2 text-[11px] text-slate-500">
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-indigo-500" /> Scheduled Due
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Overdue Carried
                </span>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

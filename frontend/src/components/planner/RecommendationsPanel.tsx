import {
  AlertCircle,
  ArrowUpRight,
  Clock,
  Compass,
  Loader2,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import type { UseRecommendationsResult } from '@/hooks/useRecommendations';
import type { DocumentResponse } from '@/types/documents';
import type { LearnMateNavTab } from '@/utils/planner';
import { formatExplanationStyle, formatLearningDifficulty } from '@/utils/tutor';
import {
  formatPriorityLabel,
  formatRecommendationActionLabel,
  getRecommendationTargetTab,
} from '@/utils/recommendations';

interface RecommendationsPanelProps {
  recommendationsState: UseRecommendationsResult;
  documents: DocumentResponse[];
  onOpenTab?: (tab: LearnMateNavTab) => void;
}

const PRIORITY_BADGES = {
  high: 'bg-rose-50 text-rose-700 border-rose-200',
  medium: 'bg-amber-50 text-amber-700 border-amber-200',
  low: 'bg-slate-100 text-slate-600 border-slate-200',
} as const;

export function RecommendationsPanel({
  recommendationsState,
  documents,
  onOpenTab,
}: RecommendationsPanelProps) {
  const {
    nextSteps,
    dailyPlan,
    documentId,
    availableMinutes,
    isLoading,
    error,
    setDocumentId,
    setAvailableMinutes,
    refresh,
  } = recommendationsState;

  return (
    <div className="space-y-6">
      {/* Controls & Preference Snapshot */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Compass className="h-4 w-4 text-brand-600" />
            Personalized Learning Recommendations
          </h3>
          {nextSteps && (
            <p className="text-[11px] text-slate-400 mt-0.5">
              Goal: {nextSteps.daily_study_goal_minutes} min/day • Style:{' '}
              {formatExplanationStyle(nextSteps.preferred_explanation_style)} • Level:{' '}
              {formatLearningDifficulty(nextSteps.preferred_difficulty)} ({nextSteps.preferred_language})
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Scope recommendations by document"
            value={documentId ?? ''}
            onChange={(e) => setDocumentId(e.target.value || null)}
            className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 max-w-[210px]"
          >
            <option value="">All Course Documents</option>
            {documents.map((doc) => (
              <option key={doc.id} value={doc.id}>
                {doc.original_filename}
              </option>
            ))}
          </select>

          <select
            aria-label="Daily study plan budget minutes"
            value={availableMinutes ?? ''}
            onChange={(e) =>
              setAvailableMinutes(e.target.value ? Number(e.target.value) : null)
            }
            className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5"
          >
            <option value="">Profile Goal Budget</option>
            {[15, 30, 45, 60, 90, 120].map((mins) => (
              <option key={mins} value={mins}>
                {mins} min budget
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={refresh}
            disabled={isLoading}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-slate-200 hover:border-brand-500 text-xs font-semibold text-slate-700 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Distinct Loading / Error / Data States */}
      {isLoading && !nextSteps ? (
        <div className="bg-white rounded-2xl border border-slate-200/80 p-10 text-center space-y-2" aria-busy="true">
          <Loader2 className="h-6 w-6 text-brand-600 animate-spin mx-auto" />
          <p className="text-xs text-slate-500">Analyzing weak topics and pending tasks...</p>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="bg-rose-50 border border-rose-200 rounded-2xl p-5 flex items-center justify-between gap-3 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>Recommendations unavailable: {error}</span>
          </div>
          <button
            type="button"
            onClick={refresh}
            className="px-3.5 py-1.5 rounded-lg bg-rose-600 text-white font-semibold"
          >
            Retry
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Next-Step Ranked Recommendations */}
          <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Prioritized Next Steps ({nextSteps?.total_recommendations ?? 0})
              </h4>
            </div>

            {!nextSteps || nextSteps.recommendations.length === 0 ? (
              <div className="py-8 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
                <Sparkles className="h-6 w-6 text-slate-300 mx-auto mb-2" />
                <p className="text-xs font-semibold text-slate-700">
                  No next-step recommendations returned
                </p>
                <p className="text-[11px] text-slate-400 mt-1">
                  All tracked tasks in this scope are currently caught up.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {nextSteps.recommendations.map((rec, idx) => {
                  const targetTab = getRecommendationTargetTab(rec.action_type);
                  return (
                    <div
                      key={`${rec.action_type}_${rec.existing_resource_id || idx}`}
                      className="p-4 rounded-xl bg-slate-50/70 border border-slate-200/80 space-y-2"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${PRIORITY_BADGES[rec.priority]}`}
                            >
                              {formatPriorityLabel(rec.priority)} (Score{' '}
                              {rec.priority_score.toFixed(0)})
                            </span>
                            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100">
                              {formatRecommendationActionLabel(rec.action_type)}
                            </span>
                          </div>
                          <p className="text-xs font-bold text-slate-900">{rec.title}</p>
                        </div>

                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-1 rounded-lg bg-white border border-slate-200 text-slate-600 shrink-0">
                          <Clock className="h-3 w-3 text-slate-400" />
                          {rec.estimated_minutes}m
                        </span>
                      </div>

                      <p className="text-[11px] text-slate-600 leading-relaxed">{rec.reason}</p>

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-slate-400">
                        <span>
                          {rec.source_filename ? `Doc: ${rec.source_filename}` : ''}
                          {rec.source_filename && rec.topic ? ' • ' : ''}
                          {rec.topic ? `Topic: ${rec.topic}` : ''}
                        </span>
                        {onOpenTab && (
                          <button
                            type="button"
                            onClick={() => onOpenTab(targetTab)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-[11px] font-semibold"
                          >
                            <span>Go to Module</span>
                            <ArrowUpRight className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Time-Budgeted Daily Study Plan */}
          <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-3">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Suggested Daily Queue
              </h4>
              {dailyPlan && (
                <p className="text-[11px] text-slate-400 mt-0.5">
                  {dailyPlan.total_estimated_minutes} / {dailyPlan.target_minutes} min budgeted (
                  {dailyPlan.total_steps} steps)
                </p>
              )}
            </div>

            {!dailyPlan || dailyPlan.steps.length === 0 ? (
              <p className="text-xs text-slate-400 py-4 text-center">
                No queued steps for this budget.
              </p>
            ) : (
              <div className="space-y-2.5">
                {dailyPlan.steps.map((step, idx) => (
                  <div
                    key={`plan_${step.action_type}_${idx}`}
                    className="p-3 rounded-xl bg-slate-50 border border-slate-100 flex items-start justify-between gap-2.5"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-bold text-slate-800">
                        {idx + 1}. {step.title}
                      </p>
                      <p className="text-[11px] text-slate-500 mt-0.5 line-clamp-2">
                        {step.reason}
                      </p>
                    </div>
                    <span className="shrink-0 text-[11px] font-bold text-indigo-700 px-2 py-0.5 rounded bg-indigo-50 border border-indigo-100">
                      {step.estimated_minutes}m
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

import {
  AlertCircle,
  BarChart3,
  Globe,
  Loader2,
  LogIn,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { AnalyticsOverviewSection } from '@/components/analytics/AnalyticsOverviewSection';
import { AnalyticsTopicsSection } from '@/components/analytics/AnalyticsTopicsSection';
import { AnalyticsTrendsSection } from '@/components/analytics/AnalyticsTrendsSection';
import type { AnalyticsWindowDays, UseAnalyticsResult } from '@/hooks/useAnalytics';
import { isOverviewEmpty } from '@/utils/analytics';

interface PerformanceAnalyticsViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  analytics: UseAnalyticsResult;
  onRequestSignIn: () => void;
}

const WINDOW_OPTIONS: AnalyticsWindowDays[] = [7, 30, 90];

export function PerformanceAnalyticsView({
  isAuthenticated,
  isRestoring,
  analytics,
  onRequestSignIn,
}: PerformanceAnalyticsViewProps) {
  const {
    overview,
    trends,
    topics,
    documents,
    windowDays,
    documentId,
    timezoneName,
    isLoading,
    error,
    setWindowDays,
    setDocumentId,
    refresh,
  } = analytics;

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-brand-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">Verifying authenticated access to analytics</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto mb-4">
          <BarChart3 className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to view your Learning Analytics
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Performance analytics aggregate your quiz accuracy, SM-2 spaced repetition schedule,
          topic mastery scores, study streaks, and course document progress privately per account.
        </p>
        <button
          type="button"
          onClick={onRequestSignIn}
          className="mt-5 inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold transition-colors shadow-sm"
        >
          <LogIn className="h-4 w-4" />
          <span>Sign In to Continue</span>
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Filter & Refresh Controls Bar */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-slate-100 p-1">
            {WINDOW_OPTIONS.map((days) => {
              const active = windowDays === days;
              return (
                <button
                  key={days}
                  type="button"
                  onClick={() => setWindowDays(days)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                    active
                      ? 'bg-white text-brand-700 shadow-sm'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {days}d
                </button>
              );
            })}
          </div>

          <select
            aria-label="Filter analytics by document"
            value={documentId ?? ''}
            onChange={(e) => setDocumentId(e.target.value || null)}
            className="text-xs font-medium text-slate-700 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500 max-w-[240px]"
          >
            <option value="">All Course Documents</option>
            {documents?.documents.map((doc) => (
              <option key={doc.document_id} value={doc.document_id}>
                {doc.filename}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-50 border border-slate-200 text-[11px] text-slate-500">
            <Globe className="h-3.5 w-3.5 text-slate-400" />
            {overview?.timezone_name || timezoneName}
          </span>
          <button
            type="button"
            onClick={refresh}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-xs font-semibold text-slate-700 transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Loading State */}
      {isLoading && !overview && (
        <div className="space-y-4" aria-busy="true" aria-label="Loading analytics">
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            {[0, 1, 2, 3].map((idx) => (
              <div
                key={idx}
                className="h-32 rounded-2xl bg-white border border-slate-200/80 p-5 animate-pulse space-y-3"
              >
                <div className="h-3 w-24 rounded bg-slate-200" />
                <div className="h-7 w-20 rounded bg-slate-200" />
                <div className="h-3 w-36 rounded bg-slate-100" />
              </div>
            ))}
          </div>
          <div className="h-52 rounded-2xl bg-white border border-slate-200/80 p-5 animate-pulse" />
        </div>
      )}

      {/* Error State (zero mock fallback) */}
      {error && (
        <div
          role="alert"
          className="bg-rose-50 border border-rose-200 rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4 text-rose-800"
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" />
            <div>
              <p className="text-xs font-bold">Unable to load performance analytics</p>
              <p className="text-xs text-rose-700 mt-0.5">{error}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={refresh}
            className="px-3.5 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold transition-colors"
          >
            Retry
          </button>
        </div>
      )}

      {/* Empty Analytics Callout (authenticated user with zero study history) */}
      {!error && overview && isOverviewEmpty(overview, trends, topics, documents) && (
        <div className="bg-brand-50/70 border border-brand-200/80 rounded-2xl p-5 flex items-start gap-3">
          <Sparkles className="h-5 w-5 text-brand-600 shrink-0 mt-0.5" />
          <div>
            <p className="text-xs font-bold text-slate-900">
              Your analytics workspace is ready
            </p>
            <p className="text-xs text-slate-600 mt-1">
              You have not recorded any quizzes, flashcard reviews, tutor sessions, or study plans
              yet. All zero metrics below reflect your live account state.
            </p>
          </div>
        </div>
      )}

      {/* Authenticated Overview, Trends & Topics Sections */}
      {!error && overview && <AnalyticsOverviewSection overview={overview} />}
      {!error && trends && <AnalyticsTrendsSection trends={trends} />}
      {!error && overview && topics && (
        <AnalyticsTopicsSection
          topicSummary={overview.topic_summary}
          topics={topics}
          documents={documents}
        />
      )}
    </div>
  );
}

import { useState } from 'react';
import { Calendar, Compass, Loader2, LogIn, UserCheck } from 'lucide-react';
import { LearningProfilePanel } from '@/components/planner/LearningProfilePanel';
import { RecommendationsPanel } from '@/components/planner/RecommendationsPanel';
import { StudyPlanView } from '@/components/planner/StudyPlanView';
import { useLearningProfile } from '@/hooks/useLearningProfile';
import { useRecommendations } from '@/hooks/useRecommendations';
import { useStudyPlanner } from '@/hooks/useStudyPlanner';
import type { AnalyticsOverviewResponse } from '@/types/analytics';
import type { DocumentResponse } from '@/types/documents';
import type { LearnMateNavTab } from '@/utils/planner';

interface PlannerWorkspaceViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  documents: DocumentResponse[];
  analyticsOverview: AnalyticsOverviewResponse | null;
  onRequestSignIn: () => void;
  onOpenTab?: (tab: LearnMateNavTab) => void;
  onPlannerActivity?: () => void;
}

type PlannerSubTab = 'schedule' | 'recommendations' | 'profile';

export function PlannerWorkspaceView({
  isAuthenticated,
  isRestoring,
  documents,
  analyticsOverview,
  onRequestSignIn,
  onOpenTab,
  onPlannerActivity,
}: PlannerWorkspaceViewProps) {
  const [subTab, setSubTab] = useState<PlannerSubTab>('schedule');
  const [recsSyncNonce, setRecsSyncNonce] = useState<number>(0);

  const notifyRelatedDataChanged = () => {
    setRecsSyncNonce((n) => n + 1);
    onPlannerActivity?.();
  };

  const planner = useStudyPlanner({
    isAuthenticated,
    isRestoring,
    onPlannerChanged: notifyRelatedDataChanged,
  });

  const recommendationsState = useRecommendations({
    isAuthenticated,
    isRestoring,
    refreshSignal: recsSyncNonce,
  });

  const profileState = useLearningProfile({
    isAuthenticated,
    isRestoring,
    onProfileChanged: notifyRelatedDataChanged,
  });

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-indigo-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">
          Verifying access to your Study Planner &amp; Learning Profile
        </p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center mx-auto mb-4">
          <Calendar className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to open your Smart Study Planner &amp; Learning Profile
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Build multi-day exam schedules, review prioritized study recommendations grounded in weak
          topics, and customize your learning goals and daily study budget.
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

  const defaultDailyMinutes =
    profileState.profile?.daily_study_goal_minutes ??
    analyticsOverview?.daily_study_goal_minutes ??
    30;

  const missedCount = planner.currentSchedule?.missed_items_count ?? 0;
  const recsCount = recommendationsState.nextSteps?.total_recommendations ?? 0;

  return (
    <div className="space-y-6">
      {/* Sub-navigation Tabs */}
      <div className="bg-white p-2 rounded-2xl border border-slate-200/80 shadow-sm flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setSubTab('schedule')}
          className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
            subTab === 'schedule'
              ? 'bg-indigo-600 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Calendar className="h-4 w-4" />
          <span>Multi-Day Schedule &amp; Exams</span>
          {missedCount > 0 && (
            <span className="px-1.5 py-0.5 rounded-full bg-amber-400 text-slate-900 text-[10px] font-bold">
              {missedCount} missed
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setSubTab('recommendations')}
          className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
            subTab === 'recommendations'
              ? 'bg-brand-600 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Compass className="h-4 w-4" />
          <span>Recommendations</span>
          {recsCount > 0 && (
            <span
              className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                subTab === 'recommendations'
                  ? 'bg-white/20 text-white'
                  : 'bg-slate-100 text-slate-700'
              }`}
            >
              {recsCount}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setSubTab('profile')}
          className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
            subTab === 'profile'
              ? 'bg-emerald-600 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <UserCheck className="h-4 w-4" />
          <span>Learning Profile &amp; Insights</span>
        </button>
      </div>

      {subTab === 'schedule' ? (
        <StudyPlanView
          planner={planner}
          documents={documents}
          defaultDailyMinutes={defaultDailyMinutes}
          onOpenTab={onOpenTab}
        />
      ) : subTab === 'recommendations' ? (
        <RecommendationsPanel
          recommendationsState={recommendationsState}
          documents={documents}
          onOpenTab={onOpenTab}
        />
      ) : (
        <LearningProfilePanel
          profileState={profileState}
          analyticsOverview={analyticsOverview}
        />
      )}
    </div>
  );
}

import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Save,
  Target,
  Trash2,
  UserCheck,
  X,
} from 'lucide-react';
import type { UseLearningProfileResult } from '@/hooks/useLearningProfile';
import type { AnalyticsOverviewResponse } from '@/types/analytics';
import type { ExplanationStyle, LearningDifficulty } from '@/types/tutor';
import {
  EXPLANATION_STYLE_OPTIONS,
  LEARNING_DIFFICULTY_OPTIONS,
} from '@/utils/learningProfile';

interface LearningProfilePanelProps {
  profileState: UseLearningProfileResult;
  analyticsOverview: AnalyticsOverviewResponse | null;
}

export function LearningProfilePanel({
  profileState,
  analyticsOverview,
}: LearningProfilePanelProps) {
  const {
    profile,
    adaptiveOverview,
    profileMissing,
    isLoading,
    isSaving,
    isDeleting,
    loadError,
    saveError,
    saveSuccessMessage,
    refresh,
    saveProfile,
    removeProfile,
    clearSaveMessages,
  } = profileState;

  const [explanationStyle, setExplanationStyle] =
    useState<ExplanationStyle>('simple');
  const [difficulty, setDifficulty] = useState<LearningDifficulty>('intermediate');
  const [dailyGoalMinutes, setDailyGoalMinutes] = useState<number>(30);
  const [preferredLanguage, setPreferredLanguage] = useState<string>('English');
  const [learningGoalsText, setLearningGoalsText] = useState<string>('');
  const [subjectsText, setSubjectsText] = useState<string>('');
  const [confirmDelete, setConfirmDelete] = useState<boolean>(false);

  // Sync form inputs cleanly when profile is loaded/updated
  useEffect(() => {
    if (profile) {
      setExplanationStyle(profile.preferred_explanation_style);
      setDifficulty(profile.preferred_difficulty);
      setDailyGoalMinutes(profile.daily_study_goal_minutes);
      setPreferredLanguage(profile.preferred_language);
      setLearningGoalsText(profile.learning_goals.join(', '));
      setSubjectsText(profile.subjects_of_interest.join(', '));
    } else if (adaptiveOverview) {
      setExplanationStyle(adaptiveOverview.preferred_explanation_style);
      setDifficulty(adaptiveOverview.preferred_difficulty);
      setPreferredLanguage(adaptiveOverview.preferred_language);
      if (analyticsOverview) {
        setDailyGoalMinutes(analyticsOverview.daily_study_goal_minutes);
      }
      setLearningGoalsText('');
      setSubjectsText('');
    }
  }, [profile, adaptiveOverview, analyticsOverview]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await saveProfile({
      explanationStyle,
      difficulty,
      dailyStudyGoalMinutes: dailyGoalMinutes,
      learningGoalsText,
      subjectsText,
      preferredLanguage,
    });
  };

  if (isLoading && !profile && !adaptiveOverview) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 p-10 text-center space-y-2" aria-busy="true">
        <Loader2 className="h-6 w-6 text-brand-600 animate-spin mx-auto" />
        <p className="text-xs text-slate-500">Loading your learning profile and mastery insights...</p>
      </div>
    );
  }

  if (loadError) {
    return (
      <div
        role="alert"
        className="bg-rose-50 border border-rose-200 rounded-2xl p-5 flex items-center justify-between gap-3 text-xs text-rose-800"
      >
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
          <span>{loadError}</span>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="px-3.5 py-1.5 rounded-lg bg-rose-600 text-white font-semibold"
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      {/* Learning Profile Preferences Form */}
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100">
          <div>
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <UserCheck className="h-4 w-4 text-brand-600" />
              {profileMissing
                ? 'Create Student Learning Profile'
                : 'Learning Profile & Study Preferences'}
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Personalizes your AI Study Tutor, adaptive difficulty, recommendations, and study planner goals
            </p>
          </div>

          <button
            type="button"
            onClick={refresh}
            disabled={isLoading}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Preferred Explanation Style
            </label>
            <select
              aria-label="Preferred explanation style"
              value={explanationStyle}
              onChange={(e) => setExplanationStyle(e.target.value as ExplanationStyle)}
              disabled={isSaving}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            >
              {EXPLANATION_STYLE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Preferred Difficulty Tier
            </label>
            <select
              aria-label="Preferred difficulty level"
              value={difficulty}
              onChange={(e) => setDifficulty(e.target.value as LearningDifficulty)}
              disabled={isSaving}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            >
              {LEARNING_DIFFICULTY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Daily Study Goal (5–720 minutes)
            </label>
            <input
              type="number"
              min={5}
              max={720}
              value={dailyGoalMinutes}
              onChange={(e) => setDailyGoalMinutes(Number(e.target.value))}
              disabled={isSaving}
              aria-label="Daily study goal minutes"
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Preferred Study Language
            </label>
            <input
              type="text"
              minLength={2}
              maxLength={50}
              value={preferredLanguage}
              onChange={(e) => setPreferredLanguage(e.target.value)}
              disabled={isSaving}
              aria-label="Preferred study language"
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            />
          </div>
        </div>

        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            Learning Goals (comma-separated, max 20)
          </label>
          <input
            type="text"
            value={learningGoalsText}
            onChange={(e) => setLearningGoalsText(e.target.value)}
            disabled={isSaving}
            placeholder="e.g., Master Distributed Systems, Score 90% on Finals"
            className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          />
        </div>

        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            Subjects of Interest (comma-separated, max 20)
          </label>
          <input
            type="text"
            value={subjectsText}
            onChange={(e) => setSubjectsText(e.target.value)}
            disabled={isSaving}
            placeholder="e.g., Operating Systems, Molecular Biology"
            className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          />
        </div>

        {saveError && (
          <div
            role="alert"
            className="p-3 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-2 text-xs text-rose-800"
          >
            <span>{saveError}</span>
            <button type="button" onClick={clearSaveMessages} className="p-0.5">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {saveSuccessMessage && (
          <div
            role="status"
            className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between gap-2 text-xs text-emerald-800"
          >
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              {saveSuccessMessage}
            </span>
            <button type="button" onClick={clearSaveMessages} className="p-0.5">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          {profile ? (
            confirmDelete ? (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={isDeleting}
                  onClick={() =>
                    void removeProfile().then((ok) => {
                      if (ok) setConfirmDelete(false);
                    })
                  }
                  className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold"
                >
                  {isDeleting ? 'Deleting...' : 'Confirm Delete Profile'}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmDelete(false)}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="inline-flex items-center gap-1 text-xs font-semibold text-rose-600 hover:text-rose-700"
              >
                <Trash2 className="h-3.5 w-3.5" />
                <span>Delete Profile</span>
              </button>
            )
          ) : (
            <span className="text-[11px] text-slate-400">
              No saved profile yet; saving will persist your personalized preferences.
            </span>
          )}

          <button
            type="submit"
            disabled={isSaving}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold shadow-sm disabled:opacity-50"
          >
            {isSaving ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Save className="h-3.5 w-3.5" />
            )}
            <span>{profileMissing ? 'Create Profile' : 'Save Preferences'}</span>
          </button>
        </div>
      </form>

      {/* Adaptive Learning Mastery & Progress Insights (Reusing Adaptive Overview + Shared Analytics) */}
      <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-4">
        <div>
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Target className="h-4 w-4 text-emerald-600" />
            Mastery &amp; Learning Insights
          </h3>
          <p className="text-[11px] text-slate-400 mt-0.5">
            Live strengths, weak areas, and study consistency from adaptive diagnostics
          </p>
        </div>

        {adaptiveOverview ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2.5 text-center">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                <p className="text-lg font-bold text-slate-900">
                  {adaptiveOverview.overall_quiz_accuracy !== null
                    ? `${adaptiveOverview.overall_quiz_accuracy.toFixed(1)}%`
                    : '—'}
                </p>
                <p className="text-[10px] text-slate-400">
                  Quiz Accuracy ({adaptiveOverview.total_quizzes_taken} taken)
                </p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-100">
                <p className="text-lg font-bold text-slate-900">
                  {adaptiveOverview.flashcards_known} /{' '}
                  {adaptiveOverview.total_flashcards_tracked}
                </p>
                <p className="text-[10px] text-slate-400">Flashcards Known</p>
              </div>
            </div>

            {analyticsOverview && (
              <div className="p-3 rounded-xl bg-indigo-50/60 border border-indigo-100 flex items-center justify-between text-xs text-indigo-900">
                <span>Current Streak:</span>
                <strong>
                  {analyticsOverview.engagement_summary.current_streak_days} days (Best:{' '}
                  {analyticsOverview.engagement_summary.longest_streak_days}d)
                </strong>
              </div>
            )}

            <div className="flex items-center justify-between text-[11px]">
              <span className="px-2.5 py-1 rounded-full bg-rose-50 text-rose-700 border border-rose-200 font-semibold">
                {adaptiveOverview.weak_topics_count} Weak
              </span>
              <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 border border-amber-200 font-semibold">
                {adaptiveOverview.moderate_topics_count} Moderate
              </span>
              <span className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold">
                {adaptiveOverview.strong_topics_count} Strong
              </span>
            </div>

            <div className="space-y-2">
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Top Priority Topics
              </h4>
              {adaptiveOverview.top_weak_topics.length === 0 ? (
                <p className="text-xs text-slate-400">
                  No weak topics detected across your analyzed sessions yet.
                </p>
              ) : (
                adaptiveOverview.top_weak_topics.slice(0, 4).map((wt) => (
                  <div
                    key={wt.topic}
                    className="p-2.5 rounded-xl bg-slate-50 border border-slate-100 flex items-center justify-between gap-2 text-xs"
                  >
                    <span className="font-semibold text-slate-800 truncate">{wt.topic}</span>
                    <span className="text-[11px] text-slate-500 shrink-0">
                      Weakness {(wt.weakness_score * 100).toFixed(0)}% •{' '}
                      {wt.recommended_difficulty}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-400">
            Adaptive topic insights are not available yet.
          </p>
        )}
      </div>
    </div>
  );
}

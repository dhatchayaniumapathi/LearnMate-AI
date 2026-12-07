import { useMemo, useState } from 'react';
import {
  AlertCircle,
  HelpCircle,
  Loader2,
  LogIn,
  RefreshCw,
  Target,
  Trash2,
} from 'lucide-react';
import { QuizGeneratorPanel } from '@/components/quizzes/QuizGeneratorPanel';
import { QuizTakerAndReviewPanel } from '@/components/quizzes/QuizTakerAndReviewPanel';
import { useQuizzes } from '@/hooks/useQuizzes';
import type { QuizDifficulty, QuizQuestionType } from '@/types/analytics';
import type { DocumentResponse } from '@/types/documents';
import {
  DIFFICULTY_OPTIONS,
  QUESTION_TYPE_OPTIONS,
  formatDifficultyLabel,
  formatMasteryBadgeLabel,
  formatQuestionTypeLabel,
  formatQuizTimestamp,
} from '@/utils/quizzes';

interface QuizzesWorkspaceViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  documents: DocumentResponse[];
  onRequestSignIn: () => void;
  onQuizActivity?: () => void;
}

export function QuizzesWorkspaceView({
  isAuthenticated,
  isRestoring,
  documents,
  onRequestSignIn,
  onQuizActivity,
}: QuizzesWorkspaceViewProps) {
  const quizzesState = useQuizzes({
    isAuthenticated,
    isRestoring,
    onQuizActivity,
  });

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const indexedDocs = useMemo(
    () => documents.filter((d) => d.processing_status.toLowerCase() === 'completed'),
    [documents],
  );

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-emerald-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">
          Verifying authenticated access to Quizzes &amp; Adaptive Learning
        </p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-emerald-50 text-emerald-600 flex items-center justify-center mx-auto mb-4">
          <HelpCircle className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to practice Adaptive Quizzes &amp; Mock Tests
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Generate MCQ, True/False, and Short Answer quizzes from your course materials, target
          detected weak topics with adaptive difficulty, and review graded explanations.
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

  const overview = quizzesState.adaptiveOverview;

  return (
    <div className="space-y-6">
      {/* Adaptive Overview & One-Click Weak Topic Practice */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <Target className="h-3.5 w-3.5 text-emerald-600" />
              Adaptive Mastery Signals
            </h3>
            {overview && (
              <p className="text-xs text-slate-600 mt-1">
                Quizzes taken: <strong>{overview.total_quizzes_taken}</strong> • Overall accuracy:{' '}
                <strong>
                  {overview.overall_quiz_accuracy !== null
                    ? `${overview.overall_quiz_accuracy.toFixed(1)}%`
                    : '—'}
                </strong>{' '}
                • Topics:{' '}
                <span className="text-rose-600 font-semibold">
                  {overview.weak_topics_count} weak
                </span>
                ,{' '}
                <span className="text-amber-600 font-semibold">
                  {overview.moderate_topics_count} moderate
                </span>
                ,{' '}
                <span className="text-emerald-600 font-semibold">
                  {overview.strong_topics_count} strong
                </span>
              </p>
            )}
          </div>

          <button
            type="button"
            onClick={quizzesState.refresh}
            disabled={quizzesState.isLoadingList || quizzesState.isLoadingAdaptive}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 hover:border-emerald-500 text-xs font-semibold text-slate-600 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${
                quizzesState.isLoadingList || quizzesState.isLoadingAdaptive ? 'animate-spin' : ''
              }`}
            />
            <span>Refresh</span>
          </button>
        </div>

        {quizzesState.adaptiveError ? (
          <p className="text-xs text-rose-600">{quizzesState.adaptiveError}</p>
        ) : quizzesState.weakTopics.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="text-[11px] font-semibold text-slate-400">
              Quick adaptive drill:
            </span>
            {quizzesState.weakTopics.slice(0, 4).map((wt) => (
              <button
                key={wt.topic}
                type="button"
                disabled={quizzesState.isGenerating}
                onClick={() =>
                  void quizzesState.generateAdaptive({
                    topic: wt.topic,
                    documentId: wt.document_ids[0] ?? null,
                    questionType: 'mcq',
                    difficulty: null,
                    numQuestions: 5,
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-50 border border-amber-200 hover:bg-amber-100 text-[11px] font-semibold text-amber-800 transition-colors disabled:opacity-50"
              >
                <span>{wt.topic}</span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-white text-amber-700 border border-amber-200">
                  {formatMasteryBadgeLabel(wt.mastery_level)} •{' '}
                  {formatDifficultyLabel(wt.recommended_difficulty)}
                </span>
              </button>
            ))}
          </div>
        ) : (
          <p className="text-[11px] text-slate-400">
            Submit a standard quiz below to detect weak topics for targeted adaptive practice.
          </p>
        )}
      </div>

      {/* Quiz Generator */}
      <QuizGeneratorPanel
        indexedDocs={indexedDocs}
        weakTopics={quizzesState.weakTopics}
        isGenerating={quizzesState.isGenerating}
        generateError={quizzesState.generateError}
        onGenerateStandard={quizzesState.generateStandard}
        onGenerateAdaptive={quizzesState.generateAdaptive}
        onCancelGeneration={quizzesState.cancelGeneration}
        onClearError={quizzesState.clearGenerateError}
      />

      {/* Saved Quizzes List & Interactive Runner/Reviewer */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-4 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-4 space-y-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900">
              Saved Quizzes ({quizzesState.totalQuizzes})
            </h3>
            <p className="text-[11px] text-slate-400">Filter by document, format, or difficulty</p>
          </div>

          <div className="space-y-2">
            <select
              aria-label="Filter quizzes by document"
              value={quizzesState.documentFilterId ?? ''}
              onChange={(e) => quizzesState.setDocumentFilterId(e.target.value || null)}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
            >
              <option value="">All Documents</option>
              {documents.map((doc) => (
                <option key={doc.id} value={doc.id}>
                  {doc.original_filename}
                </option>
              ))}
            </select>

            <div className="grid grid-cols-2 gap-2">
              <select
                aria-label="Filter quizzes by format"
                value={quizzesState.typeFilter ?? ''}
                onChange={(e) =>
                  quizzesState.setTypeFilter((e.target.value as QuizQuestionType) || null)
                }
                className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
              >
                <option value="">All Formats</option>
                {QUESTION_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter quizzes by difficulty"
                value={quizzesState.difficultyFilter ?? ''}
                onChange={(e) =>
                  quizzesState.setDifficultyFilter((e.target.value as QuizDifficulty) || null)
                }
                className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
              >
                <option value="">All Levels</option>
                {DIFFICULTY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {quizzesState.isLoadingList && quizzesState.quizzes.length === 0 ? (
            <div className="space-y-2" aria-busy="true">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-20 rounded-xl bg-slate-100 animate-pulse" />
              ))}
            </div>
          ) : quizzesState.listError ? (
            <div
              role="alert"
              className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-2"
            >
              <div className="flex items-start gap-2">
                <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
                <span>{quizzesState.listError}</span>
              </div>
              <button
                type="button"
                onClick={quizzesState.refresh}
                className="px-3 py-1 rounded-lg bg-rose-600 text-white font-semibold"
              >
                Retry
              </button>
            </div>
          ) : quizzesState.quizzes.length === 0 ? (
            <div className="py-8 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
              <HelpCircle className="h-6 w-6 text-slate-400 mx-auto mb-2" />
              <p className="text-xs font-semibold text-slate-700">No quizzes created yet</p>
              <p className="text-[11px] text-slate-400 mt-1">
                Generate a Standard or Adaptive Quiz above to get started.
              </p>
            </div>
          ) : (
            <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
              {quizzesState.quizzes.map((quiz) => {
                const isSelected = quizzesState.activeQuizId === quiz.id;
                const isDeleting = Boolean(quizzesState.deletingQuizIds[quiz.id]);
                const isConfirming = confirmDeleteId === quiz.id;

                return (
                  <div
                    key={quiz.id}
                    className={`rounded-xl border p-3 transition-all ${
                      isSelected
                        ? 'bg-emerald-50/70 border-emerald-200 shadow-sm'
                        : 'bg-white border-slate-200/70 hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => quizzesState.selectQuiz(quiz.id)}
                        className="flex-1 text-left min-w-0"
                      >
                        <p className="text-xs font-bold text-slate-900 truncate">{quiz.title}</p>
                        <div className="flex flex-wrap items-center gap-1.5 mt-1">
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-100">
                            {formatQuestionTypeLabel(quiz.question_type)}
                          </span>
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                            {formatDifficultyLabel(quiz.difficulty)}
                          </span>
                        </div>
                        <p className="text-[10px] text-slate-400 mt-1.5 truncate">
                          {quiz.question_count} questions •{' '}
                          {quiz.source_filename || 'Source document'} •{' '}
                          {formatQuizTimestamp(quiz.created_at)}
                        </p>
                      </button>

                      {isConfirming ? (
                        <div className="flex flex-col gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={isDeleting}
                            onClick={() => {
                              void quizzesState.removeQuiz(quiz.id).then((ok) => {
                                if (ok) setConfirmDeleteId(null);
                              });
                            }}
                            className="px-2 py-0.5 rounded bg-rose-600 text-white text-[10px] font-semibold"
                          >
                            {isDeleting ? '...' : 'Confirm'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="px-2 py-0.5 rounded border border-slate-200 bg-white text-slate-600 text-[10px]"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(quiz.id)}
                          aria-label={`Delete ${quiz.title}`}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors shrink-0"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="lg:col-span-8">
          <QuizTakerAndReviewPanel
            activeQuiz={quizzesState.activeQuiz}
            answersByQuestionId={quizzesState.answersByQuestionId}
            attempts={quizzesState.attempts}
            activeAttempt={quizzesState.activeAttempt}
            isLoadingQuiz={quizzesState.isLoadingQuiz}
            isLoadingAttempt={quizzesState.isLoadingAttempt}
            isSubmitting={quizzesState.isSubmitting}
            quizError={quizzesState.quizError}
            submitError={quizzesState.submitError}
            onSetAnswer={quizzesState.setAnswer}
            onSubmitQuiz={quizzesState.submitActiveQuiz}
            onRetakeQuiz={quizzesState.retakeQuiz}
            onSelectAttempt={quizzesState.viewAttemptDetail}
            onRetryLoadQuiz={() => {
              if (quizzesState.activeQuizId) {
                quizzesState.selectQuiz(quizzesState.activeQuizId);
              }
            }}
            onClearSubmitError={quizzesState.clearSubmitError}
          />
        </div>
      </div>
    </div>
  );
}

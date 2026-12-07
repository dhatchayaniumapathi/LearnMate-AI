import React from 'react';
import {
  AlertCircle,
  CheckCircle2,
  HelpCircle,
  History,
  Loader2,
  RotateCcw,
  Send,
  X,
  XCircle,
} from 'lucide-react';
import type {
  QuizAttemptDetailResponse,
  QuizAttemptSummaryResponse,
  QuizResponse,
} from '@/types/quizzes';
import {
  MAX_STUDENT_ANSWER_CHARS,
  formatDifficultyLabel,
  formatQuestionTypeLabel,
  formatQuizTimestamp,
} from '@/utils/quizzes';

interface QuizTakerAndReviewPanelProps {
  activeQuiz: QuizResponse | null;
  answersByQuestionId: Record<string, string>;
  attempts: QuizAttemptSummaryResponse[];
  activeAttempt: QuizAttemptDetailResponse | null;
  isLoadingQuiz: boolean;
  isLoadingAttempt: boolean;
  isSubmitting: boolean;
  quizError: string | null;
  submitError: string | null;
  onSetAnswer: (questionId: string, answer: string) => void;
  onSubmitQuiz: () => Promise<unknown>;
  onRetakeQuiz: () => void;
  onSelectAttempt: (attemptId: string) => void;
  onRetryLoadQuiz: () => void;
  onClearSubmitError: () => void;
}

export function QuizTakerAndReviewPanel({
  activeQuiz,
  answersByQuestionId,
  attempts,
  activeAttempt,
  isLoadingQuiz,
  isLoadingAttempt,
  isSubmitting,
  quizError,
  submitError,
  onSetAnswer,
  onSubmitQuiz,
  onRetakeQuiz,
  onSelectAttempt,
  onRetryLoadQuiz,
  onClearSubmitError,
}: QuizTakerAndReviewPanelProps) {
  if (isLoadingQuiz) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 text-center space-y-2" aria-busy="true">
        <Loader2 className="h-6 w-6 text-emerald-600 animate-spin mx-auto" />
        <p className="text-xs font-medium text-slate-500">Loading quiz questions...</p>
      </div>
    );
  }

  if (quizError) {
    return (
      <div
        role="alert"
        className="bg-rose-50 border border-rose-200 rounded-2xl p-5 flex items-center justify-between gap-3 text-xs text-rose-800"
      >
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
          <span>{quizError}</span>
        </div>
        <button
          type="button"
          onClick={onRetryLoadQuiz}
          className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!activeQuiz) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 text-center space-y-2">
        <HelpCircle className="h-8 w-8 text-slate-300 mx-auto" />
        <p className="text-sm font-semibold text-slate-700">Select or generate a quiz</p>
        <p className="text-xs text-slate-400">
          Pick a saved quiz from the list or generate a standard or adaptive practice quiz above.
        </p>
      </div>
    );
  }

  const orderedQuestions = [...activeQuiz.questions].sort(
    (a, b) => a.question_order - b.question_order,
  );
  const answeredCount = orderedQuestions.filter(
    (q) => (answersByQuestionId[q.id] || '').trim().length > 0,
  ).length;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;
    void onSubmitQuiz();
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-5">
      {/* Quiz Header & Past Attempts Bar */}
      <div className="pb-4 border-b border-slate-100 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-1.5 mb-1.5">
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                {formatQuestionTypeLabel(activeQuiz.question_type)}
              </span>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                {formatDifficultyLabel(activeQuiz.difficulty)}
              </span>
              {activeQuiz.topic && (
                <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700">
                  {activeQuiz.topic}
                </span>
              )}
            </div>
            <h3 className="text-base font-bold text-slate-900">{activeQuiz.title}</h3>
            <p className="text-[11px] text-slate-400">
              {activeQuiz.source_filename || 'Source document'} • {activeQuiz.question_count}{' '}
              questions
            </p>
          </div>

          {activeAttempt && (
            <button
              type="button"
              onClick={onRetakeQuiz}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 hover:border-emerald-500 hover:text-emerald-700 text-xs font-semibold text-slate-700 transition-colors"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Retake Quiz</span>
            </button>
          )}
        </div>

        {/* Attempt Progress History */}
        {attempts.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-1">
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-400 mr-1">
              <History className="h-3.5 w-3.5" />
              Attempts ({attempts.length}):
            </span>
            {attempts.slice(0, 6).map((attempt) => {
              const isSelectedAttempt = activeAttempt?.id === attempt.id;
              return (
                <button
                  key={attempt.id}
                  type="button"
                  onClick={() => onSelectAttempt(attempt.id)}
                  className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors ${
                    isSelectedAttempt
                      ? 'bg-emerald-600 text-white border-emerald-600'
                      : 'bg-slate-50 text-slate-600 border-slate-200 hover:border-emerald-400'
                  }`}
                >
                  {attempt.score}/{attempt.total_questions} ({attempt.percentage.toFixed(0)}%)
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Loading Attempt Detail */}
      {isLoadingAttempt && (
        <div className="py-10 text-center space-y-2" aria-busy="true">
          <Loader2 className="h-6 w-6 text-emerald-600 animate-spin mx-auto" />
          <p className="text-xs text-slate-500">Loading graded attempt...</p>
        </div>
      )}

      {/* Graded Attempt Review Mode */}
      {!isLoadingAttempt && activeAttempt ? (
        <div className="space-y-4">
          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Attempt Score
              </p>
              <p className="text-2xl font-extrabold text-slate-900 mt-0.5">
                {activeAttempt.score} / {activeAttempt.total_questions}{' '}
                <span className="text-base font-bold text-emerald-600">
                  ({activeAttempt.percentage.toFixed(1)}%)
                </span>
              </p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Submitted {formatQuizTimestamp(activeAttempt.submitted_at)}
              </p>
            </div>
            <span
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border ${
                activeAttempt.percentage >= 70
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : 'bg-amber-50 text-amber-700 border-amber-200'
              }`}
            >
              {activeAttempt.percentage >= 70 ? 'Strong Mastery' : 'Needs Review'}
            </span>
          </div>

          <div className="space-y-3">
            {activeAttempt.answers.map((ans) => (
              <div
                key={ans.id}
                className={`p-4 rounded-xl border space-y-2.5 ${
                  ans.is_correct
                    ? 'bg-emerald-50/40 border-emerald-200/80'
                    : 'bg-rose-50/40 border-rose-200/80'
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <p className="text-xs font-bold text-slate-900">
                    Q{ans.question_order}. {ans.question_text}
                  </p>
                  <span
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold shrink-0 ${
                      ans.is_correct
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-rose-100 text-rose-800'
                    }`}
                  >
                    {ans.is_correct ? (
                      <CheckCircle2 className="h-3 w-3" />
                    ) : (
                      <XCircle className="h-3 w-3" />
                    )}
                    {ans.is_correct ? 'Correct' : 'Incorrect'}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                  <div className="p-2.5 rounded-lg bg-white border border-slate-200/70">
                    <p className="text-[10px] font-semibold uppercase text-slate-400">
                      Your Answer
                    </p>
                    <p className="text-slate-800 font-medium mt-0.5">
                      {ans.student_answer || '—'}
                    </p>
                  </div>
                  <div className="p-2.5 rounded-lg bg-white border border-slate-200/70">
                    <p className="text-[10px] font-semibold uppercase text-slate-400">
                      Expected Answer
                    </p>
                    <p className="text-emerald-700 font-semibold mt-0.5">
                      {ans.correct_answer}
                    </p>
                  </div>
                </div>

                {ans.key_concepts && ans.key_concepts.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[10px] font-semibold text-slate-500">
                      Key concepts:
                    </span>
                    {ans.key_concepts.map((kc) => (
                      <span
                        key={kc}
                        className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] text-slate-600"
                      >
                        {kc}
                      </span>
                    ))}
                  </div>
                )}

                <div className="text-[11px] text-slate-700 bg-white/80 p-3 rounded-lg border border-slate-100 space-y-1">
                  <p>
                    <strong>Explanation:</strong> {ans.explanation}
                  </p>
                  {ans.feedback && (
                    <p className="text-slate-600">
                      <strong>Feedback:</strong> {ans.feedback}
                    </p>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : !isLoadingAttempt ? (
        /* Interactive Question Taking Mode */
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>
              Progress:{' '}
              <strong className="text-slate-800">
                {answeredCount} / {orderedQuestions.length}
              </strong>{' '}
              answered
            </span>
            <div className="w-36 h-2 rounded-full bg-slate-100 overflow-hidden">
              <div
                className="h-full bg-emerald-500 transition-all"
                style={{
                  width: `${
                    orderedQuestions.length > 0
                      ? (answeredCount / orderedQuestions.length) * 100
                      : 0
                  }%`,
                }}
              />
            </div>
          </div>

          <div className="space-y-4">
            {orderedQuestions.map((q) => {
              const currentAnswer = answersByQuestionId[q.id] ?? '';
              return (
                <div
                  key={q.id}
                  className="p-4 rounded-xl bg-slate-50/70 border border-slate-200/80 space-y-3"
                >
                  <p className="text-xs font-bold text-slate-900">
                    Q{q.question_order}. {q.question_text}
                  </p>

                  {activeQuiz.question_type === 'mcq' && q.options && q.options.length > 0 ? (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {q.options.map((opt, optIdx) => {
                        const checked = currentAnswer === opt;
                        return (
                          <label
                            key={`${q.id}_${optIdx}`}
                            className={`flex items-center gap-2.5 p-3 rounded-xl border text-xs cursor-pointer transition-all ${
                              checked
                                ? 'bg-emerald-50 border-emerald-500 text-emerald-900 font-semibold shadow-sm'
                                : 'bg-white border-slate-200 text-slate-700 hover:border-slate-300'
                            }`}
                          >
                            <input
                              type="radio"
                              name={`quiz_q_${q.id}`}
                              value={opt}
                              checked={checked}
                              disabled={isSubmitting}
                              onChange={() => onSetAnswer(q.id, opt)}
                              className="text-emerald-600 focus:ring-emerald-500"
                            />
                            <span>{opt}</span>
                          </label>
                        );
                      })}
                    </div>
                  ) : activeQuiz.question_type === 'true_false' ? (
                    <div className="flex gap-3">
                      {['True', 'False'].map((choice) => {
                        const selected = currentAnswer === choice;
                        return (
                          <button
                            key={choice}
                            type="button"
                            disabled={isSubmitting}
                            onClick={() => onSetAnswer(q.id, choice)}
                            className={`px-4 py-2 rounded-xl border text-xs font-semibold transition-all ${
                              selected
                                ? 'bg-emerald-600 text-white border-emerald-600 shadow-sm'
                                : 'bg-white text-slate-700 border-slate-200 hover:border-emerald-400'
                            }`}
                          >
                            {choice}
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <textarea
                      rows={3}
                      value={currentAnswer}
                      maxLength={MAX_STUDENT_ANSWER_CHARS}
                      disabled={isSubmitting}
                      onChange={(e) => onSetAnswer(q.id, e.target.value)}
                      placeholder="Write your short answer..."
                      aria-label={`Answer for question ${q.question_order}`}
                      className="w-full px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500"
                    />
                  )}
                </div>
              );
            })}
          </div>

          {submitError && (
            <div
              role="alert"
              className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
            >
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
                <span>{submitError}</span>
              </div>
              <button
                type="button"
                onClick={onClearSubmitError}
                className="p-1 rounded hover:bg-rose-100 text-rose-600"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <div className="flex justify-end pt-2">
            <button
              type="submit"
              disabled={isSubmitting || orderedQuestions.length === 0}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold transition-colors shadow-sm"
            >
              {isSubmitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              <span>{isSubmitting ? 'Grading Answers...' : 'Submit Answers'}</span>
            </button>
          </div>
        </form>
      ) : null}
    </div>
  );
}

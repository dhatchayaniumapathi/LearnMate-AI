import { CalendarClock, CheckCircle2, History, PlayCircle } from 'lucide-react';
import type { SessionReviewEntry } from '@/hooks/useFlashcards';
import type {
  DueFlashcardsResponse,
  FlashcardProgressResponse,
  FlashcardSetResponse,
} from '@/types/flashcards';
import {
  formatFlashcardTimestamp,
  formatReviewStatusLabel,
  isCardOverdue,
} from '@/utils/flashcards';

interface FlashcardProgressPanelProps {
  dueQueue: DueFlashcardsResponse | null;
  isLoadingDue: boolean;
  dueError: string | null;
  includeNewInDue: boolean;
  setProgress: FlashcardProgressResponse | null;
  activeSet: FlashcardSetResponse | null;
  sessionReviews: SessionReviewEntry[];
  onSetIncludeNewInDue: (includeNew: boolean) => void;
  onStartDailyDueReview: () => void;
}

export function FlashcardProgressPanel({
  dueQueue,
  isLoadingDue,
  dueError,
  includeNewInDue,
  setProgress,
  activeSet,
  sessionReviews,
  onSetIncludeNewInDue,
  onStartDailyDueReview,
}: FlashcardProgressPanelProps) {
  const overdueCount = dueQueue
    ? dueQueue.cards.filter((card) => isCardOverdue(card.next_review_at)).length
    : 0;

  const reviewedCardsInSet = activeSet
    ? activeSet.cards
        .filter((card) => card.review_count > 0 && card.last_reviewed_at !== null)
        .sort(
          (a, b) =>
            Date.parse(b.last_reviewed_at || '') - Date.parse(a.last_reviewed_at || ''),
        )
    : [];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      {/* Daily SM-2 Due Summary Card */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <CalendarClock className="h-3.5 w-3.5 text-indigo-600" />
              Due SM-2 Queue
            </h3>
            <p className="text-2xl font-extrabold text-slate-900 mt-1">
              {dueQueue ? dueQueue.total_due : '—'}{' '}
              <span className="text-xs font-semibold text-slate-400">cards due</span>
            </p>
            <p className="text-[11px] text-slate-500 mt-0.5">
              {overdueCount} overdue • {dueQueue ? dueQueue.returned_count : 0} loaded
            </p>
          </div>

          <button
            type="button"
            onClick={onStartDailyDueReview}
            disabled={isLoadingDue || !dueQueue || dueQueue.total_due === 0}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold transition-colors shadow-sm"
          >
            <PlayCircle className="h-3.5 w-3.5" />
            <span>Study Due</span>
          </button>
        </div>

        <label className="inline-flex items-center gap-2 text-[11px] text-slate-600 cursor-pointer">
          <input
            type="checkbox"
            checked={includeNewInDue}
            onChange={(e) => onSetIncludeNewInDue(e.target.checked)}
            className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
          />
          <span>Include unreviewed (&ldquo;new&rdquo;) cards in due queue</span>
        </label>

        {dueError && <p className="text-[11px] text-rose-600">{dueError}</p>}
      </div>

      {/* Selected Deck Progress Metrics */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
            Deck Progress
          </h3>
          {setProgress && (
            <span className="text-xs font-extrabold text-emerald-700">
              {setProgress.completion_percentage.toFixed(0)}% known
            </span>
          )}
        </div>

        {!setProgress ? (
          <p className="text-xs text-slate-400">
            Select a flashcard deck to inspect mastery counts and due breakdown.
          </p>
        ) : (
          <>
            <p className="text-xs font-bold text-slate-800 truncate">{setProgress.title}</p>
            <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
              <div
                className="h-full bg-emerald-500 transition-all"
                style={{ width: `${setProgress.completion_percentage}%` }}
              />
            </div>
            <div className="grid grid-cols-4 gap-2 text-center text-[11px]">
              <div className="p-2 rounded-lg bg-slate-50 border border-slate-100">
                <p className="font-bold text-slate-800">{setProgress.new_cards}</p>
                <p className="text-[10px] text-slate-400">New</p>
              </div>
              <div className="p-2 rounded-lg bg-amber-50/70 border border-amber-100">
                <p className="font-bold text-amber-800">{setProgress.learning_cards}</p>
                <p className="text-[10px] text-amber-700">Learning</p>
              </div>
              <div className="p-2 rounded-lg bg-emerald-50/70 border border-emerald-100">
                <p className="font-bold text-emerald-800">{setProgress.known_cards}</p>
                <p className="text-[10px] text-emerald-700">Known</p>
              </div>
              <div className="p-2 rounded-lg bg-indigo-50/70 border border-indigo-100">
                <p className="font-bold text-indigo-800">{setProgress.total_reviews}</p>
                <p className="text-[10px] text-indigo-700">Reviews</p>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Review History (Backend Card Reviews + Active Session Log) */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-2.5">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
          <History className="h-3.5 w-3.5 text-brand-600" />
          Recent Review History
        </h3>

        {sessionReviews.length > 0 ? (
          <div className="space-y-1.5 max-h-28 overflow-y-auto pr-1">
            {sessionReviews.slice(0, 5).map((entry, idx) => (
              <div
                key={`${entry.card.id}_${idx}`}
                className="flex items-center justify-between gap-2 text-[11px] p-2 rounded-lg bg-slate-50 border border-slate-100"
              >
                <span className="truncate font-medium text-slate-700">
                  {entry.card.front_text}
                </span>
                <span className="shrink-0 font-semibold text-indigo-700">
                  q={entry.quality} • {entry.card.interval_days}d (EF{' '}
                  {entry.card.ease_factor.toFixed(2)})
                </span>
              </div>
            ))}
          </div>
        ) : reviewedCardsInSet.length > 0 ? (
          <div className="space-y-1.5 max-h-28 overflow-y-auto pr-1">
            {reviewedCardsInSet.slice(0, 5).map((card) => (
              <div
                key={card.id}
                className="flex items-center justify-between gap-2 text-[11px] p-2 rounded-lg bg-slate-50 border border-slate-100"
              >
                <span className="truncate font-medium text-slate-700">
                  {card.front_text}
                </span>
                <span className="shrink-0 text-slate-500">
                  {formatReviewStatusLabel(card.status)} •{' '}
                  {formatFlashcardTimestamp(card.last_reviewed_at)}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400">
            No card reviews recorded yet. Reveal a card and submit a rating (0–5) to log SM-2 progress.
          </p>
        )}
      </div>
    </div>
  );
}

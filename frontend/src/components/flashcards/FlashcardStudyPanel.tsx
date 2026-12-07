import {
  AlertCircle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  EyeOff,
  HelpCircle,
  Layers,
  Loader2,
  RotateCw,
} from 'lucide-react';
import { FlashcardReviewControls } from '@/components/flashcards/FlashcardReviewControls';
import type {
  DueFlashcardResponse,
  FlashcardResponse,
  FlashcardReviewStatus,
  FlashcardSetResponse,
} from '@/types/flashcards';
import {
  StudyMode,
  formatFlashcardTimestamp,
  formatReviewStatusLabel,
  isCardOverdue,
} from '@/utils/flashcards';

interface FlashcardStudyPanelProps {
  studyMode: StudyMode;
  activeSet: FlashcardSetResponse | null;
  cards: Array<FlashcardResponse | DueFlashcardResponse>;
  currentCard: FlashcardResponse | DueFlashcardResponse | null;
  currentIndex: number;
  isFlipped: boolean;
  showHint: boolean;
  isLoading: boolean;
  isSubmittingReview: boolean;
  error: string | null;
  reviewError: string | null;
  lastReviewResult: FlashcardResponse | null;
  onSetStudyMode: (mode: StudyMode) => void;
  onToggleFlip: () => void;
  onToggleHint: () => void;
  onPrevCard: () => void;
  onNextCard: () => void;
  onSubmitReview: (quality: number) => Promise<unknown>;
  onRetryLoad: () => void;
  onClearReviewError: () => void;
}

const STATUS_BADGE_CLASSES: Record<FlashcardReviewStatus, string> = {
  new: 'bg-slate-100 text-slate-700 border-slate-200',
  learning: 'bg-amber-50 text-amber-700 border-amber-200',
  known: 'bg-emerald-50 text-emerald-700 border-emerald-200',
};

function isDueCardWithSetTitle(
  card: FlashcardResponse | DueFlashcardResponse,
): card is DueFlashcardResponse {
  return 'set_title' in card;
}

export function FlashcardStudyPanel({
  studyMode,
  activeSet,
  cards,
  currentCard,
  currentIndex,
  isFlipped,
  showHint,
  isLoading,
  isSubmittingReview,
  error,
  reviewError,
  lastReviewResult,
  onSetStudyMode,
  onToggleFlip,
  onToggleHint,
  onPrevCard,
  onNextCard,
  onSubmitReview,
  onRetryLoad,
  onClearReviewError,
}: FlashcardStudyPanelProps) {
  const cardOverdue = currentCard ? isCardOverdue(currentCard.next_review_at) : false;

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-5">
      {/* Header & Study Mode Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-100">
        <div>
          <h3 className="text-base font-bold text-slate-900">
            {studyMode === 'due_queue'
              ? 'Daily SM-2 Due Review Queue'
              : activeSet?.title || 'Flashcard Study'}
          </h3>
          <p className="text-[11px] text-slate-400 mt-0.5">
            {studyMode === 'due_queue'
              ? 'Overdue cards prioritized first, followed by new unscheduled cards'
              : activeSet
                ? `${activeSet.source_filename || 'Topic deck'} • ${activeSet.card_count} cards`
                : 'Select a deck on the left or switch to Daily Due Queue'}
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => onSetStudyMode('deck')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
              studyMode === 'deck'
                ? 'bg-white text-indigo-700 shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Selected Deck
          </button>
          <button
            type="button"
            onClick={() => onSetStudyMode('due_queue')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
              studyMode === 'due_queue'
                ? 'bg-white text-emerald-700 shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Due Queue
          </button>
        </div>
      </div>

      {/* Loading / Error / Empty States */}
      {isLoading ? (
        <div className="py-16 text-center space-y-2" aria-busy="true">
          <Loader2 className="h-6 w-6 text-indigo-600 animate-spin mx-auto" />
          <p className="text-xs text-slate-500">Loading flashcards...</p>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="p-5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={onRetryLoad}
            className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold"
          >
            Retry
          </button>
        </div>
      ) : !currentCard || cards.length === 0 ? (
        <div className="py-12 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200 space-y-2">
          <Layers className="h-8 w-8 text-slate-300 mx-auto" />
          <p className="text-sm font-semibold text-slate-700">
            {studyMode === 'due_queue'
              ? 'All caught up — zero flashcards due right now'
              : 'No flashcards in this view'}
          </p>
          <p className="text-xs text-slate-400">
            {studyMode === 'due_queue'
              ? 'Switch to Selected Deck to browse any deck manually or generate new cards above.'
              : 'Choose a saved flashcard deck from the list or generate one from an indexed document.'}
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {/* Card Progress & Navigation Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs text-slate-600">
              <span className="font-bold text-slate-900">
                Card {currentIndex + 1} / {cards.length}
              </span>
              <span
                className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${STATUS_BADGE_CLASSES[currentCard.status]}`}
              >
                {formatReviewStatusLabel(currentCard.status)}
              </span>
              {cardOverdue && (
                <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200">
                  <Clock className="h-2.5 w-2.5" />
                  Overdue
                </span>
              )}
              {isDueCardWithSetTitle(currentCard) && (
                <span className="text-[11px] text-slate-400 truncate max-w-[200px]">
                  • {currentCard.set_title}
                </span>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={onPrevCard}
                disabled={currentIndex === 0}
                aria-label="Previous flashcard"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-indigo-500 text-xs font-semibold text-slate-700 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                <span>Prev</span>
              </button>
              <button
                type="button"
                onClick={onNextCard}
                disabled={currentIndex >= cards.length - 1}
                aria-label="Next flashcard"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-indigo-500 text-xs font-semibold text-slate-700 disabled:opacity-40"
              >
                <span>Next</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="h-1.5 rounded-full bg-slate-100 overflow-hidden">
            <div
              className="h-full bg-indigo-500 transition-all"
              style={{ width: `${((currentIndex + 1) / cards.length) * 100}%` }}
            />
          </div>

          {/* Interactive Study Card Surface */}
          <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-6 md:p-8 space-y-5">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span className="font-bold uppercase tracking-wider text-indigo-600">
                {isFlipped ? 'Back / Answer' : 'Front / Prompt'}
              </span>
              <span>
                Reviews: <strong>{currentCard.review_count}</strong> • Interval:{' '}
                <strong>{currentCard.interval_days}d</strong> • Ease:{' '}
                <strong>{currentCard.ease_factor.toFixed(2)}</strong>
              </span>
            </div>

            {/* Front Face */}
            <div className="bg-white rounded-xl border border-slate-200/80 p-5 shadow-sm">
              <p className="text-sm md:text-base font-bold text-slate-900 leading-relaxed whitespace-pre-wrap">
                {currentCard.front_text}
              </p>
            </div>

            {/* Optional Hint */}
            {currentCard.hint && (
              <div>
                <button
                  type="button"
                  onClick={onToggleHint}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-700 hover:text-amber-800"
                >
                  <HelpCircle className="h-3.5 w-3.5" />
                  <span>{showHint ? 'Hide Hint' : 'Show Hint'}</span>
                </button>
                {showHint && (
                  <p className="mt-2 p-3 rounded-xl bg-amber-50/80 border border-amber-200 text-xs text-amber-900">
                    {currentCard.hint}
                  </p>
                )}
              </div>
            )}

            {/* Reveal / Flip Button */}
            <div className="flex justify-center">
              <button
                type="button"
                onClick={onToggleFlip}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold transition-colors shadow-sm"
              >
                {isFlipped ? (
                  <>
                    <EyeOff className="h-4 w-4" />
                    <span>Hide Answer</span>
                  </>
                ) : (
                  <>
                    <Eye className="h-4 w-4" />
                    <span>Reveal Answer</span>
                  </>
                )}
                <RotateCw className="h-3.5 w-3.5 opacity-80" />
              </button>
            </div>

            {/* Back Face */}
            {isFlipped && (
              <div className="bg-emerald-50/50 rounded-xl border border-emerald-200 p-5 space-y-2.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">
                  Answer / Explanation
                </p>
                <p className="text-xs md:text-sm text-slate-800 leading-relaxed whitespace-pre-wrap">
                  {currentCard.back_text}
                </p>
                {currentCard.source_reference && (
                  <p className="text-[11px] text-emerald-800 pt-2 border-t border-emerald-200/70 flex items-center gap-1.5">
                    <BookOpen className="h-3.5 w-3.5 shrink-0" />
                    <span>Source: {currentCard.source_reference}</span>
                  </p>
                )}
                <p className="text-[10px] text-slate-500">
                  Next scheduled review: {formatFlashcardTimestamp(currentCard.next_review_at)}
                </p>
              </div>
            )}
          </div>

          {/* SM-2 Rating Submission Controls */}
          <FlashcardReviewControls
            isFlipped={isFlipped}
            isSubmitting={isSubmittingReview}
            reviewError={reviewError}
            lastReviewResult={lastReviewResult}
            onSubmitReview={onSubmitReview}
            onClearError={onClearReviewError}
          />
        </div>
      )}
    </div>
  );
}

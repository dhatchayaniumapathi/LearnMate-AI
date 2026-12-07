import { AlertCircle, CheckCircle2, Loader2, X } from 'lucide-react';
import type { FlashcardResponse } from '@/types/flashcards';
import {
  SM2_QUALITY_OPTIONS,
  formatFlashcardTimestamp,
  formatReviewStatusLabel,
} from '@/utils/flashcards';

interface FlashcardReviewControlsProps {
  isFlipped: boolean;
  isSubmitting: boolean;
  reviewError: string | null;
  lastReviewResult: FlashcardResponse | null;
  onSubmitReview: (quality: number) => Promise<unknown>;
  onClearError: () => void;
}

export function FlashcardReviewControls({
  isFlipped,
  isSubmitting,
  reviewError,
  lastReviewResult,
  onSubmitReview,
  onClearError,
}: FlashcardReviewControlsProps) {
  return (
    <div className="space-y-3 pt-2">
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-bold uppercase tracking-wider text-slate-500">
          SM-2 Recall Rating (0–5)
        </span>
        {!isFlipped && (
          <span className="text-slate-400">Reveal the answer above before rating</span>
        )}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
        {SM2_QUALITY_OPTIONS.map((opt) => (
          <button
            key={opt.quality}
            type="button"
            disabled={!isFlipped || isSubmitting}
            onClick={() => void onSubmitReview(opt.quality)}
            title={opt.description}
            className={`p-2.5 rounded-xl border text-left transition-all disabled:opacity-45 disabled:cursor-not-allowed ${
              opt.passesRecall
                ? 'bg-emerald-50/70 border-emerald-200 hover:bg-emerald-100 text-emerald-900'
                : 'bg-rose-50/70 border-rose-200 hover:bg-rose-100 text-rose-900'
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-extrabold">{opt.quality}</span>
              <span className="text-[10px] font-bold uppercase">
                {opt.passesRecall ? 'Pass' : 'Reset'}
              </span>
            </div>
            <p className="text-[11px] font-semibold mt-0.5 truncate">{opt.shortLabel}</p>
            <p className="text-[10px] opacity-75 line-clamp-1">{opt.description}</p>
          </button>
        ))}
      </div>

      {isSubmitting && (
        <div className="flex items-center gap-2 text-xs text-indigo-700">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          <span>Recording SM-2 schedule with backend...</span>
        </div>
      )}

      {reviewError && (
        <div
          role="alert"
          className="p-3 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-2 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{reviewError}</span>
          </div>
          <button
            type="button"
            onClick={onClearError}
            aria-label="Dismiss review error"
            className="p-1 rounded hover:bg-rose-100 text-rose-600"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {lastReviewResult && (
        <div className="p-3 rounded-xl bg-slate-50 border border-slate-200/80 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-700">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Last card scheduled ({formatReviewStatusLabel(lastReviewResult.status)})
          </span>
          <span>
            Interval: <strong>{lastReviewResult.interval_days}d</strong> • Ease:{' '}
            <strong>{lastReviewResult.ease_factor.toFixed(2)}</strong> • Reps:{' '}
            <strong>{lastReviewResult.repetitions}</strong> • Next due:{' '}
            <strong>{formatFlashcardTimestamp(lastReviewResult.next_review_at)}</strong>
          </span>
        </div>
      )}
    </div>
  );
}

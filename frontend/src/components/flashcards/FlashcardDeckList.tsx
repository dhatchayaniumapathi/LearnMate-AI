import { useState } from 'react';
import { AlertCircle, Layers, RefreshCw, Trash2 } from 'lucide-react';
import type { DocumentResponse } from '@/types/documents';
import type {
  FlashcardDifficulty,
  FlashcardSetSummaryResponse,
  FlashcardType,
} from '@/types/flashcards';
import {
  FLASHCARD_DIFFICULTY_OPTIONS,
  FLASHCARD_TYPE_OPTIONS,
  formatFlashcardDifficultyLabel,
  formatFlashcardTimestamp,
  formatFlashcardTypeLabel,
} from '@/utils/flashcards';

interface FlashcardDeckListProps {
  decks: FlashcardSetSummaryResponse[];
  totalSets: number;
  activeSetId: string | null;
  documents: DocumentResponse[];
  documentFilterId: string | null;
  cardTypeFilter: FlashcardType | null;
  difficultyFilter: FlashcardDifficulty | null;
  isLoading: boolean;
  deletingSetIds: Record<string, boolean>;
  error: string | null;
  onSetDocumentFilter: (docId: string | null) => void;
  onSetCardTypeFilter: (cardType: FlashcardType | null) => void;
  onSetDifficultyFilter: (difficulty: FlashcardDifficulty | null) => void;
  onSelectDeck: (setId: string) => void;
  onDeleteDeck: (setId: string) => Promise<boolean>;
  onRefresh: () => void;
}

export function FlashcardDeckList({
  decks,
  totalSets,
  activeSetId,
  documents,
  documentFilterId,
  cardTypeFilter,
  difficultyFilter,
  isLoading,
  deletingSetIds,
  error,
  onSetDocumentFilter,
  onSetCardTypeFilter,
  onSetDifficultyFilter,
  onSelectDeck,
  onDeleteDeck,
  onRefresh,
}: FlashcardDeckListProps) {
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900">
            Flashcard Decks ({totalSets})
          </h3>
          <p className="text-[11px] text-slate-400">
            Filter by document, style, or difficulty
          </p>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={isLoading}
          aria-label="Refresh flashcard decks"
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-indigo-500 text-xs font-semibold text-slate-600 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Filters */}
      <div className="space-y-2">
        <select
          aria-label="Filter decks by document"
          value={documentFilterId ?? ''}
          onChange={(e) => onSetDocumentFilter(e.target.value || null)}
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
            aria-label="Filter decks by format"
            value={cardTypeFilter ?? ''}
            onChange={(e) =>
              onSetCardTypeFilter((e.target.value as FlashcardType) || null)
            }
            className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
          >
            <option value="">All Formats</option>
            {FLASHCARD_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter decks by difficulty"
            value={difficultyFilter ?? ''}
            onChange={(e) =>
              onSetDifficultyFilter((e.target.value as FlashcardDifficulty) || null)
            }
            className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
          >
            <option value="">All Levels</option>
            {FLASHCARD_DIFFICULTY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Deck List */}
      {isLoading && decks.length === 0 ? (
        <div className="space-y-2" aria-busy="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-20 rounded-xl bg-slate-100 animate-pulse" />
          ))}
        </div>
      ) : error ? (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-2"
        >
          <div className="flex items-start gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            className="px-3 py-1 rounded-lg bg-rose-600 text-white font-semibold"
          >
            Retry
          </button>
        </div>
      ) : decks.length === 0 ? (
        <div className="py-8 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
          <Layers className="h-6 w-6 text-slate-400 mx-auto mb-2" />
          <p className="text-xs font-semibold text-slate-700">No flashcard decks found</p>
          <p className="text-[11px] text-slate-400 mt-1">
            Generate a new deck above or clear active filters.
          </p>
        </div>
      ) : (
        <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
          {decks.map((deck) => {
            const isSelected = activeSetId === deck.id;
            const isDeleting = Boolean(deletingSetIds[deck.id]);
            const isConfirming = confirmDeleteId === deck.id;

            return (
              <div
                key={deck.id}
                className={`rounded-xl border p-3 transition-all ${
                  isSelected
                    ? 'bg-indigo-50/70 border-indigo-200 shadow-sm'
                    : 'bg-white border-slate-200/70 hover:bg-slate-50'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => onSelectDeck(deck.id)}
                    className="flex-1 text-left min-w-0"
                  >
                    <p className="text-xs font-bold text-slate-900 truncate">{deck.title}</p>
                    <div className="flex flex-wrap items-center gap-1.5 mt-1">
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100">
                        {formatFlashcardTypeLabel(deck.card_type)}
                      </span>
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                        {formatFlashcardDifficultyLabel(deck.difficulty)}
                      </span>
                      {deck.topic && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-50 text-amber-700">
                          {deck.topic}
                        </span>
                      )}
                    </div>
                    <p className="text-[10px] text-slate-400 mt-1.5 truncate">
                      {deck.card_count} {deck.card_count === 1 ? 'card' : 'cards'} •{' '}
                      {deck.source_filename || 'Topic deck'} •{' '}
                      {formatFlashcardTimestamp(deck.created_at)}
                    </p>
                  </button>

                  {isConfirming ? (
                    <div className="flex flex-col gap-1 shrink-0">
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={() => {
                          void onDeleteDeck(deck.id).then((ok) => {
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
                      onClick={() => setConfirmDeleteId(deck.id)}
                      aria-label={`Delete ${deck.title}`}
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
  );
}

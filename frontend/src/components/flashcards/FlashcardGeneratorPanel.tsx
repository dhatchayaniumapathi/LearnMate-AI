import React, { useEffect, useState } from 'react';
import { AlertCircle, Layers, Loader2, Sparkles, Square, X } from 'lucide-react';
import type { DocumentResponse } from '@/types/documents';
import type { FlashcardDifficulty, FlashcardType } from '@/types/flashcards';
import type { WeakTopicItem } from '@/types/quizzes';
import {
  FLASHCARD_DIFFICULTY_OPTIONS,
  FLASHCARD_TYPE_OPTIONS,
  MAX_FLASHCARD_METADATA_CHARS,
} from '@/utils/flashcards';

interface FlashcardGeneratorPanelProps {
  indexedDocs: DocumentResponse[];
  weakTopics: WeakTopicItem[];
  isGenerating: boolean;
  generateError: string | null;
  onGenerateStandard: (input: {
    documentId?: string | null;
    topic?: string;
    cardType: FlashcardType;
    difficulty: FlashcardDifficulty;
    numCards: number;
    title?: string;
    topK?: number;
  }) => Promise<unknown>;
  onGenerateAdaptive: (input: {
    topic?: string;
    documentId?: string | null;
    cardType: FlashcardType;
    difficulty?: FlashcardDifficulty | null;
    numCards: number;
  }) => Promise<unknown>;
  onCancelGeneration: () => void;
  onClearError: () => void;
}

export function FlashcardGeneratorPanel({
  indexedDocs,
  weakTopics,
  isGenerating,
  generateError,
  onGenerateStandard,
  onGenerateAdaptive,
  onCancelGeneration,
  onClearError,
}: FlashcardGeneratorPanelProps) {
  const [genMode, setGenMode] = useState<'standard' | 'adaptive'>('standard');
  const [sourceDocId, setSourceDocId] = useState<string>('');
  const [cardType, setCardType] = useState<FlashcardType>('question_answer');
  const [difficulty, setDifficulty] = useState<FlashcardDifficulty>('medium');
  const [adaptiveDifficulty, setAdaptiveDifficulty] = useState<string>('auto');
  const [numCards, setNumCards] = useState<number>(8);
  const [topic, setTopic] = useState<string>('');
  const [title, setTitle] = useState<string>('');

  useEffect(() => {
    if (!sourceDocId && indexedDocs.length > 0 && genMode === 'standard') {
      setSourceDocId(indexedDocs[0].id);
    } else if (
      sourceDocId &&
      indexedDocs.length > 0 &&
      !indexedDocs.some((d) => d.id === sourceDocId)
    ) {
      setSourceDocId(indexedDocs[0].id);
    } else if (indexedDocs.length === 0) {
      setSourceDocId('');
    }
  }, [indexedDocs, sourceDocId, genMode]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isGenerating) return;

    if (genMode === 'adaptive') {
      const created = await onGenerateAdaptive({
        topic: topic.trim() || undefined,
        documentId: sourceDocId || null,
        cardType: cardType === 'question_answer' ? 'concept_example' : cardType,
        difficulty:
          adaptiveDifficulty === 'auto'
            ? null
            : (adaptiveDifficulty as FlashcardDifficulty),
        numCards: Math.min(20, Math.max(1, numCards)),
      });
      if (created) {
        setTopic('');
      }
      return;
    }

    const created = await onGenerateStandard({
      documentId: sourceDocId || null,
      topic,
      cardType,
      difficulty,
      numCards,
      title,
      topK: 15,
    });
    if (created) {
      setTopic('');
      setTitle('');
    }
  };

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Layers className="h-4 w-4 text-indigo-600" />
            Generate SM-2 Flashcard Deck
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            {genMode === 'adaptive'
              ? 'Creates targeted remediation flashcards from weak topics via /api/v1/adaptive/practice-flashcards'
              : 'Builds grounded flashcards from a document and/or topic via /api/v1/flashcards/generate'}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl bg-slate-100 p-1">
            <button
              type="button"
              onClick={() => setGenMode('standard')}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                genMode === 'standard'
                  ? 'bg-white text-indigo-700 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Standard
            </button>
            <button
              type="button"
              onClick={() => {
                setGenMode('adaptive');
                setNumCards((n) => Math.min(20, Math.max(1, n)));
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${
                genMode === 'adaptive'
                  ? 'bg-white text-amber-700 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Adaptive
            </button>
          </div>

          {isGenerating && (
            <button
              type="button"
              onClick={onCancelGeneration}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600"
            >
              <Square className="h-3 w-3 fill-slate-500" />
              Cancel
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            Source Document {genMode === 'standard' ? '(or enter Topic)' : '(Optional)'}
          </label>
          <select
            aria-label="Source document for flashcards"
            value={sourceDocId}
            onChange={(e) => setSourceDocId(e.target.value)}
            disabled={isGenerating}
            className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          >
            <option value="">
              {genMode === 'adaptive'
                ? 'Infer from weak topic history'
                : 'Search across all documents by topic'}
            </option>
            {indexedDocs.map((doc) => (
              <option key={doc.id} value={doc.id}>
                {doc.original_filename}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            Card Format
          </label>
          <select
            aria-label="Flashcard format"
            value={cardType}
            onChange={(e) => setCardType(e.target.value as FlashcardType)}
            disabled={isGenerating}
            className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          >
            {FLASHCARD_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            Difficulty
          </label>
          {genMode === 'adaptive' ? (
            <select
              aria-label="Adaptive flashcard difficulty"
              value={adaptiveDifficulty}
              onChange={(e) => setAdaptiveDifficulty(e.target.value)}
              disabled={isGenerating}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            >
              <option value="auto">Auto-calibrated from mastery</option>
              {FLASHCARD_DIFFICULTY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          ) : (
            <select
              aria-label="Flashcard difficulty"
              value={difficulty}
              onChange={(e) => setDifficulty(e.target.value as FlashcardDifficulty)}
              disabled={isGenerating}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            >
              {FLASHCARD_DIFFICULTY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          )}
        </div>

        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            Cards ({genMode === 'adaptive' ? '1–20' : '1–30'})
          </label>
          <input
            type="number"
            min={1}
            max={genMode === 'adaptive' ? 20 : 30}
            value={numCards}
            onChange={(e) => setNumCards(Number(e.target.value))}
            disabled={isGenerating}
            aria-label="Number of flashcards"
            className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div>
          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
            {genMode === 'adaptive'
              ? 'Target Weak Topic (leave blank to auto-detect)'
              : 'Topic Focus (Optional if document selected)'}
          </label>
          <input
            type="text"
            value={topic}
            maxLength={MAX_FLASHCARD_METADATA_CHARS}
            onChange={(e) => setTopic(e.target.value)}
            disabled={isGenerating}
            placeholder={
              weakTopics.length > 0
                ? `e.g., ${weakTopics[0].topic}`
                : 'e.g., Krebs cycle enzymes'
            }
            className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
          />
        </div>

        {genMode === 'standard' ? (
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Custom Deck Title (Optional)
            </label>
            <input
              type="text"
              value={title}
              maxLength={MAX_FLASHCARD_METADATA_CHARS}
              onChange={(e) => setTitle(e.target.value)}
              disabled={isGenerating}
              placeholder="Auto-generated if blank"
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
            />
          </div>
        ) : (
          <div className="flex items-end flex-wrap gap-1.5">
            {weakTopics.slice(0, 3).map((wt) => (
              <button
                key={wt.topic}
                type="button"
                onClick={() => setTopic(wt.topic)}
                className="px-2.5 py-1.5 rounded-lg bg-amber-50 border border-amber-200 hover:bg-amber-100 text-[11px] font-semibold text-amber-800"
              >
                {wt.topic}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={
            isGenerating ||
            (genMode === 'standard' && !sourceDocId && !topic.trim())
          }
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold transition-colors shadow-sm"
        >
          {isGenerating ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Sparkles className="h-3.5 w-3.5" />
          )}
          <span>
            {isGenerating
              ? 'Generating Deck...'
              : genMode === 'adaptive'
                ? 'Generate Adaptive Deck'
                : 'Generate Flashcard Deck'}
          </span>
        </button>
      </div>

      {generateError && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{generateError}</span>
          </div>
          <button
            type="button"
            onClick={onClearError}
            aria-label="Dismiss flashcard generation error"
            className="p-1 rounded hover:bg-rose-100 text-rose-600"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </form>
  );
}

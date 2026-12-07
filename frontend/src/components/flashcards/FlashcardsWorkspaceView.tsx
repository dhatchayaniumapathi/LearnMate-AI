import { useMemo } from 'react';
import { Layers, Loader2, LogIn } from 'lucide-react';
import { FlashcardDeckList } from '@/components/flashcards/FlashcardDeckList';
import { FlashcardGeneratorPanel } from '@/components/flashcards/FlashcardGeneratorPanel';
import { FlashcardProgressPanel } from '@/components/flashcards/FlashcardProgressPanel';
import { FlashcardStudyPanel } from '@/components/flashcards/FlashcardStudyPanel';
import { useFlashcards } from '@/hooks/useFlashcards';
import type { DocumentResponse } from '@/types/documents';

interface FlashcardsWorkspaceViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  documents: DocumentResponse[];
  onRequestSignIn: () => void;
  onFlashcardActivity?: () => void;
}

export function FlashcardsWorkspaceView({
  isAuthenticated,
  isRestoring,
  documents,
  onRequestSignIn,
  onFlashcardActivity,
}: FlashcardsWorkspaceViewProps) {
  const flashcardsState = useFlashcards({
    isAuthenticated,
    isRestoring,
    onFlashcardActivity,
  });

  const indexedDocs = useMemo(
    () => documents.filter((d) => d.processing_status.toLowerCase() === 'completed'),
    [documents],
  );

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-indigo-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">
          Verifying authenticated access to SM-2 Flashcard Decks
        </p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center mx-auto mb-4">
          <Layers className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to study with SM-2 Spaced Repetition Flashcards
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Generate grounded flashcard decks from your documents or weak topics, study due cards,
          and rate recall on the 0–5 SM-2 scale to schedule optimal reviews.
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

  const isLoadingStudyCards =
    flashcardsState.studyMode === 'due_queue'
      ? flashcardsState.isLoadingDue && !flashcardsState.dueQueue
      : flashcardsState.isLoadingSetDetail;

  const studyError =
    flashcardsState.studyMode === 'due_queue'
      ? flashcardsState.dueError
      : flashcardsState.setDetailError;

  return (
    <div className="space-y-6">
      <FlashcardProgressPanel
        dueQueue={flashcardsState.dueQueue}
        isLoadingDue={flashcardsState.isLoadingDue}
        dueError={flashcardsState.dueError}
        includeNewInDue={flashcardsState.includeNewInDue}
        setProgress={flashcardsState.setProgress}
        activeSet={flashcardsState.activeSet}
        sessionReviews={flashcardsState.sessionReviews}
        onSetIncludeNewInDue={flashcardsState.setIncludeNewInDue}
        onStartDailyDueReview={flashcardsState.startDailyDueReview}
      />

      <FlashcardGeneratorPanel
        indexedDocs={indexedDocs}
        weakTopics={flashcardsState.weakTopics}
        isGenerating={flashcardsState.isGenerating}
        generateError={flashcardsState.generateError}
        onGenerateStandard={flashcardsState.generateStandard}
        onGenerateAdaptive={flashcardsState.generateAdaptive}
        onCancelGeneration={flashcardsState.cancelGeneration}
        onClearError={flashcardsState.clearGenerateError}
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-4">
          <FlashcardDeckList
            decks={flashcardsState.flashcardSets}
            totalSets={flashcardsState.totalSets}
            activeSetId={flashcardsState.activeSetId}
            documents={documents}
            documentFilterId={flashcardsState.documentFilterId}
            cardTypeFilter={flashcardsState.cardTypeFilter}
            difficultyFilter={flashcardsState.difficultyFilter}
            isLoading={flashcardsState.isLoadingSets}
            deletingSetIds={flashcardsState.deletingSetIds}
            error={flashcardsState.setsError}
            onSetDocumentFilter={flashcardsState.setDocumentFilterId}
            onSetCardTypeFilter={flashcardsState.setCardTypeFilter}
            onSetDifficultyFilter={flashcardsState.setDifficultyFilter}
            onSelectDeck={flashcardsState.selectSet}
            onDeleteDeck={flashcardsState.removeSet}
            onRefresh={flashcardsState.refreshAll}
          />
        </div>

        <div className="lg:col-span-8">
          <FlashcardStudyPanel
            studyMode={flashcardsState.studyMode}
            activeSet={flashcardsState.activeSet}
            cards={flashcardsState.studyCards}
            currentCard={flashcardsState.currentCard}
            currentIndex={flashcardsState.currentIndex}
            isFlipped={flashcardsState.isFlipped}
            showHint={flashcardsState.showHint}
            isLoading={isLoadingStudyCards}
            isSubmittingReview={flashcardsState.isSubmittingReview}
            error={studyError}
            reviewError={flashcardsState.reviewError}
            lastReviewResult={flashcardsState.lastReviewResult}
            onSetStudyMode={flashcardsState.setStudyMode}
            onToggleFlip={flashcardsState.toggleFlip}
            onToggleHint={flashcardsState.toggleHint}
            onPrevCard={flashcardsState.prevCard}
            onNextCard={flashcardsState.nextCard}
            onSubmitReview={flashcardsState.submitReview}
            onRetryLoad={() => {
              if (flashcardsState.studyMode === 'due_queue') {
                flashcardsState.refreshDueQueue();
              } else if (flashcardsState.activeSetId) {
                flashcardsState.selectSet(flashcardsState.activeSetId);
              }
            }}
            onClearReviewError={flashcardsState.clearReviewError}
          />
        </div>
      </div>
    </div>
  );
}

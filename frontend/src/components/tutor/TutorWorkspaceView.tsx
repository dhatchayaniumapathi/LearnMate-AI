import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Bot,
  Check,
  Filter,
  Loader2,
  LogIn,
  Send,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { SessionSidebar } from '@/components/tutor/SessionSidebar';
import { TutorMessageBubble } from '@/components/tutor/TutorMessageBubble';
import { useTutorSessions } from '@/hooks/useTutorSessions';
import type { DocumentResponse } from '@/types/documents';
import {
  MAX_TUTOR_QUESTION_CHARS,
  formatExplanationStyle,
  formatLearningDifficulty,
} from '@/utils/tutor';

interface TutorWorkspaceViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  documents: DocumentResponse[];
  onRequestSignIn: () => void;
  onTutorActivity?: () => void;
}

const STARTER_PROMPTS = [
  'Explain the core concepts from my uploaded lecture step by step.',
  'Quiz me on the main definitions and help me reason through them.',
  'What are the most important distinctions I should understand for exams?',
];

export function TutorWorkspaceView({
  isAuthenticated,
  isRestoring,
  documents,
  onRequestSignIn,
  onTutorActivity,
}: TutorWorkspaceViewProps) {
  const tutor = useTutorSessions({
    isAuthenticated,
    isRestoring,
    onTutorActivity,
  });

  const [draft, setDraft] = useState<string>('');
  const [scopedDocIds, setScopedDocIds] = useState<string[]>([]);
  const [topK, setTopK] = useState<number>(5);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const indexedDocs = useMemo(
    () => documents.filter((d) => d.processing_status.toLowerCase() === 'completed'),
    [documents],
  );

  // Sync default document scope when switching sessions
  useEffect(() => {
    if (tutor.mode === 'session' && tutor.activeSession) {
      setScopedDocIds(tutor.activeSession.document_ids ?? []);
    } else if (!tutor.activeSessionId) {
      setScopedDocIds([]);
    }
  }, [tutor.mode, tutor.activeSessionId, tutor.activeSession]);

  // Auto-scroll conversation when new messages arrive
  const messageCount =
    tutor.mode === 'quick_ask'
      ? tutor.quickAskTurns.length
      : tutor.activeSession?.messages.length ?? 0;

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messageCount, tutor.isSending]);

  const toggleDocScope = (docId: string) => {
    setScopedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    );
  };

  const handleSubmit = async (event?: React.FormEvent) => {
    event?.preventDefault();
    if (tutor.isSending) return;
    const textToSend = draft;
    if (!textToSend.trim()) return;

    const ok = await tutor.sendQuestion(textToSend, {
      documentIds: scopedDocIds,
      topK,
    });
    if (ok) {
      setDraft('');
    }
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    }
  };

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-brand-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">
          Verifying authenticated access to the AI Study Tutor
        </p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto mb-4">
          <Bot className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to start an AI Study Tutor session
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Ask grounded questions across your uploaded lecture materials, resume persistent
          study conversations, and receive explanations tailored to your learning profile.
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

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      {/* Persistent Sessions Sidebar */}
      <div className="lg:col-span-4 xl:col-span-3">
        <SessionSidebar
          sessions={tutor.sessions}
          activeSessionId={tutor.activeSessionId}
          isLoading={tutor.isLoadingSessions}
          isCreating={tutor.isCreatingSession}
          isUpdating={tutor.isUpdatingSession}
          deletingSessionIds={tutor.deletingSessionIds}
          error={tutor.sessionsError}
          onRefresh={tutor.refreshSessions}
          onSelectSession={tutor.selectSession}
          onCreateSession={tutor.createSession}
          onUpdateSession={tutor.updateSession}
          onDeleteSession={tutor.removeSession}
        />
      </div>

      {/* Main Conversation Workspace */}
      <div className="lg:col-span-8 xl:col-span-9 bg-white rounded-2xl border border-slate-200/80 shadow-sm flex flex-col min-h-[600px] max-h-[calc(100vh-11rem)] overflow-hidden">
        {/* Conversation Header & Mode Toggle */}
        <div className="p-4 border-b border-slate-100 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-sm font-bold text-slate-900 truncate">
                  {tutor.mode === 'quick_ask'
                    ? 'Quick Ask (Stateless Tutor)'
                    : tutor.activeSession?.title || 'New Learning Session'}
                </h2>
                {tutor.lastPersonalization && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50 border border-indigo-200 text-[10px] font-semibold text-indigo-700">
                    <Sparkles className="h-2.5 w-2.5" />
                    {formatExplanationStyle(tutor.lastPersonalization.explanation_style)} •{' '}
                    {formatLearningDifficulty(tutor.lastPersonalization.difficulty)} •{' '}
                    {tutor.lastPersonalization.preferred_language}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400 mt-0.5">
                {tutor.mode === 'quick_ask'
                  ? 'Calls POST /tutor/ask without saving to conversation history.'
                  : 'Grounded in your indexed course materials with persistent multi-turn memory.'}
              </p>
            </div>

            <div className="flex items-center gap-2">
              <div className="inline-flex rounded-xl bg-slate-100 p-1">
                <button
                  type="button"
                  onClick={() => tutor.setMode('session')}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all ${
                    tutor.mode === 'session'
                      ? 'bg-white text-brand-700 shadow-sm'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Sessions
                </button>
                <button
                  type="button"
                  onClick={() => tutor.setMode('quick_ask')}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all ${
                    tutor.mode === 'quick_ask'
                      ? 'bg-white text-brand-700 shadow-sm'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Quick Ask
                </button>
              </div>

              {tutor.mode === 'session' && tutor.activeSessionId && (
                <button
                  type="button"
                  onClick={tutor.startNewDraftSession}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-[11px] font-semibold text-slate-600 transition-colors"
                >
                  New Chat
                </button>
              )}

              {tutor.mode === 'quick_ask' && tutor.quickAskTurns.length > 0 && (
                <button
                  type="button"
                  onClick={tutor.clearQuickAskHistory}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:text-rose-600 text-[11px] font-semibold text-slate-600"
                >
                  <Trash2 className="h-3 w-3" />
                  Clear
                </button>
              )}
            </div>
          </div>

          {/* Document Scope Filter + Top-K Controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-400 mr-0.5">
                <Filter className="h-3 w-3" />
                Context:
              </span>
              <button
                type="button"
                onClick={() => setScopedDocIds([])}
                className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors ${
                  scopedDocIds.length === 0
                    ? 'bg-brand-50 text-brand-700 border-brand-200 font-semibold'
                    : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
                }`}
              >
                All Indexed ({indexedDocs.length})
              </button>
              {indexedDocs.map((doc) => {
                const selected = scopedDocIds.includes(doc.id);
                return (
                  <button
                    key={doc.id}
                    type="button"
                    onClick={() => toggleDocScope(doc.id)}
                    title={doc.original_filename}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium border max-w-[180px] transition-colors ${
                      selected
                        ? 'bg-brand-600 text-white border-brand-600'
                        : 'bg-white text-slate-600 border-slate-200 hover:border-brand-400'
                    }`}
                  >
                    {selected && <Check className="h-3 w-3 shrink-0" />}
                    <span className="truncate">{doc.original_filename}</span>
                  </button>
                );
              })}
            </div>

            <select
              aria-label="Context chunks top-k"
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="text-[11px] font-medium text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1"
            >
              {[3, 5, 8, 12].map((k) => (
                <option key={k} value={k}>
                  Top {k} chunks
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Message History Area */}
        <div className="flex-1 overflow-y-auto p-5 bg-slate-50/50 space-y-4">
          {tutor.mode === 'session' && tutor.isLoadingDetail ? (
            <div className="py-16 text-center space-y-2" aria-busy="true">
              <Loader2 className="h-6 w-6 text-brand-600 animate-spin mx-auto" />
              <p className="text-xs font-medium text-slate-500">
                Loading conversation history...
              </p>
            </div>
          ) : tutor.mode === 'session' && tutor.detailError ? (
            <div
              role="alert"
              className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
            >
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
                <span>{tutor.detailError}</span>
              </div>
              {tutor.activeSessionId && (
                <button
                  type="button"
                  onClick={() => tutor.selectSession(tutor.activeSessionId!)}
                  className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold"
                >
                  Retry
                </button>
              )}
            </div>
          ) : tutor.mode === 'quick_ask' ? (
            tutor.quickAskTurns.length === 0 ? (
              <div className="py-10 text-center max-w-md mx-auto space-y-3">
                <div className="h-11 w-11 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto">
                  <Bot className="h-5 w-5" />
                </div>
                <p className="text-sm font-bold text-slate-800">Quick Ask Mode</p>
                <p className="text-xs text-slate-500">
                  Ask a standalone question grounded in your uploaded documents. Switch back to
                  Sessions anytime for multi-turn persistent history.
                </p>
              </div>
            ) : (
              tutor.quickAskTurns.map((turn, idx) => (
                <div key={`qa_${idx}`} className="space-y-4">
                  <TutorMessageBubble role="student" content={turn.question} />
                  <TutorMessageBubble
                    role="tutor"
                    content={turn.answer}
                    citations={turn.citations}
                    contextFound={turn.context_found}
                  />
                </div>
              ))
            )
          ) : !tutor.activeSession || tutor.activeSession.messages.length === 0 ? (
            <div className="py-8 text-center max-w-lg mx-auto space-y-4">
              <div className="h-11 w-11 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto">
                <Bot className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-bold text-slate-800">
                  {tutor.activeSession
                    ? `Ready in "${tutor.activeSession.title}"`
                    : 'Start a Personalized Tutoring Conversation'}
                </p>
                <p className="text-xs text-slate-500 mt-1">
                  Ask any question from your indexed course materials. Your conversation history and
                  source citations will be saved automatically.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {STARTER_PROMPTS.map((promptText) => (
                  <button
                    key={promptText}
                    type="button"
                    onClick={() => setDraft(promptText)}
                    className="px-3 py-1.5 rounded-xl bg-white border border-slate-200 hover:border-brand-500 hover:text-brand-700 text-[11px] font-medium text-slate-600 text-left transition-colors shadow-sm"
                  >
                    {promptText}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            tutor.activeSession.messages.map((msg) => (
              <TutorMessageBubble
                key={msg.id}
                role={msg.role}
                content={msg.content}
                citations={msg.citations}
                contextFound={msg.context_found}
                timestamp={msg.created_at}
              />
            ))
          )}

          {tutor.isSending && (
            <div className="flex items-center justify-between gap-3 px-4 py-3 rounded-xl bg-white border border-brand-200/80 shadow-sm text-xs text-slate-700">
              <div className="flex items-center gap-2.5">
                <Loader2 className="h-4 w-4 text-brand-600 animate-spin shrink-0" />
                <span>Retrieving document context and generating tutor response...</span>
              </div>
              <button
                type="button"
                onClick={tutor.cancelActiveRequest}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 hover:bg-slate-50 text-[11px] font-semibold text-slate-600 shrink-0"
              >
                <Square className="h-3 w-3 fill-slate-500" />
                Cancel
              </button>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Send Error Banner */}
        {tutor.sendError && (
          <div
            role="alert"
            className="mx-4 mt-3 px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
              <span>{tutor.sendError}</span>
            </div>
            <button
              type="button"
              onClick={tutor.clearSendError}
              aria-label="Dismiss tutor error"
              className="p-1 rounded hover:bg-rose-100 text-rose-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Message Composer */}
        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="p-4 border-t border-slate-100 bg-white space-y-2"
        >
          <div className="flex items-end gap-2.5">
            <textarea
              rows={2}
              value={draft}
              maxLength={MAX_TUTOR_QUESTION_CHARS}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={tutor.isSending}
              placeholder="Ask a study question... (Enter to send, Shift+Enter for new line)"
              aria-label="Tutor question input"
              className="flex-1 resize-none px-3.5 py-2.5 text-xs rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={tutor.isSending || !draft.trim()}
              aria-label="Send message to AI Study Tutor"
              className="px-4 py-3 rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-sm shrink-0"
            >
              {tutor.isSending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              <span>{tutor.isSending ? 'Sending' : 'Send'}</span>
            </button>
          </div>
          {draft.length > MAX_TUTOR_QUESTION_CHARS - 200 && (
            <p className="text-[10px] text-slate-400 text-right">
              {draft.length} / {MAX_TUTOR_QUESTION_CHARS} characters
            </p>
          )}
        </form>
      </div>
    </div>
  );
}

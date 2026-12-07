import React, { useState } from 'react';
import {
  AlertCircle,
  Edit3,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import type {
  LearningSessionCreateRequest,
  LearningSessionSummaryResponse,
  LearningSessionUpdateRequest,
} from '@/types/tutor';
import { MAX_SESSION_TITLE_CHARS, formatSessionTimestamp } from '@/utils/tutor';

interface SessionSidebarProps {
  sessions: LearningSessionSummaryResponse[];
  activeSessionId: string | null;
  isLoading: boolean;
  isCreating: boolean;
  isUpdating: boolean;
  deletingSessionIds: Record<string, boolean>;
  error: string | null;
  onRefresh: () => void;
  onSelectSession: (sessionId: string) => void;
  onCreateSession: (payload: LearningSessionCreateRequest) => Promise<unknown>;
  onUpdateSession: (
    sessionId: string,
    payload: LearningSessionUpdateRequest,
  ) => Promise<unknown>;
  onDeleteSession: (sessionId: string) => Promise<boolean>;
}

export function SessionSidebar({
  sessions,
  activeSessionId,
  isLoading,
  isCreating,
  isUpdating,
  deletingSessionIds,
  error,
  onRefresh,
  onSelectSession,
  onCreateSession,
  onUpdateSession,
  onDeleteSession,
}: SessionSidebarProps) {
  const [showCreateForm, setShowCreateForm] = useState<boolean>(false);
  const [newTitle, setNewTitle] = useState<string>('');
  const [newTopic, setNewTopic] = useState<string>('');

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState<string>('');
  const [editTopic, setEditTopic] = useState<string>('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const created = await onCreateSession({
      title: newTitle.trim() || null,
      topic: newTopic.trim() || null,
    });
    if (created) {
      setNewTitle('');
      setNewTopic('');
      setShowCreateForm(false);
    }
  };

  const beginEdit = (session: LearningSessionSummaryResponse) => {
    setConfirmDeleteId(null);
    setEditingId(session.id);
    setEditTitle(session.title);
    setEditTopic(session.topic || '');
  };

  const handleEditSubmit = async (e: React.FormEvent, sessionId: string) => {
    e.preventDefault();
    const cleanedTitle = editTitle.trim();
    if (!cleanedTitle) return;
    const updated = await onUpdateSession(sessionId, {
      title: cleanedTitle,
      topic: editTopic.trim() || null,
    });
    if (updated) {
      setEditingId(null);
    }
  };

  return (
    <aside className="bg-white rounded-2xl border border-slate-200/80 shadow-sm flex flex-col overflow-hidden">
      {/* Sidebar Header */}
      <div className="p-4 border-b border-slate-100 flex items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
            Learning Sessions
          </h3>
          <p className="text-[11px] text-slate-400">
            {sessions.length} saved {sessions.length === 1 ? 'thread' : 'threads'}
          </p>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            title="Refresh sessions"
            aria-label="Refresh sessions"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={() => setShowCreateForm((v) => !v)}
            disabled={isCreating}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold transition-colors shadow-sm disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New</span>
          </button>
        </div>
      </div>

      {/* Create Session Inline Form */}
      {showCreateForm && (
        <form
          onSubmit={(e) => void handleCreateSubmit(e)}
          className="p-3.5 border-b border-slate-100 bg-slate-50/80 space-y-2"
        >
          <input
            type="text"
            value={newTitle}
            maxLength={MAX_SESSION_TITLE_CHARS}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Session title (optional)"
            aria-label="New session title"
            className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
          />
          <input
            type="text"
            value={newTopic}
            maxLength={MAX_SESSION_TITLE_CHARS}
            onChange={(e) => setNewTopic(e.target.value)}
            placeholder="Topic focus (optional)"
            aria-label="New session topic"
            className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
          />
          <div className="flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => setShowCreateForm(false)}
              className="px-2.5 py-1 rounded-lg border border-slate-200 bg-white text-[11px] font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isCreating}
              className="px-3 py-1 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-[11px] font-semibold flex items-center gap-1 disabled:opacity-50"
            >
              {isCreating && <Loader2 className="h-3 w-3 animate-spin" />}
              <span>Create</span>
            </button>
          </div>
        </form>
      )}

      {/* Sessions List */}
      <div className="flex-1 overflow-y-auto p-2.5 space-y-1.5 max-h-[540px]">
        {isLoading && sessions.length === 0 ? (
          <div className="space-y-2 p-1" aria-busy="true">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-16 rounded-xl bg-slate-100 animate-pulse" />
            ))}
          </div>
        ) : error ? (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-2">
            <div className="flex items-start gap-2">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={onRefresh}
              className="px-2.5 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-[11px] font-semibold"
            >
              Retry
            </button>
          </div>
        ) : sessions.length === 0 ? (
          <div className="py-8 px-3 text-center">
            <MessageSquare className="h-6 w-6 text-slate-300 mx-auto mb-2" />
            <p className="text-xs font-semibold text-slate-600">No saved sessions yet</p>
            <p className="text-[11px] text-slate-400 mt-1">
              Ask a question below to automatically start a persistent tutoring thread, or click New.
            </p>
          </div>
        ) : (
          sessions.map((session) => {
            const isSelected = session.id === activeSessionId;
            const isDeleting = Boolean(deletingSessionIds[session.id]);
            const isEditing = editingId === session.id;
            const isConfirmingDelete = confirmDeleteId === session.id;

            if (isEditing) {
              return (
                <form
                  key={session.id}
                  onSubmit={(e) => void handleEditSubmit(e, session.id)}
                  className="p-2.5 rounded-xl bg-slate-50 border border-brand-200 space-y-2"
                >
                  <input
                    type="text"
                    value={editTitle}
                    maxLength={MAX_SESSION_TITLE_CHARS}
                    onChange={(e) => setEditTitle(e.target.value)}
                    placeholder="Session title"
                    aria-label="Edit session title"
                    className="w-full px-2 py-1 text-xs rounded-lg border border-slate-200 bg-white"
                  />
                  <input
                    type="text"
                    value={editTopic}
                    maxLength={MAX_SESSION_TITLE_CHARS}
                    onChange={(e) => setEditTopic(e.target.value)}
                    placeholder="Topic (optional)"
                    aria-label="Edit session topic"
                    className="w-full px-2 py-1 text-xs rounded-lg border border-slate-200 bg-white"
                  />
                  <div className="flex justify-end gap-1.5">
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="px-2 py-1 rounded-md text-[11px] border border-slate-200 bg-white text-slate-600"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={isUpdating || !editTitle.trim()}
                      className="px-2.5 py-1 rounded-md text-[11px] bg-brand-600 text-white font-semibold disabled:opacity-50"
                    >
                      Save
                    </button>
                  </div>
                </form>
              );
            }

            return (
              <div
                key={session.id}
                className={`group rounded-xl border p-3 transition-all ${
                  isSelected
                    ? 'bg-brand-50/80 border-brand-200 shadow-sm'
                    : 'bg-white border-slate-200/70 hover:bg-slate-50'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => onSelectSession(session.id)}
                    className="flex-1 text-left min-w-0"
                  >
                    <p
                      className={`text-xs font-bold truncate ${
                        isSelected ? 'text-brand-800' : 'text-slate-800'
                      }`}
                      title={session.title}
                    >
                      {session.title}
                    </p>
                    {session.topic && (
                      <span className="inline-block mt-1 text-[10px] font-medium px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-100">
                        {session.topic}
                      </span>
                    )}
                    {session.last_message_preview && (
                      <p className="text-[11px] text-slate-500 mt-1 line-clamp-2">
                        {session.last_message_preview}
                      </p>
                    )}
                    <p className="text-[10px] text-slate-400 mt-1.5">
                      {session.message_count} msgs • {formatSessionTimestamp(session.updated_at)}
                    </p>
                  </button>

                  <div className="flex items-center gap-1 shrink-0">
                    {isConfirmingDelete ? (
                      <div className="flex flex-col gap-1">
                        <button
                          type="button"
                          disabled={isDeleting}
                          onClick={() => {
                            void onDeleteSession(session.id).then((ok) => {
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
                      <>
                        <button
                          type="button"
                          onClick={() => beginEdit(session)}
                          aria-label={`Edit ${session.title}`}
                          className="p-1 rounded-md text-slate-400 hover:text-brand-600 hover:bg-white transition-colors"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(session.id)}
                          aria-label={`Delete ${session.title}`}
                          className="p-1 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}

import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Check,
  Copy,
  FileText,
  Loader2,
  LogIn,
  RefreshCw,
  Search,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { useNotes } from '@/hooks/useNotes';
import type { DocumentResponse } from '@/types/documents';
import type { NoteType } from '@/types/notes';
import {
  MAX_NOTE_METADATA_CHARS,
  NOTE_TYPE_OPTIONS,
  extractNotePreview,
  filterNotesLocally,
  formatNoteTimestamp,
  formatNoteTypeLabel,
} from '@/utils/notes';

interface NotesWorkspaceViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  documents: DocumentResponse[];
  onRequestSignIn: () => void;
  onNotesChanged?: () => void;
}

export function NotesWorkspaceView({
  isAuthenticated,
  isRestoring,
  documents,
  onRequestSignIn,
  onNotesChanged,
}: NotesWorkspaceViewProps) {
  const notesState = useNotes({
    isAuthenticated,
    isRestoring,
    onNotesChanged,
  });

  const indexedDocs = useMemo(
    () => documents.filter((d) => d.processing_status.toLowerCase() === 'completed'),
    [documents],
  );

  const [sourceDocId, setSourceDocId] = useState<string>('');
  const [noteType, setNoteType] = useState<NoteType>('quick_summary');
  const [topic, setTopic] = useState<string>('');
  const [customTitle, setCustomTitle] = useState<string>('');
  const [topK, setTopK] = useState<number>(12);
  const [localSearch, setLocalSearch] = useState<string>('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    if (!sourceDocId && indexedDocs.length > 0) {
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
  }, [indexedDocs, sourceDocId]);

  const filteredNotes = useMemo(
    () => filterNotesLocally(notesState.notes, localSearch),
    [notesState.notes, localSearch],
  );

  const handleGenerate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (notesState.isGenerating) return;
    const created = await notesState.generate({
      documentId: sourceDocId,
      noteType,
      topic,
      title: customTitle,
      topK,
    });
    if (created) {
      setTopic('');
      setCustomTitle('');
    }
  };

  const handleCopyContent = async (noteId: string, content: string) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedId(noteId);
      window.setTimeout(() => setCopiedId((prev) => (prev === noteId ? null : prev)), 2000);
    } catch {
      // Clipboard API unavailable; ignore gracefully
    }
  };

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-brand-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">Verifying access to your study notes</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto mb-4">
          <BookOpen className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to generate and review Study Notes
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Generate Quick Summaries, Detailed Notes, Topic-wise breakdowns, and Revision sheets
          grounded strictly in your uploaded course documents.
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

  const activeNote = notesState.selectedNote;

  return (
    <div className="space-y-6">
      {/* Note Generation Form */}
      <form
        onSubmit={(e) => void handleGenerate(e)}
        className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-brand-600" />
              Generate Grounded Study Notes
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Creates persistent Markdown notes from an indexed course document
            </p>
          </div>

          {notesState.isGenerating && (
            <button
              type="button"
              onClick={notesState.cancelGeneration}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 text-xs font-semibold text-slate-600"
            >
              <Square className="h-3 w-3 fill-slate-500" />
              Cancel
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Source Document
            </label>
            <select
              aria-label="Source document for notes"
              value={sourceDocId}
              onChange={(e) => setSourceDocId(e.target.value)}
              disabled={indexedDocs.length === 0 || notesState.isGenerating}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
            >
              {indexedDocs.length === 0 ? (
                <option value="">No indexed documents available</option>
              ) : (
                indexedDocs.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.original_filename}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Note Format
            </label>
            <select
              aria-label="Note format"
              value={noteType}
              onChange={(e) => setNoteType(e.target.value as NoteType)}
              disabled={notesState.isGenerating}
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
            >
              {NOTE_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Topic Focus (Optional)
            </label>
            <input
              type="text"
              value={topic}
              maxLength={MAX_NOTE_METADATA_CHARS}
              onChange={(e) => setTopic(e.target.value)}
              disabled={notesState.isGenerating}
              placeholder="e.g., Oxidative phosphorylation"
              className="w-full text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
              Custom Title &amp; Chunks
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={customTitle}
                maxLength={MAX_NOTE_METADATA_CHARS}
                onChange={(e) => setCustomTitle(e.target.value)}
                disabled={notesState.isGenerating}
                placeholder="Auto-generated if blank"
                className="flex-1 min-w-0 text-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
              />
              <select
                aria-label="Context chunks top-k"
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                disabled={notesState.isGenerating}
                className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2"
              >
                {[6, 12, 20, 30].map((k) => (
                  <option key={k} value={k}>
                    {k}c
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[11px] text-slate-400">
            {NOTE_TYPE_OPTIONS.find((opt) => opt.value === noteType)?.description}
          </p>
          <button
            type="submit"
            disabled={notesState.isGenerating || !sourceDocId}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-xs font-semibold transition-colors shadow-sm"
          >
            {notesState.isGenerating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            <span>{notesState.isGenerating ? 'Generating Notes...' : 'Generate Notes'}</span>
          </button>
        </div>

        {notesState.generateError && (
          <div
            role="alert"
            className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
              <span>{notesState.generateError}</span>
            </div>
            <button
              type="button"
              onClick={notesState.clearGenerateError}
              aria-label="Dismiss notes generation error"
              className="p-1 rounded hover:bg-rose-100 text-rose-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </form>

      {/* Notes Library & Reader Split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Saved Notes List */}
        <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Saved Notes ({notesState.totalNotes})
              </h3>
              <p className="text-[11px] text-slate-400">Filter by document, format, or keyword</p>
            </div>
            <button
              type="button"
              onClick={notesState.refresh}
              disabled={notesState.isLoadingList}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-brand-500 text-xs font-semibold text-slate-600 disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${notesState.isLoadingList ? 'animate-spin' : ''}`}
              />
              <span>Refresh</span>
            </button>
          </div>

          <div className="space-y-2">
            <div className="relative">
              <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={localSearch}
                onChange={(e) => setLocalSearch(e.target.value)}
                placeholder="Search saved notes..."
                aria-label="Filter saved notes"
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <select
                aria-label="Filter notes by document"
                value={notesState.documentFilterId ?? ''}
                onChange={(e) => notesState.setDocumentFilterId(e.target.value || null)}
                className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
              >
                <option value="">All Documents</option>
                {documents.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.original_filename}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter notes by format"
                value={notesState.noteTypeFilter ?? ''}
                onChange={(e) =>
                  notesState.setNoteTypeFilter((e.target.value as NoteType) || null)
                }
                className="text-xs rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5"
              >
                <option value="">All Formats</option>
                {NOTE_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {notesState.deleteError && (
            <div
              role="alert"
              className="p-3 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-2 text-xs text-rose-800"
            >
              <span>{notesState.deleteError}</span>
              <button
                type="button"
                onClick={notesState.clearDeleteError}
                className="p-0.5 rounded hover:bg-rose-100"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {notesState.isLoadingList && notesState.notes.length === 0 ? (
            <div className="space-y-2.5" aria-busy="true">
              {[0, 1, 2].map((idx) => (
                <div key={idx} className="h-20 rounded-xl bg-slate-100 animate-pulse" />
              ))}
            </div>
          ) : notesState.listError ? (
            <div
              role="alert"
              className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-2"
            >
              <p>{notesState.listError}</p>
              <button
                type="button"
                onClick={notesState.refresh}
                className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold"
              >
                Retry
              </button>
            </div>
          ) : filteredNotes.length === 0 ? (
            <div className="py-8 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
              <BookOpen className="h-6 w-6 text-slate-400 mx-auto mb-2" />
              <p className="text-xs font-semibold text-slate-700">
                {notesState.notes.length === 0
                  ? 'No study notes generated yet'
                  : 'No notes match your search filter'}
              </p>
              <p className="text-[11px] text-slate-400 mt-1">
                {notesState.notes.length === 0
                  ? 'Select an indexed document above and click Generate Notes.'
                  : 'Clear the keyword search or format filter to see all saved notes.'}
              </p>
            </div>
          ) : (
            <div className="space-y-2 max-h-[520px] overflow-y-auto pr-1">
              {filteredNotes.map((note) => {
                const isSelected = activeNote?.id === note.id;
                const isDeleting = Boolean(notesState.deletingIds[note.id]);
                const isConfirming = confirmDeleteId === note.id;

                return (
                  <div
                    key={note.id}
                    className={`rounded-xl border p-3 transition-all ${
                      isSelected
                        ? 'bg-brand-50/80 border-brand-200 shadow-sm'
                        : 'bg-white border-slate-200/70 hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => notesState.selectNote(note.id)}
                        className="flex-1 text-left min-w-0"
                      >
                        <p className="text-xs font-bold text-slate-900 truncate">{note.title}</p>
                        <div className="flex flex-wrap items-center gap-1.5 mt-1">
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100">
                            {formatNoteTypeLabel(note.note_type)}
                          </span>
                          {note.topic && (
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                              {note.topic}
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-slate-500 mt-1.5 line-clamp-2">
                          {extractNotePreview(note.content)}
                        </p>
                        <p className="text-[10px] text-slate-400 mt-1.5 truncate">
                          {note.source_filename || 'Source document'} •{' '}
                          {formatNoteTimestamp(note.created_at)}
                        </p>
                      </button>

                      {isConfirming ? (
                        <div className="flex flex-col gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={isDeleting}
                            onClick={() => {
                              void notesState.removeNote(note.id).then((ok) => {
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
                          onClick={() => setConfirmDeleteId(note.id)}
                          aria-label={`Delete ${note.title}`}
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

        {/* Selected Note Reader */}
        <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 min-h-[420px]">
          {notesState.isLoadingDetail && !activeNote ? (
            <div className="py-16 text-center space-y-2" aria-busy="true">
              <Loader2 className="h-6 w-6 text-brand-600 animate-spin mx-auto" />
              <p className="text-xs text-slate-500">Loading note content...</p>
            </div>
          ) : notesState.detailError ? (
            <div role="alert" className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
              {notesState.detailError}
            </div>
          ) : !activeNote ? (
            <div className="py-16 text-center space-y-2">
              <FileText className="h-8 w-8 text-slate-300 mx-auto" />
              <p className="text-sm font-semibold text-slate-700">Select a note to read</p>
              <p className="text-xs text-slate-400">
                Choose a saved study note on the left or generate a new note from your documents.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-slate-100">
                <div className="space-y-1.5 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                      {formatNoteTypeLabel(activeNote.note_type)}
                    </span>
                    {activeNote.topic && (
                      <span className="text-[10px] font-medium px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-600">
                        Topic: {activeNote.topic}
                      </span>
                    )}
                  </div>
                  <h3 className="text-base font-bold text-slate-900">{activeNote.title}</h3>
                  <p className="text-[11px] text-slate-400">
                    Source: {activeNote.source_filename || activeNote.document_id} • Generated{' '}
                    {formatNoteTimestamp(activeNote.created_at)}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => void handleCopyContent(activeNote.id, activeNote.content)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-xs font-semibold text-slate-700 transition-colors shrink-0"
                >
                  {copiedId === activeNote.id ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                      <span>Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      <span>Copy Markdown</span>
                    </>
                  )}
                </button>
              </div>

              <div className="text-xs text-slate-800 leading-relaxed whitespace-pre-wrap bg-slate-50/70 border border-slate-100 rounded-xl p-4 max-h-[520px] overflow-y-auto font-sans">
                {activeNote.content}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

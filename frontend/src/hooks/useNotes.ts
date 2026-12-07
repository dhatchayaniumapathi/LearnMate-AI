import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import { deleteNote, generateNotes, getNote, listNotes } from '@/api/notes';
import type { NoteResponse, NoteType } from '@/types/notes';
import { validateNoteGenerateInput } from '@/utils/notes';

export interface UseNotesOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  onNotesChanged?: () => void;
}

export interface UseNotesResult {
  notes: NoteResponse[];
  totalNotes: number;
  selectedNote: NoteResponse | null;
  documentFilterId: string | null;
  noteTypeFilter: NoteType | null;
  isLoadingList: boolean;
  isLoadingDetail: boolean;
  isGenerating: boolean;
  deletingIds: Record<string, boolean>;
  listError: string | null;
  detailError: string | null;
  generateError: string | null;
  deleteError: string | null;
  setDocumentFilterId: (docId: string | null) => void;
  setNoteTypeFilter: (noteType: NoteType | null) => void;
  refresh: () => void;
  selectNote: (noteId: string) => void;
  generate: (input: {
    documentId: string;
    noteType: NoteType;
    topic?: string;
    title?: string;
    topK?: number;
  }) => Promise<NoteResponse | null>;
  cancelGeneration: () => void;
  removeNote: (noteId: string) => Promise<boolean>;
  clearGenerateError: () => void;
  clearDeleteError: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useNotes({
  isAuthenticated,
  isRestoring,
  onNotesChanged,
}: UseNotesOptions): UseNotesResult {
  const [notes, setNotes] = useState<NoteResponse[]>([]);
  const [totalNotes, setTotalNotes] = useState<number>(0);
  const [selectedNoteId, setSelectedNoteId] = useState<string | null>(null);
  const [selectedNote, setSelectedNote] = useState<NoteResponse | null>(null);

  const [documentFilterId, setDocumentFilterId] = useState<string | null>(null);
  const [noteTypeFilter, setNoteTypeFilter] = useState<NoteType | null>(null);

  const [isLoadingList, setIsLoadingList] = useState<boolean>(false);
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false);
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [deletingIds, setDeletingIds] = useState<Record<string, boolean>>({});

  const [listError, setListError] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const notesRef = useRef<NoteResponse[]>([]);
  notesRef.current = notes;

  const selectedNoteIdRef = useRef<string | null>(null);
  selectedNoteIdRef.current = selectedNoteId;

  const onNotesChangedRef = useRef(onNotesChanged);
  onNotesChangedRef.current = onNotesChanged;

  const generateInFlightRef = useRef<boolean>(false);
  const generateControllerRef = useRef<AbortController | null>(null);
  const detailControllerRef = useRef<AbortController | null>(null);

  const refresh = useCallback(() => setReloadNonce((n) => n + 1), []);
  const clearGenerateError = useCallback(() => setGenerateError(null), []);
  const clearDeleteError = useCallback(() => setDeleteError(null), []);

  const cancelGeneration = useCallback(() => {
    generateControllerRef.current?.abort();
    generateControllerRef.current = null;
    generateInFlightRef.current = false;
    setIsGenerating(false);
  }, []);

  // Load filtered notes list
  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      generateControllerRef.current?.abort();
      detailControllerRef.current?.abort();
      generateInFlightRef.current = false;
      setNotes([]);
      setTotalNotes(0);
      setSelectedNoteId(null);
      setSelectedNote(null);
      setListError(null);
      setDetailError(null);
      setGenerateError(null);
      setDeleteError(null);
      setIsLoadingList(false);
      setIsLoadingDetail(false);
      setIsGenerating(false);
      return;
    }

    const controller = new AbortController();
    setIsLoadingList(true);
    setListError(null);

    listNotes(
      {
        document_id: documentFilterId,
        note_type: noteTypeFilter,
        limit: 50,
        offset: 0,
      },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setNotes(res.notes);
        setTotalNotes(res.total);

        const currentId = selectedNoteIdRef.current;
        if (currentId) {
          const match = res.notes.find((n) => n.id === currentId);
          if (match) {
            setSelectedNote(match);
            return;
          }
        }
        if (res.notes.length > 0) {
          setSelectedNoteId(res.notes[0].id);
          setSelectedNote(res.notes[0]);
        } else {
          setSelectedNoteId(null);
          setSelectedNote(null);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setListError(getErrorMessage(err, 'Unable to load your study notes.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingList(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, documentFilterId, noteTypeFilter, reloadNonce]);

  useEffect(() => {
    return () => {
      generateControllerRef.current?.abort();
      detailControllerRef.current?.abort();
    };
  }, []);

  const selectNote = useCallback(
    (noteId: string) => {
      setSelectedNoteId(noteId);
      setDetailError(null);

      const cached = notes.find((n) => n.id === noteId);
      if (cached) {
        setSelectedNote(cached);
      }

      detailControllerRef.current?.abort();
      const controller = new AbortController();
      detailControllerRef.current = controller;
      setIsLoadingDetail(true);

      getNote(noteId, controller.signal)
        .then((fresh) => {
          if (controller.signal.aborted) return;
          setSelectedNote(fresh);
          setNotes((prev) => prev.map((n) => (n.id === noteId ? fresh : n)));
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return;
          if (controller.signal.aborted) return;
          setDetailError(getErrorMessage(err, 'Unable to retrieve note details.'));
        })
        .finally(() => {
          if (detailControllerRef.current === controller) {
            setIsLoadingDetail(false);
          }
        });
    },
    [notes],
  );

  const generate = useCallback(
    async (input: {
      documentId: string;
      noteType: NoteType;
      topic?: string;
      title?: string;
      topK?: number;
    }): Promise<NoteResponse | null> => {
      if (!isAuthenticated) {
        setGenerateError('Please sign in to generate study notes.');
        return null;
      }
      if (generateInFlightRef.current) {
        return null;
      }

      const validation = validateNoteGenerateInput(input);
      if (!validation.valid) {
        setGenerateError(validation.error);
        return null;
      }

      const controller = new AbortController();
      generateControllerRef.current = controller;
      generateInFlightRef.current = true;
      setIsGenerating(true);
      setGenerateError(null);

      try {
        const created = await generateNotes(validation.payload, controller.signal);
        if (controller.signal.aborted) return null;
        setNotes((prev) => [created, ...prev.filter((n) => n.id !== created.id)]);
        setTotalNotes((prev) => prev + 1);
        setSelectedNoteId(created.id);
        setSelectedNote(created);
        onNotesChangedRef.current?.();
        return created;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          setGenerateError('Note generation cancelled.');
          return null;
        }
        if (controller.signal.aborted) return null;
        setGenerateError(getErrorMessage(err, 'Failed to generate study notes.'));
        return null;
      } finally {
        if (generateControllerRef.current === controller) {
          generateControllerRef.current = null;
        }
        generateInFlightRef.current = false;
        setIsGenerating(false);
      }
    },
    [isAuthenticated],
  );

  const removeNote = useCallback(async (noteId: string): Promise<boolean> => {
    if (!isAuthenticated) return false;
    setDeleteError(null);
    setDeletingIds((prev) => ({ ...prev, [noteId]: true }));
    try {
      await deleteNote(noteId);
      const remaining = notesRef.current.filter((n) => n.id !== noteId);
      const nextNote = remaining.length > 0 ? remaining[0] : null;
      setNotes(remaining);
      setTotalNotes((prev) => Math.max(0, prev - 1));
      if (selectedNoteIdRef.current === noteId) {
        setSelectedNoteId(nextNote ? nextNote.id : null);
        setSelectedNote(nextNote);
      }
      onNotesChangedRef.current?.();
      return true;
    } catch (err: unknown) {
      setDeleteError(getErrorMessage(err, 'Failed to delete note.'));
      return false;
    } finally {
      setDeletingIds((prev) => {
        const next = { ...prev };
        delete next[noteId];
        return next;
      });
    }
  }, [isAuthenticated]);

  return {
    notes,
    totalNotes,
    selectedNote,
    documentFilterId,
    noteTypeFilter,
    isLoadingList,
    isLoadingDetail,
    isGenerating,
    deletingIds,
    listError,
    detailError,
    generateError,
    deleteError,
    setDocumentFilterId,
    setNoteTypeFilter,
    refresh,
    selectNote,
    generate,
    cancelGeneration,
    removeNote,
    clearGenerateError,
    clearDeleteError,
  };
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  deleteDocument,
  listDocuments,
  retryDocumentProcessing,
  uploadDocument,
} from '@/api/documents';
import type { DocumentResponse } from '@/types/documents';
import { isDocumentProcessing, validateDocumentFile } from '@/utils/documents';

export interface UseDocumentsOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  onDocumentsChanged?: () => void;
}

export interface UseDocumentsResult {
  documents: DocumentResponse[];
  isLoading: boolean;
  error: string | null;
  isUploading: boolean;
  uploadError: string | null;
  actionError: string | null;
  busyDocIds: Record<string, boolean>;
  hasProcessingDocuments: boolean;
  refresh: () => void;
  uploadFile: (file: File) => Promise<boolean>;
  removeDocument: (documentId: string) => Promise<boolean>;
  retryDocument: (documentId: string) => Promise<boolean>;
  clearUploadError: () => void;
  clearActionError: () => void;
}

const POLL_INTERVAL_MS = 2500;

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useDocuments({
  isAuthenticated,
  isRestoring,
  onDocumentsChanged,
}: UseDocumentsOptions): UseDocumentsResult {
  const [documents, setDocuments] = useState<DocumentResponse[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyDocIds, setBusyDocIds] = useState<Record<string, boolean>>({});
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const onDocumentsChangedRef = useRef(onDocumentsChanged);
  onDocumentsChangedRef.current = onDocumentsChanged;
  const hadActiveDocsRef = useRef<boolean>(false);

  const hasProcessingDocuments = documents.some((doc) =>
    isDocumentProcessing(doc.processing_status),
  );

  const refresh = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  const clearUploadError = useCallback(() => setUploadError(null), []);
  const clearActionError = useCallback(() => setActionError(null), []);

  // Initial / refresh load
  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      setDocuments([]);
      setError(null);
      setUploadError(null);
      setActionError(null);
      setIsLoading(false);
      hadActiveDocsRef.current = false;
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setError(null);

    listDocuments(controller.signal)
      .then((docs) => {
        if (controller.signal.aborted) return;
        setDocuments(docs);
        hadActiveDocsRef.current = docs.some((d) =>
          isDocumentProcessing(d.processing_status),
        );
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setDocuments([]);
        setError(extractErrorMessage(err, 'Unable to load your documents.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, reloadNonce]);

  // Automatic status polling while any document is extracting / chunking / indexing
  useEffect(() => {
    if (!isAuthenticated || isRestoring || !hasProcessingDocuments) {
      return;
    }

    let cancelled = false;
    const controller = new AbortController();

    const timer = window.setInterval(() => {
      listDocuments(controller.signal)
        .then((docs) => {
          if (cancelled || controller.signal.aborted) return;
          setDocuments(docs);
          const stillProcessing = docs.some((d) =>
            isDocumentProcessing(d.processing_status),
          );
          if (hadActiveDocsRef.current && !stillProcessing) {
            onDocumentsChangedRef.current?.();
          }
          hadActiveDocsRef.current = stillProcessing;
        })
        .catch(() => {
          // Transient polling errors do not wipe current list; next interval retries
        });
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
      controller.abort();
    };
  }, [isAuthenticated, isRestoring, hasProcessingDocuments]);

  const uploadFile = useCallback(
    async (file: File): Promise<boolean> => {
      setUploadError(null);
      setActionError(null);

      const validation = validateDocumentFile(file);
      if (!validation.valid) {
        setUploadError(validation.error);
        return false;
      }

      setIsUploading(true);
      try {
        const created = await uploadDocument(file);
        hadActiveDocsRef.current = true;
        setDocuments((prev) => [created, ...prev.filter((d) => d.id !== created.id)]);
        return true;
      } catch (err: unknown) {
        setUploadError(extractErrorMessage(err, 'Failed to upload document.'));
        return false;
      } finally {
        setIsUploading(false);
      }
    },
    [],
  );

  const removeDocument = useCallback(async (documentId: string): Promise<boolean> => {
    setActionError(null);
    setBusyDocIds((prev) => ({ ...prev, [documentId]: true }));
    try {
      await deleteDocument(documentId);
      setDocuments((prev) => prev.filter((doc) => doc.id !== documentId));
      onDocumentsChangedRef.current?.();
      return true;
    } catch (err: unknown) {
      setActionError(extractErrorMessage(err, 'Failed to delete document.'));
      return false;
    } finally {
      setBusyDocIds((prev) => {
        const next = { ...prev };
        delete next[documentId];
        return next;
      });
    }
  }, []);

  const retryDocument = useCallback(async (documentId: string): Promise<boolean> => {
    setActionError(null);
    setBusyDocIds((prev) => ({ ...prev, [documentId]: true }));
    try {
      const updated = await retryDocumentProcessing(documentId);
      hadActiveDocsRef.current = true;
      setDocuments((prev) =>
        prev.map((doc) => (doc.id === documentId ? updated : doc)),
      );
      return true;
    } catch (err: unknown) {
      setActionError(extractErrorMessage(err, 'Failed to retry document processing.'));
      return false;
    } finally {
      setBusyDocIds((prev) => {
        const next = { ...prev };
        delete next[documentId];
        return next;
      });
    }
  }, []);

  return {
    documents,
    isLoading,
    error,
    isUploading,
    uploadError,
    actionError,
    busyDocIds,
    hasProcessingDocuments,
    refresh,
    uploadFile,
    removeDocument,
    retryDocument,
    clearUploadError,
    clearActionError,
  };
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import { searchDocuments } from '@/api/documents';
import type { SearchResponse } from '@/types/documents';
import { MAX_SEARCH_QUERY_CHARS } from '@/utils/documents';

export interface UseSemanticSearchOptions {
  isAuthenticated: boolean;
  initialTopK?: number;
}

export interface UseSemanticSearchResult {
  query: string;
  topK: number;
  selectedDocumentIds: string[];
  results: SearchResponse | null;
  isSearching: boolean;
  error: string | null;
  hasSearched: boolean;
  setQuery: (query: string) => void;
  setTopK: (topK: number) => void;
  setSelectedDocumentIds: (docIds: string[]) => void;
  toggleDocumentFilter: (docId: string) => void;
  clearDocumentFilters: () => void;
  executeSearch: (overrides?: {
    query?: string;
    documentIds?: string[];
    topK?: number;
  }) => Promise<boolean>;
  clearResults: () => void;
}

export function useSemanticSearch({
  isAuthenticated,
  initialTopK = 8,
}: UseSemanticSearchOptions): UseSemanticSearchResult {
  const [query, setQuery] = useState<string>('');
  const [topK, setTopK] = useState<number>(initialTopK);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [isSearching, setIsSearching] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState<boolean>(false);

  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!isAuthenticated) {
      abortControllerRef.current?.abort();
      setResults(null);
      setError(null);
      setIsSearching(false);
      setHasSearched(false);
      setSelectedDocumentIds([]);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const toggleDocumentFilter = useCallback((docId: string) => {
    setSelectedDocumentIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    );
  }, []);

  const clearDocumentFilters = useCallback(() => {
    setSelectedDocumentIds([]);
  }, []);

  const clearResults = useCallback(() => {
    abortControllerRef.current?.abort();
    setResults(null);
    setError(null);
    setIsSearching(false);
    setHasSearched(false);
  }, []);

  const executeSearch = useCallback(
    async (overrides?: {
      query?: string;
      documentIds?: string[];
      topK?: number;
    }): Promise<boolean> => {
      if (!isAuthenticated) {
        setError('Please sign in to search your uploaded study materials.');
        return false;
      }

      const rawQuery = overrides?.query !== undefined ? overrides.query : query;
      const trimmed = rawQuery.trim();
      if (!trimmed) {
        setError('Enter a search query to search your study materials.');
        return false;
      }
      if (trimmed.length > MAX_SEARCH_QUERY_CHARS) {
        setError(`Search query must be ${MAX_SEARCH_QUERY_CHARS} characters or fewer.`);
        return false;
      }

      if (overrides?.query !== undefined) {
        setQuery(overrides.query);
      }
      const effectiveDocIds =
        overrides?.documentIds !== undefined
          ? overrides.documentIds
          : selectedDocumentIds;
      if (overrides?.documentIds !== undefined) {
        setSelectedDocumentIds(overrides.documentIds);
      }
      const effectiveTopK = overrides?.topK !== undefined ? overrides.topK : topK;

      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setIsSearching(true);
      setError(null);
      setHasSearched(true);

      try {
        const response = await searchDocuments(
          {
            query: trimmed,
            top_k: effectiveTopK,
            document_ids: effectiveDocIds.length > 0 ? effectiveDocIds : null,
          },
          controller.signal,
        );
        if (controller.signal.aborted) return false;
        setResults(response);
        return true;
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return false;
        }
        if (controller.signal.aborted) return false;
        setResults(null);
        if (err instanceof ApiError) {
          setError(err.message);
        } else if (err instanceof Error && err.message) {
          setError(err.message);
        } else {
          setError('Semantic search failed. Please try again.');
        }
        return false;
      } finally {
        if (abortControllerRef.current === controller) {
          setIsSearching(false);
        }
      }
    },
    [isAuthenticated, query, selectedDocumentIds, topK],
  );

  return {
    query,
    topK,
    selectedDocumentIds,
    results,
    isSearching,
    error,
    hasSearched,
    setQuery,
    setTopK,
    setSelectedDocumentIds,
    toggleDocumentFilter,
    clearDocumentFilters,
    executeSearch,
    clearResults,
  };
}

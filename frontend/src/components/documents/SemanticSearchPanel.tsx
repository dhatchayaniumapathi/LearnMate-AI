import React from 'react';
import {
  AlertCircle,
  BookOpen,
  Check,
  FileText,
  Filter,
  Loader2,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import type { UseSemanticSearchResult } from '@/hooks/useSemanticSearch';
import type { DocumentResponse } from '@/types/documents';
import { formatChunkProvenance, formatSimilarityPct } from '@/utils/documents';

interface SemanticSearchPanelProps {
  documents: DocumentResponse[];
  search: UseSemanticSearchResult;
  title?: string;
  onClose?: () => void;
  onOpenDocumentHub?: () => void;
}

const TOP_K_OPTIONS = [5, 8, 12, 20];

export function SemanticSearchPanel({
  documents,
  search,
  title = 'Semantic Search Across Course Materials',
  onClose,
  onOpenDocumentHub,
}: SemanticSearchPanelProps) {
  const {
    query,
    topK,
    selectedDocumentIds,
    results,
    isSearching,
    error,
    hasSearched,
    setQuery,
    setTopK,
    toggleDocumentFilter,
    clearDocumentFilters,
    executeSearch,
    clearResults,
  } = search;

  const indexedDocs = documents.filter(
    (doc) => doc.processing_status.toLowerCase() === 'completed',
  );

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    void executeSearch();
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
            <Sparkles className="h-4.5 w-4.5" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-slate-900">{title}</h3>
            <p className="text-[11px] text-slate-400">
              Vector similarity search across active indexed chunks with page &amp; section provenance
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {onOpenDocumentHub && (
            <button
              type="button"
              onClick={onOpenDocumentHub}
              className="px-3 py-1.5 rounded-lg border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-xs font-semibold text-slate-600 transition-colors"
            >
              Open Document Hub
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close search results"
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* Search Form */}
      <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row gap-2.5">
        <div className="relative flex-1">
          <Search className="absolute left-3.5 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask or search a concept (e.g., oxidative phosphorylation, Paxos quorum)..."
            aria-label="Semantic search query"
            className="w-full pl-10 pr-9 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500 transition-all"
          />
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                clearResults();
              }}
              aria-label="Clear search query"
              className="absolute right-2.5 top-2 p-0.5 rounded text-slate-400 hover:text-slate-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        <div className="flex items-center gap-2">
          <select
            aria-label="Maximum results"
            value={topK}
            onChange={(e) => setTopK(Number(e.target.value))}
            className="text-xs font-medium text-slate-700 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
          >
            {TOP_K_OPTIONS.map((k) => (
              <option key={k} value={k}>
                Top {k} chunks
              </option>
            ))}
          </select>

          <button
            type="submit"
            disabled={isSearching || !query.trim()}
            className="px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-sm"
          >
            {isSearching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Search className="h-3.5 w-3.5" />
            )}
            <span>{isSearching ? 'Searching...' : 'Search'}</span>
          </button>
        </div>
      </form>

      {/* Document Scope Filters */}
      {indexedDocs.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-400 mr-1">
            <Filter className="h-3 w-3" />
            Scope:
          </span>
          <button
            type="button"
            onClick={clearDocumentFilters}
            className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors ${
              selectedDocumentIds.length === 0
                ? 'bg-brand-50 text-brand-700 border-brand-200 font-semibold'
                : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
            }`}
          >
            All Indexed ({indexedDocs.length})
          </button>
          {indexedDocs.map((doc) => {
            const selected = selectedDocumentIds.includes(doc.id);
            return (
              <button
                key={doc.id}
                type="button"
                onClick={() => toggleDocumentFilter(doc.id)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors max-w-[200px] ${
                  selected
                    ? 'bg-brand-600 text-white border-brand-600'
                    : 'bg-white text-slate-600 border-slate-200 hover:border-brand-400'
                }`}
                title={doc.original_filename}
              >
                {selected && <Check className="h-3 w-3 shrink-0" />}
                <span className="truncate">{doc.original_filename}</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Search Error State */}
      {error && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex flex-wrap items-center justify-between gap-3 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{error}</span>
          </div>
          {query.trim() && (
            <button
              type="button"
              onClick={() => void executeSearch()}
              className="px-3 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold"
            >
              Retry
            </button>
          )}
        </div>
      )}

      {/* Loading State */}
      {isSearching && (
        <div className="py-8 text-center space-y-2" aria-busy="true">
          <Loader2 className="h-6 w-6 text-brand-600 animate-spin mx-auto" />
          <p className="text-xs font-medium text-slate-500">
            Searching vector index for relevant excerpts...
          </p>
        </div>
      )}

      {/* Results Display */}
      {!isSearching && !error && hasSearched && results && (
        <div className="space-y-3 pt-1">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-700">
              {results.total_results}{' '}
              {results.total_results === 1 ? 'matching excerpt' : 'matching excerpts'} for{' '}
              <span className="text-brand-700">&ldquo;{results.query}&rdquo;</span>
            </span>
            <button
              type="button"
              onClick={clearResults}
              className="text-[11px] text-slate-400 hover:text-slate-600"
            >
              Clear results
            </button>
          </div>

          {results.results.length === 0 ? (
            <div className="py-8 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
              <BookOpen className="h-6 w-6 text-slate-400 mx-auto mb-2" />
              <p className="text-xs font-semibold text-slate-700">
                No matching study excerpts found
              </p>
              <p className="text-[11px] text-slate-400 mt-1">
                Try broader keywords, verify your documents have finished indexing, or clear document filters.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {results.results.map((chunk) => (
                <article
                  key={chunk.chunk_id}
                  className="p-4 rounded-xl bg-slate-50/80 border border-slate-200/80 space-y-2 hover:border-brand-300 transition-colors"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <FileText className="h-4 w-4 text-brand-600 shrink-0" />
                      <span className="text-xs font-bold text-slate-900 truncate">
                        {chunk.filename}
                      </span>
                      <span className="text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
                        {chunk.source_file_type}
                      </span>
                      <span className="text-[10px] text-slate-400">
                        v{chunk.index_version}
                      </span>
                    </div>

                    <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                      {formatSimilarityPct(chunk.similarity_score)}
                    </span>
                  </div>

                  <p className="text-[11px] font-medium text-brand-700">
                    {formatChunkProvenance(chunk)}
                  </p>

                  <p className="text-xs text-slate-700 leading-relaxed whitespace-pre-line bg-white p-3 rounded-lg border border-slate-100">
                    {chunk.text}
                  </p>

                  {(chunk.word_count !== null || chunk.token_count !== null) && (
                    <div className="flex items-center gap-3 text-[10px] text-slate-400">
                      {chunk.word_count !== null && <span>{chunk.word_count} words</span>}
                      {chunk.token_count !== null && <span>~{chunk.token_count} tokens</span>}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

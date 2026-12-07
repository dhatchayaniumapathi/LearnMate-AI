import React, { useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Files,
  Loader2,
  LogIn,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react';
import { SemanticSearchPanel } from '@/components/documents/SemanticSearchPanel';
import type { UseDocumentsResult } from '@/hooks/useDocuments';
import type { UseSemanticSearchResult } from '@/hooks/useSemanticSearch';
import {
  ALLOWED_DOCUMENT_EXTENSIONS,
  MAX_DOCUMENT_SIZE_MB,
  filterDocumentsByMetadata,
  formatDocumentTimestamp,
  formatFileSize,
  getDocumentStatusMeta,
} from '@/utils/documents';

interface DocumentHubViewProps {
  isAuthenticated: boolean;
  isRestoring: boolean;
  docsState: UseDocumentsResult;
  searchState: UseSemanticSearchResult;
  onRequestSignIn: () => void;
}

const STATUS_BADGE_CLASSES = {
  neutral: 'bg-slate-100 text-slate-700 border-slate-200',
  active: 'bg-brand-50 text-brand-700 border-brand-200',
  success: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  danger: 'bg-rose-50 text-rose-700 border-rose-200',
} as const;

const PROGRESS_BAR_CLASSES = {
  neutral: 'bg-slate-400',
  active: 'bg-brand-600',
  success: 'bg-emerald-500',
  danger: 'bg-rose-500',
} as const;

export function DocumentHubView({
  isAuthenticated,
  isRestoring,
  docsState,
  searchState,
  onRequestSignIn,
}: DocumentHubViewProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const searchSectionRef = useRef<HTMLDivElement | null>(null);

  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [nameFilter, setNameFilter] = useState<string>('');
  const [fileTypeFilter, setFileTypeFilter] = useState<string>('all');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const {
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
  } = docsState;

  const filteredDocuments = useMemo(
    () =>
      filterDocumentsByMetadata(documents, {
        search: nameFilter,
        fileType: fileTypeFilter,
        status: statusFilter,
      }),
    [documents, nameFilter, fileTypeFilter, statusFilter],
  );

  const handleSelectedFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const file = fileList[0];
    await uploadFile(file);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (isUploading) return;
    void handleSelectedFiles(event.dataTransfer.files);
  };

  const handleSearchDocument = (documentId: string) => {
    searchState.setSelectedDocumentIds([documentId]);
    searchSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (searchState.query.trim()) {
      void searchState.executeSearch({ documentIds: [documentId] });
    }
  };

  const handleConfirmDelete = async (documentId: string) => {
    const deleted = await removeDocument(documentId);
    if (deleted) {
      setConfirmDeleteId(null);
      if (searchState.selectedDocumentIds.includes(documentId)) {
        searchState.setSelectedDocumentIds(
          searchState.selectedDocumentIds.filter((id) => id !== documentId),
        );
      }
    }
  };

  if (isRestoring) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-10 flex flex-col items-center justify-center text-center">
        <Loader2 className="h-7 w-7 text-brand-600 animate-spin mb-3" />
        <p className="text-sm font-semibold text-slate-800">Checking session status...</p>
        <p className="text-xs text-slate-400 mt-1">Verifying access to your document library</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-8 md:p-10 text-center max-w-xl mx-auto">
        <div className="h-12 w-12 rounded-2xl bg-brand-50 text-brand-600 flex items-center justify-center mx-auto mb-4">
          <Files className="h-6 w-6" />
        </div>
        <h2 className="text-lg font-bold text-slate-900">
          Sign in to manage &amp; search your documents
        </h2>
        <p className="text-xs text-slate-500 mt-2 leading-relaxed">
          Upload lecture PDFs, Word notes, and PowerPoint decks, track vector indexing progress,
          and run semantic similarity search privately scoped to your account.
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

  const completedCount = documents.filter(
    (d) => d.processing_status.toLowerCase() === 'completed',
  ).length;

  return (
    <div className="space-y-6">
      {/* Upload Dropzone */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900">Upload Course Materials</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Supported formats:{' '}
              {ALLOWED_DOCUMENT_EXTENSIONS.map((ext) => `.${ext}`).join(', ')} • Max{' '}
              {MAX_DOCUMENT_SIZE_MB} MB per file
            </p>
          </div>
          {hasProcessingDocuments && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-brand-50 border border-brand-200 text-[11px] font-semibold text-brand-700">
              <Loader2 className="h-3 w-3 animate-spin" />
              Auto-syncing indexing progress
            </span>
          )}
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!isUploading) setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`rounded-2xl border-2 border-dashed p-6 md:p-8 text-center transition-colors ${
            isDragging
              ? 'border-brand-500 bg-brand-50/70'
              : 'border-slate-200 bg-slate-50/60 hover:border-brand-400'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.pptx"
            onChange={(e) => void handleSelectedFiles(e.target.files)}
            className="hidden"
            aria-label="Choose study document file"
          />

          <div className="h-11 w-11 rounded-2xl bg-white border border-slate-200 text-brand-600 flex items-center justify-center mx-auto mb-3 shadow-sm">
            {isUploading ? (
              <Loader2 className="h-5 w-5 animate-spin" />
            ) : (
              <UploadCloud className="h-5 w-5" />
            )}
          </div>

          <p className="text-xs font-bold text-slate-800">
            {isUploading
              ? 'Uploading and queueing extraction pipeline...'
              : 'Drag and drop a lecture file here, or browse from disk'}
          </p>
          <p className="text-[11px] text-slate-400 mt-1">
            Uploaded files are automatically extracted, chunked, and embedded into your private ChromaDB index.
          </p>

          <button
            type="button"
            disabled={isUploading}
            onClick={() => fileInputRef.current?.click()}
            className="mt-4 inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-xs font-semibold transition-colors shadow-sm"
          >
            <UploadCloud className="h-3.5 w-3.5" />
            <span>{isUploading ? 'Uploading...' : 'Select Document'}</span>
          </button>
        </div>

        {uploadError && (
          <div
            role="alert"
            className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
              <span>{uploadError}</span>
            </div>
            <button
              type="button"
              onClick={clearUploadError}
              aria-label="Dismiss upload error"
              className="p-1 rounded hover:bg-rose-100 text-rose-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* Semantic Search Section */}
      <div ref={searchSectionRef}>
        <SemanticSearchPanel documents={documents} search={searchState} />
      </div>

      {/* Document Library & Lifecycle Tracking */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 md:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Files className="h-4 w-4 text-brand-600" />
              Uploaded Documents ({documents.length})
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              {completedCount} ready for semantic search &amp; AI workflows
            </p>
          </div>

          <button
            type="button"
            onClick={refresh}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-xs font-semibold text-slate-700 transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Metadata Filters */}
        {documents.length > 0 && (
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={nameFilter}
                onChange={(e) => setNameFilter(e.target.value)}
                placeholder="Filter documents by filename..."
                aria-label="Filter documents by filename"
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500"
              />
            </div>

            <select
              aria-label="Filter by file type"
              value={fileTypeFilter}
              onChange={(e) => setFileTypeFilter(e.target.value)}
              className="text-xs font-medium text-slate-700 bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5"
            >
              <option value="all">All Types</option>
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
              <option value="pptx">PPTX</option>
            </select>

            <select
              aria-label="Filter by processing status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="text-xs font-medium text-slate-700 bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5"
            >
              <option value="all">All Statuses</option>
              <option value="completed">Indexed</option>
              <option value="processing">In Progress</option>
              <option value="failed">Failed</option>
            </select>
          </div>
        )}

        {actionError && (
          <div
            role="alert"
            className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
              <span>{actionError}</span>
            </div>
            <button
              type="button"
              onClick={clearActionError}
              aria-label="Dismiss document action error"
              className="p-1 rounded hover:bg-rose-100 text-rose-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Loading State */}
        {isLoading && documents.length === 0 ? (
          <div className="space-y-3" aria-busy="true">
            {[0, 1, 2].map((idx) => (
              <div
                key={idx}
                className="h-24 rounded-xl bg-slate-50 border border-slate-200/70 p-4 animate-pulse space-y-2.5"
              >
                <div className="h-3.5 w-48 rounded bg-slate-200" />
                <div className="h-2.5 w-32 rounded bg-slate-100" />
                <div className="h-2 w-full rounded bg-slate-100" />
              </div>
            ))}
          </div>
        ) : error ? (
          <div
            role="alert"
            className="p-5 rounded-xl bg-rose-50 border border-rose-200 flex flex-wrap items-center justify-between gap-3 text-xs text-rose-800"
          >
            <div className="flex items-center gap-2.5">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={refresh}
              className="px-3.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold"
            >
              Retry
            </button>
          </div>
        ) : documents.length === 0 ? (
          <div className="py-10 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
            <Files className="h-7 w-7 text-slate-400 mx-auto mb-2" />
            <p className="text-xs font-semibold text-slate-700">
              No course documents uploaded yet
            </p>
            <p className="text-[11px] text-slate-400 mt-1">
              Upload a PDF, DOCX, or PPTX lecture file above to begin indexing and semantic search.
            </p>
          </div>
        ) : filteredDocuments.length === 0 ? (
          <div className="py-8 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
            <p className="text-xs font-semibold text-slate-700">
              No documents match the current filters
            </p>
            <button
              type="button"
              onClick={() => {
                setNameFilter('');
                setFileTypeFilter('all');
                setStatusFilter('all');
              }}
              className="mt-2 text-xs font-semibold text-brand-600 hover:text-brand-700"
            >
              Clear filters
            </button>
          </div>
        ) : (
          <div className="space-y-3">
            {filteredDocuments.map((doc) => {
              const statusMeta = getDocumentStatusMeta(doc.processing_status);
              const isBusy = Boolean(busyDocIds[doc.id]);
              const isConfirmingDelete = confirmDeleteId === doc.id;

              return (
                <div
                  key={doc.id}
                  className="p-4 rounded-xl bg-slate-50/70 border border-slate-200/80 space-y-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-3 min-w-0">
                      <div className="h-9 w-9 rounded-xl bg-white border border-slate-200 text-brand-600 flex items-center justify-center shrink-0 mt-0.5">
                        <FileText className="h-4.5 w-4.5" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <p className="text-xs font-bold text-slate-900 truncate max-w-[320px]">
                            {doc.original_filename}
                          </p>
                          <span className="text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
                            {doc.file_type}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full border ${STATUS_BADGE_CLASSES[statusMeta.tone]}`}
                          >
                            {statusMeta.isActive ? (
                              <Loader2 className="h-2.5 w-2.5 animate-spin" />
                            ) : statusMeta.tone === 'success' ? (
                              <CheckCircle2 className="h-2.5 w-2.5" />
                            ) : statusMeta.tone === 'danger' ? (
                              <AlertCircle className="h-2.5 w-2.5" />
                            ) : null}
                            {statusMeta.label}
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-400 mt-0.5">
                          {formatFileSize(doc.file_size)} • Uploaded{' '}
                          {formatDocumentTimestamp(doc.created_at)}
                        </p>
                      </div>
                    </div>

                    {/* Row Actions */}
                    <div className="flex items-center gap-2 shrink-0">
                      {doc.processing_status.toLowerCase() === 'completed' && (
                        <button
                          type="button"
                          onClick={() => handleSearchDocument(doc.id)}
                          disabled={isBusy}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-[11px] font-semibold text-slate-700 transition-colors"
                        >
                          <Search className="h-3 w-3" />
                          <span>Search</span>
                        </button>
                      )}

                      {statusMeta.canRetry && (
                        <button
                          type="button"
                          onClick={() => void retryDocument(doc.id)}
                          disabled={isBusy}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-50 border border-amber-200 hover:bg-amber-100 text-[11px] font-semibold text-amber-800 transition-colors disabled:opacity-50"
                        >
                          {isBusy ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <RotateCcw className="h-3 w-3" />
                          )}
                          <span>Retry</span>
                        </button>
                      )}

                      {isConfirmingDelete ? (
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => void handleConfirmDelete(doc.id)}
                            disabled={isBusy}
                            className="px-2.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-[11px] font-semibold disabled:opacity-50"
                          >
                            {isBusy ? 'Deleting...' : 'Confirm'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            disabled={isBusy}
                            className="px-2 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-600 text-[11px] font-semibold"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(doc.id)}
                          disabled={isBusy}
                          aria-label={`Delete ${doc.original_filename}`}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors disabled:opacity-50"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Lifecycle Stage Progress Bar */}
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-slate-500">{statusMeta.stageDescription}</span>
                      <span className="font-semibold text-slate-600">
                        {statusMeta.progressPct}%
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-200/80 overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${PROGRESS_BAR_CLASSES[statusMeta.tone]}`}
                        style={{ width: `${statusMeta.progressPct}%` }}
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

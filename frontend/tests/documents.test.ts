import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MAX_DOCUMENT_SIZE_BYTES,
  filterDocumentsByMetadata,
  formatChunkProvenance,
  formatFileSize,
  formatSimilarityPct,
  getDocumentStatusMeta,
  isDocumentProcessing,
  validateDocumentFile,
} from '../src/utils/documents.ts';
import type { DocumentResponse, SearchResultChunk } from '../src/types/documents.ts';

function makeDoc(overrides: Partial<DocumentResponse> = {}): DocumentResponse {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    user_id: '22222222-2222-2222-2222-222222222222',
    filename: 'stored_lecture.pdf',
    original_filename: 'lecture_notes.pdf',
    file_type: 'pdf',
    file_size: 2048,
    processing_status: 'completed',
    created_at: '2026-12-05T10:00:00Z',
    updated_at: '2026-12-05T10:02:00Z',
    ...overrides,
  };
}

function makeChunk(overrides: Partial<SearchResultChunk> = {}): SearchResultChunk {
  return {
    chunk_id: 'doc_0001',
    document_id: '11111111-1111-1111-1111-111111111111',
    filename: 'lecture_notes.pdf',
    text: 'ATP synthase uses the proton gradient across the inner mitochondrial membrane.',
    similarity_score: 0.874,
    distance: 0.126,
    index_version: 2,
    chunk_index: 4,
    source_file_type: 'pdf',
    unit_type: 'page',
    start_page: 3,
    end_page: 4,
    slide_number: null,
    section_heading: 'Oxidative Phosphorylation',
    token_count: 15,
    word_count: 11,
    character_count: 78,
    ...overrides,
  };
}

test('validateDocumentFile validates allowed extensions, non-empty size, and 20MB cap', () => {
  assert.deepEqual(validateDocumentFile({ name: 'Biology.PDF', size: 1024 }), { valid: true });
  assert.deepEqual(validateDocumentFile({ name: 'notes.docx', size: 512 }), { valid: true });
  assert.deepEqual(validateDocumentFile({ name: 'slides.pptx', size: 4096 }), { valid: true });

  const badExt = validateDocumentFile({ name: 'script.txt', size: 100 });
  assert.equal(badExt.valid, false);
  if (!badExt.valid) {
    assert.match(badExt.error, /\.pdf, \.docx, \.pptx/);
  }

  const empty = validateDocumentFile({ name: 'empty.pdf', size: 0 });
  assert.equal(empty.valid, false);

  const tooBig = validateDocumentFile({
    name: 'huge.pdf',
    size: MAX_DOCUMENT_SIZE_BYTES + 1,
  });
  assert.equal(tooBig.valid, false);
  if (!tooBig.valid) {
    assert.match(tooBig.error, /20 MB/);
  }
});

test('formatFileSize and processing status metadata cover all lifecycle states', () => {
  assert.equal(formatFileSize(512), '512 B');
  assert.equal(formatFileSize(2048), '2.0 KB');
  assert.equal(formatFileSize(2 * 1024 * 1024), '2.00 MB');

  assert.equal(isDocumentProcessing('pending'), true);
  assert.equal(isDocumentProcessing('extracting'), true);
  assert.equal(isDocumentProcessing('chunking'), true);
  assert.equal(isDocumentProcessing('indexing'), true);
  assert.equal(isDocumentProcessing('completed'), false);
  assert.equal(isDocumentProcessing('failed'), false);

  assert.equal(getDocumentStatusMeta('extracting').progressPct, 40);
  assert.equal(getDocumentStatusMeta('completed').tone, 'success');
  assert.equal(getDocumentStatusMeta('failed').canRetry, true);
});

test('formatChunkProvenance and formatSimilarityPct format slide/page provenance cleanly', () => {
  assert.equal(
    formatChunkProvenance(makeChunk()),
    'pp. 3-4 • Oxidative Phosphorylation • Chunk #4',
  );
  assert.equal(
    formatChunkProvenance(
      makeChunk({ start_page: 7, end_page: 7, section_heading: null }),
    ),
    'p. 7 • Chunk #4',
  );
  assert.equal(
    formatChunkProvenance(
      makeChunk({
        source_file_type: 'pptx',
        unit_type: 'slide',
        start_page: null,
        end_page: null,
        slide_number: 12,
        section_heading: 'Paxos',
      }),
    ),
    'Slide 12 • Paxos • Chunk #4',
  );
  assert.equal(formatSimilarityPct(0.874), '87% match');
  assert.equal(formatSimilarityPct(-0.2), '0% match');
});

test('filterDocumentsByMetadata filters by name, file type, and processing status group', () => {
  const docs = [
    makeDoc({ id: '1', original_filename: 'Bio_Ch1.pdf', file_type: 'pdf', processing_status: 'completed' }),
    makeDoc({ id: '2', original_filename: 'Algo_Slides.pptx', file_type: 'pptx', processing_status: 'indexing' }),
    makeDoc({ id: '3', original_filename: 'Chem_Lab.docx', file_type: 'docx', processing_status: 'failed' }),
  ];

  assert.equal(filterDocumentsByMetadata(docs, { search: 'algo' }).length, 1);
  assert.equal(filterDocumentsByMetadata(docs, { fileType: 'docx' })[0].id, '3');
  assert.equal(filterDocumentsByMetadata(docs, { status: 'processing' })[0].id, '2');
  assert.equal(filterDocumentsByMetadata(docs, { status: 'completed' })[0].id, '1');
});

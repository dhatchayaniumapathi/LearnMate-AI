import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MAX_NOTE_METADATA_CHARS,
  buildNotesListQuery,
  extractNotePreview,
  filterNotesLocally,
  formatNoteTypeLabel,
  validateNoteGenerateInput,
} from '../src/utils/notes.ts';
import type { NoteResponse } from '../src/types/notes.ts';

function makeNote(overrides: Partial<NoteResponse> = {}): NoteResponse {
  return {
    id: 'n-1',
    user_id: 'u-1',
    document_id: 'd-1',
    source_filename: 'biology_ch3.pdf',
    title: 'Cellular Respiration — Quick Summary',
    note_type: 'quick_summary',
    content: '# Cellular Respiration\n\n**ATP** is generated in mitochondria.',
    topic: 'Mitochondria',
    created_at: '2026-12-07T10:00:00Z',
    updated_at: '2026-12-07T10:00:00Z',
    ...overrides,
  };
}

test('validateNoteGenerateInput enforces required documentId, metadata bounds, and topK range', () => {
  const missingDoc = validateNoteGenerateInput({
    documentId: '   ',
    noteType: 'quick_summary',
  });
  assert.equal(missingDoc.valid, false);

  const badTopK = validateNoteGenerateInput({
    documentId: 'doc-1',
    noteType: 'detailed_notes',
    topK: 40,
  });
  assert.equal(badTopK.valid, false);

  const longTopic = 't'.repeat(MAX_NOTE_METADATA_CHARS + 1);
  assert.equal(
    validateNoteGenerateInput({
      documentId: 'doc-1',
      noteType: 'topic_wise',
      topic: longTopic,
    }).valid,
    false,
  );

  const valid = validateNoteGenerateInput({
    documentId: ' doc-1 ',
    noteType: 'revision_notes',
    topic: '  Krebs Cycle ',
    title: '   ',
    topK: 12,
  });
  assert.deepEqual(valid, {
    valid: true,
    payload: {
      document_id: 'doc-1',
      note_type: 'revision_notes',
      topic: 'Krebs Cycle',
      title: null,
      top_k: 12,
    },
  });
});

test('buildNotesListQuery omits empty filters and clamps limit and offset', () => {
  assert.equal(buildNotesListQuery(), '');
  assert.equal(
    buildNotesListQuery({
      document_id: 'doc-1',
      note_type: 'topic_wise',
      limit: 500,
      offset: -5,
    }),
    '?document_id=doc-1&note_type=topic_wise&limit=100&offset=0',
  );
});

test('filterNotesLocally, formatNoteTypeLabel, and extractNotePreview behave consistently', () => {
  const notes = [
    makeNote({ id: '1', title: 'Glycolysis Summary', topic: 'Metabolism' }),
    makeNote({
      id: '2',
      title: 'Paxos Notes',
      topic: 'Consensus',
      source_filename: 'distributed.pptx',
      content: 'Quorum intersection guarantees safety.',
    }),
  ];

  assert.equal(filterNotesLocally(notes, '').length, 2);
  assert.equal(filterNotesLocally(notes, 'quorum')[0].id, '2');
  assert.equal(filterNotesLocally(notes, 'distributed.pptx')[0].id, '2');

  assert.equal(formatNoteTypeLabel('revision_notes'), 'Revision Notes');
  assert.equal(
    extractNotePreview('# Cellular Respiration\n\n**ATP** is generated in mitochondria.'),
    'Cellular Respiration ATP is generated in mitochondria.',
  );
});

import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MAX_TUTOR_QUESTION_CHARS,
  buildSessionListQuery,
  formatCitationProvenance,
  formatExplanationStyle,
  formatLearningDifficulty,
  upsertSessionSummaryFromTurn,
  validateTutorQuestion,
} from '../src/utils/tutor.ts';
import type {
  Citation,
  LearningSessionSummaryResponse,
  LearningSessionTurnResponse,
} from '../src/types/tutor.ts';

function makeSessionSummary(
  id: string,
  title: string,
  updatedAt: string,
): LearningSessionSummaryResponse {
  return {
    id,
    user_id: '00000000-0000-0000-0000-000000000001',
    title,
    topic: 'Biology',
    document_ids: null,
    message_count: 2,
    last_message_preview: 'Previous tutor answer',
    created_at: '2026-12-05T09:00:00Z',
    updated_at: updatedAt,
  };
}

test('validateTutorQuestion enforces trimmed non-empty text and 2000-char ceiling', () => {
  assert.deepEqual(validateTutorQuestion('   '), {
    valid: false,
    error: 'Please enter a study question.',
  });

  const valid = validateTutorQuestion('  Explain ATP synthesis  ');
  assert.deepEqual(valid, {
    valid: true,
    question: 'Explain ATP synthesis',
  });

  const maxLen = 'a'.repeat(MAX_TUTOR_QUESTION_CHARS);
  assert.equal(validateTutorQuestion(maxLen).valid, true);

  const tooLong = 'a'.repeat(MAX_TUTOR_QUESTION_CHARS + 1);
  assert.equal(validateTutorQuestion(tooLong).valid, false);
});

test('buildSessionListQuery clamps limit 1..100 and offset >= 0', () => {
  assert.equal(buildSessionListQuery(), '?limit=20&offset=0');
  assert.equal(buildSessionListQuery(500, -10), '?limit=100&offset=0');
  assert.equal(buildSessionListQuery(0, 15), '?limit=1&offset=15');
});

test('formatCitationProvenance and personalization label formatters work cleanly', () => {
  const pdfCitation: Citation = {
    document_id: 'doc-1',
    filename: 'cell_bio.pdf',
    chunk_index: 3,
    chunk_id: 'doc-1_0003',
    start_page: 5,
    end_page: 6,
    slide_number: null,
    section_heading: 'Electron Transport Chain',
    snippet: 'Protons flow down their electrochemical gradient.',
    similarity_score: 0.91,
  };
  assert.equal(
    formatCitationProvenance(pdfCitation),
    'pp. 5-6 • Electron Transport Chain • Chunk #3',
  );

  const slideCitation: Citation = {
    ...pdfCitation,
    start_page: null,
    end_page: null,
    slide_number: 9,
    section_heading: null,
  };
  assert.equal(formatCitationProvenance(slideCitation), 'Slide 9 • Chunk #3');

  assert.equal(formatExplanationStyle('step_by_step'), 'Step-by-Step');
  assert.equal(formatExplanationStyle('example_first'), 'Example-First');
  assert.equal(formatLearningDifficulty('intermediate'), 'Intermediate');
});

test('upsertSessionSummaryFromTurn updates metadata and moves active session to top', () => {
  const s1 = makeSessionSummary('s-1', 'Old Session', '2026-12-05T10:00:00Z');
  const s2 = makeSessionSummary('s-2', 'New Learning Session', '2026-12-05T09:30:00Z');

  const turn: LearningSessionTurnResponse = {
    session_id: 's-2',
    title: 'How does Paxos elect a leader?',
    student_message: {
      id: 'm-1',
      session_id: 's-2',
      role: 'student',
      content: 'How does Paxos elect a leader?',
      citations: null,
      context_found: null,
      sequence_number: 3,
      created_at: '2026-12-07T11:00:00Z',
    },
    tutor_message: {
      id: 'm-2',
      session_id: 's-2',
      role: 'tutor',
      content: 'A proposer sends a Prepare(n) message to a quorum of acceptors.',
      citations: [],
      context_found: true,
      sequence_number: 4,
      created_at: '2026-12-07T11:00:02Z',
    },
    personalization: {
      profile_found: true,
      explanation_style: 'step_by_step',
      difficulty: 'intermediate',
      preferred_language: 'English',
      learning_goals: [],
      subjects_of_interest: [],
    },
  };

  const next = upsertSessionSummaryFromTurn([s1, s2], turn);
  assert.equal(next.length, 2);
  assert.equal(next[0].id, 's-2');
  assert.equal(next[0].title, 'How does Paxos elect a leader?');
  assert.equal(next[0].message_count, 4);
  assert.equal(
    next[0].last_message_preview,
    'A proposer sends a Prepare(n) message to a quorum of acceptors.',
  );
  assert.equal(next[1].id, 's-1');
});

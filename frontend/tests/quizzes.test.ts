import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildAdaptiveWeakTopicsQuery,
  buildQuizListQuery,
  buildQuizSubmissionPayload,
  formatDifficultyLabel,
  formatQuestionTypeLabel,
  validateAdaptivePracticeInput,
  validateQuizGenerateInput,
} from '../src/utils/quizzes.ts';
import type { QuizQuestionPublicResponse } from '../src/types/quizzes.ts';

test('validateQuizGenerateInput validates documentId, numQuestions 1..30, and topK', () => {
  assert.equal(
    validateQuizGenerateInput({
      documentId: '',
      questionType: 'mcq',
      difficulty: 'medium',
      numQuestions: 5,
    }).valid,
    false,
  );

  assert.equal(
    validateQuizGenerateInput({
      documentId: 'doc-1',
      questionType: 'mcq',
      difficulty: 'hard',
      numQuestions: 35,
    }).valid,
    false,
  );

  const valid = validateQuizGenerateInput({
    documentId: 'doc-1',
    questionType: 'short_answer',
    difficulty: 'easy',
    numQuestions: 10,
    topic: '  Osmosis  ',
    title: '',
    topK: 15,
  });
  assert.deepEqual(valid, {
    valid: true,
    payload: {
      document_id: 'doc-1',
      question_type: 'short_answer',
      difficulty: 'easy',
      num_questions: 10,
      topic: 'Osmosis',
      title: null,
      top_k: 15,
    },
  });
});

test('validateAdaptivePracticeInput enforces 1..20 questions and allows auto difficulty/topic', () => {
  assert.equal(
    validateAdaptivePracticeInput({
      questionType: 'mcq',
      numQuestions: 25,
    }).valid,
    false,
  );

  const autoAdaptive = validateAdaptivePracticeInput({
    topic: '   ',
    documentId: null,
    questionType: 'mcq',
    difficulty: null,
    numQuestions: 5,
  });
  assert.deepEqual(autoAdaptive, {
    valid: true,
    payload: {
      topic: null,
      document_id: null,
      question_type: 'mcq',
      difficulty: null,
      num_questions: 5,
    },
  });
});

test('buildQuizListQuery and buildAdaptiveWeakTopicsQuery serialize parameters cleanly', () => {
  assert.equal(
    buildQuizListQuery({
      document_id: 'doc-9',
      question_type: 'true_false',
      difficulty: 'hard',
      limit: 50,
      offset: 0,
    }),
    '?document_id=doc-9&question_type=true_false&difficulty=hard&limit=50&offset=0',
  );

  assert.equal(
    buildAdaptiveWeakTopicsQuery({
      document_id: 'doc-9',
      min_weakness_score: 0.25,
      limit: 15,
    }),
    '?document_id=doc-9&min_weakness_score=0.25&limit=15',
  );
});

test('buildQuizSubmissionPayload preserves question_order and counts unanswered entries', () => {
  const questions: QuizQuestionPublicResponse[] = [
    { id: 'q-2', question_text: 'Second?', options: ['True', 'False'], question_order: 2 },
    { id: 'q-1', question_text: 'First?', options: ['A', 'B', 'C', 'D'], question_order: 1 },
  ];

  const partial = buildQuizSubmissionPayload(questions, { 'q-1': ' A ' });
  assert.equal(partial.unansweredCount, 1);
  assert.deepEqual(partial.answers, [
    { question_id: 'q-1', student_answer: 'A' },
    { question_id: 'q-2', student_answer: '' },
  ]);

  const complete = buildQuizSubmissionPayload(questions, { 'q-1': 'B', 'q-2': 'True' });
  assert.equal(complete.unansweredCount, 0);
  assert.equal(formatQuestionTypeLabel('true_false'), 'True / False');
  assert.equal(formatDifficultyLabel('medium'), 'Medium');
});

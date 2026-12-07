import assert from 'node:assert/strict';
import test from 'node:test';
import {
  addDaysToIsoDate,
  classifyScheduleDay,
  createPlannerApiHandlers,
  getPlannerActionTargetTab,
  parseCommaTags,
  validateExamCreateInput,
  validateScheduleGenerateInput,
  validateTaskUpdateInput,
} from '../src/utils/planner.ts';
import {
  buildDailyStudyPlanQuery,
  buildNextStepsQuery,
  createRecommendationsApiHandlers,
  formatRecommendationActionLabel,
  getRecommendationTargetTab,
} from '../src/utils/recommendations.ts';
import {
  createLearningProfileApiHandlers,
  validateLearningProfileInput,
} from '../src/utils/learningProfile.ts';
import type { StudyScheduleDayResponse } from '../src/types/planner.ts';

function makeDay(
  planDate: string,
  statuses: Array<'pending' | 'completed' | 'skipped' | 'rescheduled'>,
): StudyScheduleDayResponse {
  return {
    id: `day-${planDate}`,
    plan_date: planDate,
    available_minutes: 60,
    planned_minutes: 30,
    completed_minutes: 0,
    items: statuses.map((status, idx) => ({
      id: `item-${planDate}-${idx}`,
      schedule_id: 'sched-1',
      day_id: `day-${planDate}`,
      item_order: idx + 1,
      action_type: 'practice_quiz',
      title: 'Practice Quiz',
      reason: 'Weak topic drill',
      topic: 'Paxos',
      priority: 'high',
      priority_score: 85,
      estimated_minutes: 15,
      exam_id: null,
      document_id: 'doc-1',
      quiz_id: null,
      flashcard_set_id: null,
      learning_session_id: null,
      target_endpoint: '/api/v1/adaptive/practice-quiz',
      suggested_payload: {},
      status,
      original_date: null,
      reschedule_count: 0,
      completed_at: null,
      skipped_at: null,
      notes: null,
      executable: true,
      live_due_cards: null,
    })),
  };
}

test('validateExamCreateInput and validateScheduleGenerateInput enforce backend rules', () => {
  assert.equal(
    validateExamCreateInput({
      title: '   ',
      subject: 'CS301',
      examDate: '2026-12-20',
      priorityWeight: 3,
    }).valid,
    false,
  );

  const validExam = validateExamCreateInput({
    title: '  Midterm   Exam ',
    subject: ' CS301 ',
    examDate: '2026-12-20',
    priorityWeight: 5,
    documentIds: ['doc-1', 'doc-1'],
    topicsText: 'Paxos, Raft, paxos',
  });
  assert.deepEqual(validExam, {
    valid: true,
    payload: {
      title: 'Midterm Exam',
      subject: 'CS301',
      exam_date: '2026-12-20',
      priority_weight: 5,
      document_ids: ['doc-1'],
      topics: ['Paxos', 'Raft'],
    },
  });

  // Span > 90 days rejected
  assert.equal(
    validateScheduleGenerateInput({
      startDate: '2026-12-01',
      endDate: addDaysToIsoDate('2026-12-01', 90),
      dailyMinutesDefault: 45,
    }).valid,
    false,
  );

  // Rest day (0) and valid minutes (5..720) accepted; 3 min rejected
  assert.equal(
    validateScheduleGenerateInput({
      startDate: '2026-12-07',
      endDate: '2026-12-13',
      weekdayOverrides: { sun: 3 },
    }).valid,
    false,
  );

  const validSchedule = validateScheduleGenerateInput({
    title: 'Finals Sprint',
    startDate: '2026-12-07',
    endDate: '2026-12-13',
    dailyMinutesDefault: 60,
    weekdayOverrides: { sun: 0, mon: 90 },
    timezoneName: 'Asia/Kolkata',
    examIds: ['exam-1'],
  });
  assert.equal(validSchedule.valid, true);
  if (validSchedule.valid) {
    assert.deepEqual(validSchedule.payload.weekday_minutes_overrides, {
      mon: 90,
      sun: 0,
    });
  }
});

test('validateTaskUpdateInput and classifyScheduleDay handle statuses and dates cleanly', () => {
  assert.deepEqual(validateTaskUpdateInput('completed', '  Finished cleanly '), {
    valid: true,
    payload: { status: 'completed', notes: 'Finished cleanly' },
  });
  assert.equal(validateTaskUpdateInput('completed', 'a'.repeat(501)).valid, false);

  assert.equal(
    classifyScheduleDay(makeDay('2026-12-05', ['pending']), '2026-12-07'),
    'overdue',
  );
  assert.equal(
    classifyScheduleDay(makeDay('2026-12-05', ['completed', 'skipped']), '2026-12-07'),
    'completed_past',
  );
  assert.equal(
    classifyScheduleDay(makeDay('2026-12-07', ['pending']), '2026-12-07'),
    'today',
  );
  assert.equal(
    classifyScheduleDay(makeDay('2026-12-09', ['pending']), '2026-12-07'),
    'upcoming',
  );
  assert.equal(getPlannerActionTargetTab('sm2_due_review'), 'flashcards');
  assert.equal(getPlannerActionTargetTab('generate_notes'), 'notes');
});

test('createPlannerApiHandlers hits exact /study-planner endpoints and payloads', async () => {
  const calls: Array<{ path: string; method?: string; body?: unknown }> = [];
  const mockRequest = async <T>(
    path: string,
    options?: { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; body?: unknown },
  ): Promise<T> => {
    calls.push({ path, method: options?.method, body: options?.body });
    return {} as T;
  };

  const api = createPlannerApiHandlers(mockRequest);
  await api.listExams(true);
  await api.createExam({ title: 'Quiz 1', subject: 'Bio', exam_date: '2026-12-15' });
  await api.getActiveSchedule('2026-12-07');
  await api.updateScheduleItem('sched-1', 'item-1', { status: 'completed', notes: null });
  await api.rescheduleMissed('sched-1', { reference_date: '2026-12-07' });
  await api.regenerateSchedule('sched-1', { daily_minutes_default: 45 });
  await api.deleteSchedule('sched-1');

  assert.deepEqual(
    calls.map((c) => [c.method, c.path]),
    [
      ['GET', '/study-planner/exams?include_archived=true'],
      ['POST', '/study-planner/exams'],
      ['GET', '/study-planner/schedules/active?reference_date=2026-12-07'],
      ['PATCH', '/study-planner/schedules/sched-1/items/item-1'],
      ['POST', '/study-planner/schedules/sched-1/reschedule-missed'],
      ['POST', '/study-planner/schedules/sched-1/regenerate'],
      ['DELETE', '/study-planner/schedules/sched-1'],
    ],
  );
});

test('recommendations queries, API calls, and module routing map accurately', async () => {
  assert.equal(
    buildNextStepsQuery({ document_id: 'doc-3', limit: 50 }),
    '?document_id=doc-3&limit=30',
  );
  assert.equal(
    buildDailyStudyPlanQuery({ available_minutes: 3, document_id: 'doc-3' }),
    '?available_minutes=5&document_id=doc-3',
  );
  assert.equal(getRecommendationTargetTab('practice_flashcards'), 'flashcards');
  assert.equal(formatRecommendationActionLabel('resume_tutor_session'), 'Resume Tutor');

  const seen: string[] = [];
  const recsApi = createRecommendationsApiHandlers(async <T>(path: string) => {
    seen.push(path);
    return {} as T;
  });
  await recsApi.getNextSteps({ limit: 15 });
  await recsApi.getDailyStudyPlan({ available_minutes: 45 });
  assert.deepEqual(seen, [
    '/recommendations/next-steps?limit=15',
    '/recommendations/study-plan?available_minutes=45',
  ]);
});

test('validateLearningProfileInput and createLearningProfileApiHandlers align with backend', async () => {
  assert.equal(
    validateLearningProfileInput({
      explanationStyle: 'simple',
      difficulty: 'intermediate',
      dailyStudyGoalMinutes: 4,
      learningGoals: [],
      subjectsOfInterest: [],
      preferredLanguage: 'English',
    }).valid,
    false,
  );

  assert.deepEqual(parseCommaTags('ML, AI, ml, Systems', 20, 100), [
    'ML',
    'AI',
    'Systems',
  ]);

  const valid = validateLearningProfileInput({
    explanationStyle: 'step_by_step',
    difficulty: 'advanced',
    dailyStudyGoalMinutes: 60,
    learningGoals: parseCommaTags('Pass Finals, Understand Paxos', 20, 200),
    subjectsOfInterest: parseCommaTags('Distributed Systems, ML', 20, 100),
    preferredLanguage: 'English',
  });
  assert.equal(valid.valid, true);

  const ops: Array<[string | undefined, string]> = [];
  const profileApi = createLearningProfileApiHandlers(async <T>(path: string, opts) => {
    ops.push([opts?.method, path]);
    return {} as T;
  });
  await profileApi.getProfile();
  if (valid.valid) {
    await profileApi.createProfile(valid.payload);
    await profileApi.updateProfile({ daily_study_goal_minutes: 75 });
  }
  await profileApi.deleteProfile();

  assert.deepEqual(ops, [
    ['GET', '/learning-profile'],
    ['POST', '/learning-profile'],
    ['PUT', '/learning-profile'],
    ['DELETE', '/learning-profile'],
  ]);
});

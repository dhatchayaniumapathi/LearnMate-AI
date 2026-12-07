/**
 * Typed Dynamic Multi-Day Study Planner API functions:
 * - POST/GET/PATCH/DELETE /api/v1/study-planner/exams*
 * - POST/GET/DELETE /api/v1/study-planner/schedules*
 * - PATCH /api/v1/study-planner/schedules/{id}/items/{item_id}
 * - POST /api/v1/study-planner/schedules/{id}/reschedule-missed
 * - POST /api/v1/study-planner/schedules/{id}/regenerate
 */
import { apiRequest } from '@/api/client';
import { createPlannerApiHandlers } from '@/utils/planner';

const plannerApi = createPlannerApiHandlers(apiRequest);

export const createStudyExam = plannerApi.createExam;
export const listStudyExams = plannerApi.listExams;
export const updateStudyExam = plannerApi.updateExam;
export const deleteStudyExam = plannerApi.deleteExam;
export const generateStudySchedule = plannerApi.generateSchedule;
export const listStudySchedules = plannerApi.listSchedules;
export const getActiveStudySchedule = plannerApi.getActiveSchedule;
export const getStudySchedule = plannerApi.getSchedule;
export const deleteStudySchedule = plannerApi.deleteSchedule;
export const updateStudyScheduleItem = plannerApi.updateScheduleItem;
export const rescheduleMissedStudyItems = plannerApi.rescheduleMissed;
export const regenerateStudySchedule = plannerApi.regenerateSchedule;

/**
 * Typed Next-Step Learning Recommendations & Daily Study Plan API functions:
 * - GET /api/v1/recommendations/next-steps
 * - GET /api/v1/recommendations/study-plan
 */
import { apiRequest } from '@/api/client';
import { createRecommendationsApiHandlers } from '@/utils/recommendations';

const recommendationsApi = createRecommendationsApiHandlers(apiRequest);

export const getNextStepRecommendations = recommendationsApi.getNextSteps;
export const getDailyStudyPlan = recommendationsApi.getDailyStudyPlan;

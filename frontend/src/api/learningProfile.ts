/**
 * Typed Student Learning Profile API functions:
 * - GET/POST/PUT/DELETE /api/v1/learning-profile
 */
import { apiRequest } from '@/api/client';
import { createLearningProfileApiHandlers } from '@/utils/learningProfile';

const profileApi = createLearningProfileApiHandlers(apiRequest);

export const getLearningProfile = profileApi.getProfile;
export const createLearningProfile = profileApi.createProfile;
export const updateLearningProfile = profileApi.updateProfile;
export const deleteLearningProfile = profileApi.deleteProfile;

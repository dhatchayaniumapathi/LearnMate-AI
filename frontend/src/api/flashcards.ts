/**
 * Typed Flashcards & SM-2 Spaced Repetition API functions matching backend endpoints:
 * - POST   /api/v1/flashcards/generate
 * - POST   /api/v1/adaptive/practice-flashcards
 * - GET    /api/v1/flashcards
 * - GET    /api/v1/flashcards/due
 * - GET    /api/v1/flashcards/{set_id}/progress
 * - GET    /api/v1/flashcards/{set_id}
 * - PATCH  /api/v1/flashcards/{set_id}/cards/{card_id}/review
 * - DELETE /api/v1/flashcards/{set_id}
 */
import { apiRequest } from '@/api/client';
import { createFlashcardApiHandlers } from '@/utils/flashcards';

const flashcardApi = createFlashcardApiHandlers(apiRequest);

export const generateFlashcards = flashcardApi.generateFlashcards;
export const generateAdaptiveFlashcards = flashcardApi.generateAdaptiveFlashcards;
export const listFlashcardSets = flashcardApi.listFlashcardSets;
export const getDueFlashcards = flashcardApi.getDueFlashcards;
export const getFlashcardSetProgress = flashcardApi.getFlashcardSetProgress;
export const getFlashcardSet = flashcardApi.getFlashcardSet;
export const reviewFlashcard = flashcardApi.reviewFlashcard;
export const deleteFlashcardSet = flashcardApi.deleteFlashcardSet;

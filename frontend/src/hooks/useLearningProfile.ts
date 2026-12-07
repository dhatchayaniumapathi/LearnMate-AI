import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import {
  createLearningProfile,
  deleteLearningProfile,
  getLearningProfile,
  updateLearningProfile,
} from '@/api/learningProfile';
import { fetchAdaptiveOverview } from '@/api/quizzes';
import type { LearningProfileResponse } from '@/types/learningProfile';
import type { AdaptiveOverviewResponse } from '@/types/quizzes';
import type { ExplanationStyle, LearningDifficulty } from '@/types/tutor';
import { validateLearningProfileInput } from '@/utils/learningProfile';
import { parseCommaTags } from '@/utils/planner';

export interface UseLearningProfileOptions {
  isAuthenticated: boolean;
  isRestoring: boolean;
  refreshSignal?: number;
  onProfileChanged?: () => void;
}

export interface UseLearningProfileResult {
  profile: LearningProfileResponse | null;
  adaptiveOverview: AdaptiveOverviewResponse | null;
  profileMissing: boolean;
  isLoading: boolean;
  isSaving: boolean;
  isDeleting: boolean;
  loadError: string | null;
  saveError: string | null;
  saveSuccessMessage: string | null;
  refresh: () => void;
  saveProfile: (input: {
    explanationStyle: ExplanationStyle;
    difficulty: LearningDifficulty;
    dailyStudyGoalMinutes: number;
    learningGoalsText: string;
    subjectsText: string;
    preferredLanguage: string;
  }) => Promise<boolean>;
  removeProfile: () => Promise<boolean>;
  clearSaveMessages: () => void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function useLearningProfile({
  isAuthenticated,
  isRestoring,
  refreshSignal = 0,
  onProfileChanged,
}: UseLearningProfileOptions): UseLearningProfileResult {
  const [profile, setProfile] = useState<LearningProfileResponse | null>(null);
  const [adaptiveOverview, setAdaptiveOverview] =
    useState<AdaptiveOverviewResponse | null>(null);
  const [profileMissing, setProfileMissing] = useState<boolean>(false);

  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [isDeleting, setIsDeleting] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccessMessage, setSaveSuccessMessage] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  const onProfileChangedRef = useRef(onProfileChanged);
  onProfileChangedRef.current = onProfileChanged;

  const profileRef = useRef<LearningProfileResponse | null>(null);
  profileRef.current = profile;

  const saveInFlightRef = useRef<boolean>(false);

  const refresh = useCallback(() => setReloadNonce((n) => n + 1), []);
  const clearSaveMessages = useCallback(() => {
    setSaveError(null);
    setSaveSuccessMessage(null);
  }, []);

  useEffect(() => {
    if (isRestoring) return;

    if (!isAuthenticated) {
      saveInFlightRef.current = false;
      setProfile(null);
      setAdaptiveOverview(null);
      setProfileMissing(false);
      setLoadError(null);
      setSaveError(null);
      setSaveSuccessMessage(null);
      setIsLoading(false);
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setLoadError(null);

    Promise.all([
      getLearningProfile(controller.signal)
        .then((res) => ({ found: true as const, profile: res }))
        .catch((err: unknown) => {
          if (err instanceof ApiError && err.status === 404) {
            return { found: false as const, profile: null };
          }
          throw err;
        }),
      fetchAdaptiveOverview(null, controller.signal).catch(() => null),
    ])
      .then(([profileResult, overviewRes]) => {
        if (controller.signal.aborted) return;
        setProfile(profileResult.profile);
        setProfileMissing(!profileResult.found);
        setAdaptiveOverview(overviewRes);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (controller.signal.aborted) return;
        setLoadError(getErrorMessage(err, 'Unable to load your learning profile.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isRestoring, reloadNonce, refreshSignal]);

  const saveProfile = useCallback(
    async (input: {
      explanationStyle: ExplanationStyle;
      difficulty: LearningDifficulty;
      dailyStudyGoalMinutes: number;
      learningGoalsText: string;
      subjectsText: string;
      preferredLanguage: string;
    }): Promise<boolean> => {
      if (!isAuthenticated || saveInFlightRef.current) return false;

      const validation = validateLearningProfileInput({
        explanationStyle: input.explanationStyle,
        difficulty: input.difficulty,
        dailyStudyGoalMinutes: input.dailyStudyGoalMinutes,
        learningGoals: parseCommaTags(input.learningGoalsText, 20, 200),
        subjectsOfInterest: parseCommaTags(input.subjectsText, 20, 100),
        preferredLanguage: input.preferredLanguage,
      });
      if (!validation.valid) {
        setSaveError(validation.error);
        setSaveSuccessMessage(null);
        return false;
      }

      saveInFlightRef.current = true;
      setIsSaving(true);
      setSaveError(null);
      setSaveSuccessMessage(null);

      try {
        const isCreating = profileRef.current === null;
        const saved = isCreating
          ? await createLearningProfile(validation.payload)
          : await updateLearningProfile(validation.payload);

        setProfile(saved);
        setProfileMissing(false);
        setSaveSuccessMessage(
          isCreating
            ? 'Learning profile created and saved.'
            : 'Learning profile preferences updated.',
        );
        onProfileChangedRef.current?.();
        return true;
      } catch (err: unknown) {
        setSaveError(getErrorMessage(err, 'Failed to save learning profile.'));
        return false;
      } finally {
        saveInFlightRef.current = false;
        setIsSaving(false);
      }
    },
    [isAuthenticated],
  );

  const removeProfile = useCallback(async (): Promise<boolean> => {
    if (!isAuthenticated || !profileRef.current || isDeleting) return false;
    setIsDeleting(true);
    setSaveError(null);
    setSaveSuccessMessage(null);
    try {
      await deleteLearningProfile();
      setProfile(null);
      setProfileMissing(true);
      setSaveSuccessMessage('Learning profile deleted. Default preferences will apply.');
      onProfileChangedRef.current?.();
      return true;
    } catch (err: unknown) {
      setSaveError(getErrorMessage(err, 'Failed to delete learning profile.'));
      return false;
    } finally {
      setIsDeleting(false);
    }
  }, [isAuthenticated, isDeleting]);

  return {
    profile,
    adaptiveOverview,
    profileMissing,
    isLoading,
    isSaving,
    isDeleting,
    loadError,
    saveError,
    saveSuccessMessage,
    refresh,
    saveProfile,
    removeProfile,
    clearSaveMessages,
  };
}

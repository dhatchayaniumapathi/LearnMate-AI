/**
 * React hook managing authenticated student session lifecycle, startup session
 * restoration via backend HttpOnly refresh cookie, and login/register/logout state.
 */
import { useCallback, useEffect, useState } from 'react';
import {
  loginUser,
  logoutUser,
  refreshSession,
  registerUser,
} from '@/api/auth';
import {
  ApiError,
  clearSessionState,
  registerSessionExpiredHandler,
} from '@/api/client';
import type {
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
} from '@/types/auth';

export interface AuthSessionState {
  user: UserResponse | null;
  isAuthenticated: boolean;
  isRestoring: boolean;
  isSubmitting: boolean;
  authError: string | null;
  sessionNotice: string | null;
  login: (credentials: UserLoginRequest) => Promise<boolean>;
  registerAndLogin: (payload: UserRegisterRequest) => Promise<boolean>;
  logout: () => Promise<void>;
  clearAuthError: () => void;
  clearSessionNotice: () => void;
}

export function useAuthSession(): AuthSessionState {
  const [user, setUser] = useState<UserResponse | null>(null);
  const [isRestoring, setIsRestoring] = useState<boolean>(true);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  useEffect(() => {
    registerSessionExpiredHandler((reason) => {
      clearSessionState();
      setUser(null);
      setSessionNotice(reason);
    });
    return () => {
      registerSessionExpiredHandler(null);
    };
  }, []);

  // Restore session silently on startup using backend HttpOnly refresh cookie
  useEffect(() => {
    let active = true;

    async function bootstrapSession() {
      try {
        const tokenData = await refreshSession();
        if (active) {
          setUser(tokenData.user);
          setSessionNotice(null);
        }
      } catch (err) {
        if (!active) return;
        clearSessionState();
        setUser(null);
        // 401 ("Refresh token missing.") is expected for signed-out visitors.
        // Surface only non-401 startup issues such as 403 untrusted origin.
        if (err instanceof ApiError && err.status === 403) {
          setSessionNotice(err.message);
        }
      } finally {
        if (active) {
          setIsRestoring(false);
        }
      }
    }

    void bootstrapSession();
    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (credentials: UserLoginRequest): Promise<boolean> => {
    setIsSubmitting(true);
    setAuthError(null);
    try {
      const tokenData = await loginUser(credentials);
      setUser(tokenData.user);
      setSessionNotice(null);
      return true;
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : 'Unable to sign in. Please try again.';
      setAuthError(message);
      return false;
    } finally {
      setIsSubmitting(false);
    }
  }, []);

  const registerAndLogin = useCallback(
    async (payload: UserRegisterRequest): Promise<boolean> => {
      setIsSubmitting(true);
      setAuthError(null);
      try {
        await registerUser(payload);
        const tokenData = await loginUser({
          email: payload.email,
          password: payload.password,
        });
        setUser(tokenData.user);
        setSessionNotice(null);
        return true;
      } catch (err) {
        const message =
          err instanceof ApiError
            ? err.message
            : 'Unable to create account. Please try again.';
        setAuthError(message);
        return false;
      } finally {
        setIsSubmitting(false);
      }
    },
    [],
  );

  const logout = useCallback(async (): Promise<void> => {
    setIsSubmitting(true);
    setAuthError(null);
    try {
      await logoutUser();
    } catch (err) {
      // Clear local session state regardless, but inform user if server logout failed
      if (err instanceof ApiError && !err.isNetworkError && err.status >= 400) {
        setSessionNotice(err.message);
      }
    } finally {
      clearSessionState();
      setUser(null);
      setIsSubmitting(false);
    }
  }, []);

  const clearAuthError = useCallback(() => setAuthError(null), []);
  const clearSessionNotice = useCallback(() => setSessionNotice(null), []);

  return {
    user,
    isAuthenticated: user !== null,
    isRestoring,
    isSubmitting,
    authError,
    sessionNotice,
    login,
    registerAndLogin,
    logout,
    clearAuthError,
    clearSessionNotice,
  };
}

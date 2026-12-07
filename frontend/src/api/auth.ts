/**
 * Authentication and system health API helpers aligned strictly with backend contracts:
 * - POST /api/v1/auth/register
 * - POST /api/v1/auth/login
 * - POST /api/v1/auth/refresh
 * - POST /api/v1/auth/logout
 * - GET  /api/v1/auth/me
 * - GET  /api/v1/health
 */
import {
  apiRequest,
  clearSessionState,
  refreshAccessTokenSingleFlight,
  setAccessToken,
} from '@/api/client';
import type {
  HealthApiResponse,
  MessageResponse,
  TokenResponse,
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
} from '@/types/auth';

export async function registerUser(
  payload: UserRegisterRequest,
): Promise<UserResponse> {
  return apiRequest<UserResponse>('/auth/register', {
    method: 'POST',
    body: payload,
    requiresAuth: false,
  });
}

export async function loginUser(
  payload: UserLoginRequest,
): Promise<TokenResponse> {
  const tokenResponse = await apiRequest<TokenResponse>('/auth/login', {
    method: 'POST',
    body: payload,
    requiresAuth: false,
  });
  setAccessToken(tokenResponse.access_token);
  return tokenResponse;
}

export async function refreshSession(): Promise<TokenResponse> {
  return refreshAccessTokenSingleFlight();
}

export async function getCurrentUser(): Promise<UserResponse> {
  return apiRequest<UserResponse>('/auth/me', {
    method: 'GET',
    requiresAuth: true,
  });
}

export async function logoutUser(): Promise<MessageResponse> {
  try {
    return await apiRequest<MessageResponse>('/auth/logout', {
      method: 'POST',
      requiresAuth: false,
    });
  } finally {
    clearSessionState();
  }
}

export async function fetchApiHealth(
  signal?: AbortSignal,
): Promise<HealthApiResponse> {
  return apiRequest<HealthApiResponse>('/health', {
    method: 'GET',
    requiresAuth: false,
    signal,
  });
}

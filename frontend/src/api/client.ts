/**
 * Typed native-fetch HTTP client with memory-only access tokens and
 * concurrency-safe refresh-token cookie rotation.
 *
 * Security invariants:
 * - Access tokens live strictly in module memory (never localStorage/sessionStorage).
 * - Refresh tokens are managed by backend HttpOnly cookies via `credentials: 'include'`.
 * - Concurrent 401 responses share a single in-flight `/auth/refresh` call so rotating
 *   refresh tokens do not trigger backend token-family reuse detection.
 * - Tokens are never logged to the console or error payloads.
 */
import type { TokenResponse } from '@/types/auth';

const rawBaseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, '');

export type ApiErrorCode =
  | 'UNAUTHORIZED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'RATE_LIMITED'
  | 'VALIDATION'
  | 'NETWORK'
  | 'SERVER'
  | 'UNKNOWN';

export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;
  readonly isNetworkError: boolean;

  constructor(
    message: string,
    status: number,
    code: ApiErrorCode,
    isNetworkError = false,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.isNetworkError = isNetworkError;
  }
}

// Strict in-memory access token storage
let inMemoryAccessToken: string | null = null;
let refreshInFlight: Promise<TokenResponse> | null = null;
let sessionExpiredListener: ((reason: string) => void) | null = null;

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function hasAccessToken(): boolean {
  return inMemoryAccessToken !== null;
}

export function clearSessionState(): void {
  inMemoryAccessToken = null;
}

export function registerSessionExpiredHandler(
  handler: ((reason: string) => void) | null,
): void {
  sessionExpiredListener = handler;
}

function classifyHttpStatus(status: number): ApiErrorCode {
  if (status === 401) return 'UNAUTHORIZED';
  if (status === 403) return 'FORBIDDEN';
  if (status === 404) return 'NOT_FOUND';
  if (status === 409) return 'CONFLICT';
  if (status === 429) return 'RATE_LIMITED';
  if (status === 400 || status === 422) return 'VALIDATION';
  if (status >= 500) return 'SERVER';
  return 'UNKNOWN';
}

async function parseErrorMessage(response: Response): Promise<string> {
  const fallback =
    response.status === 429
      ? 'Too many requests. Please wait a moment and try again.'
      : response.status >= 502 && response.status <= 504
        ? `Service temporarily unavailable (${response.status}). Please try again.`
        : `Request failed with status ${response.status}.`;
  try {
    const contentType = (response.headers.get('content-type') || '').toLowerCase();
    if (!contentType.includes('application/json')) {
      const text = (await response.text()).trim();
      if (!text || contentType.includes('text/html') || text.startsWith('<')) {
        return fallback;
      }
      return text;
    }
    const payload = (await response.json()) as {
      detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
      message?: string;
    };
    if (typeof payload.detail === 'string' && payload.detail.trim()) {
      return payload.detail;
    }
    if (Array.isArray(payload.detail) && payload.detail.length > 0) {
      const messages = payload.detail
        .map((item) => {
          const field = Array.isArray(item.loc)
            ? item.loc.filter((part) => part !== 'body').join('.')
            : '';
          if (field && item.msg) return `${field}: ${item.msg}`;
          return item.msg || '';
        })
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join(' ');
      }
    }
    if (typeof payload.message === 'string' && payload.message.trim()) {
      return payload.message;
    }
  } catch {
    return fallback;
  }
  return fallback;
}

async function parseJsonSafe<T>(response: Response): Promise<T> {
  if (response.status === 204) {
    return undefined as T;
  }
  const text = await response.text();
  if (!text) {
    return undefined as T;
  }
  return JSON.parse(text) as T;
}

function buildUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

/**
 * Single-flight refresh call using the HttpOnly refresh_token cookie.
 * Concurrent callers share one network request and updated token.
 */
export async function refreshAccessTokenSingleFlight(): Promise<TokenResponse> {
  if (refreshInFlight !== null) {
    return refreshInFlight;
  }

  refreshInFlight = (async () => {
    let response: Response;
    try {
      response = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        credentials: 'include',
        headers: {
          Accept: 'application/json',
        },
      });
    } catch {
      clearSessionState();
      throw new ApiError(
        'Unable to reach the authentication server. Check your connection.',
        0,
        'NETWORK',
        true,
      );
    }

    if (!response.ok) {
      clearSessionState();
      const message = await parseErrorMessage(response);
      throw new ApiError(message, response.status, classifyHttpStatus(response.status));
    }

    const tokenData = await parseJsonSafe<TokenResponse>(response);
    setAccessToken(tokenData.access_token);
    return tokenData;
  })().finally(() => {
    refreshInFlight = null;
  });

  return refreshInFlight;
}

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Attach Bearer token and automatically attempt single-flight refresh once on 401. */
  requiresAuth?: boolean;
  /** Internal guard preventing recursive refresh retries. */
  skipAuthRetry?: boolean;
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const {
    method = 'GET',
    body,
    headers = {},
    signal,
    requiresAuth = true,
    skipAuthRetry = false,
  } = options;

  const requestHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...headers,
  };

  let serializedBody: BodyInit | undefined;
  if (body !== undefined) {
    if (body instanceof FormData) {
      serializedBody = body;
    } else {
      requestHeaders['Content-Type'] = 'application/json';
      serializedBody = JSON.stringify(body);
    }
  }

  if (requiresAuth && inMemoryAccessToken) {
    requestHeaders.Authorization = `Bearer ${inMemoryAccessToken}`;
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path), {
      method,
      credentials: 'include',
      headers: requestHeaders,
      body: serializedBody,
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      'Network error while communicating with the LearnMate API.',
      0,
      'NETWORK',
      true,
    );
  }

  if (response.status === 401 && requiresAuth && !skipAuthRetry) {
    const hadPreviousToken = inMemoryAccessToken !== null;
    try {
      await refreshAccessTokenSingleFlight();
      return await apiRequest<T>(path, {
        ...options,
        skipAuthRetry: true,
      });
    } catch (refreshErr) {
      if (hadPreviousToken && sessionExpiredListener) {
        const msg =
          refreshErr instanceof ApiError
            ? refreshErr.message
            : 'Your session has expired. Please sign in again.';
        sessionExpiredListener(msg);
      }
      throw refreshErr;
    }
  }

  if (!response.ok) {
    const message = await parseErrorMessage(response);
    if (response.status === 403 && requiresAuth) {
      const hadToken = inMemoryAccessToken !== null;
      clearSessionState();
      if (hadToken && sessionExpiredListener) {
        sessionExpiredListener(message);
      }
    }
    throw new ApiError(
      message,
      response.status,
      classifyHttpStatus(response.status),
    );
  }

  return parseJsonSafe<T>(response);
}

import assert from 'node:assert/strict';
import test from 'node:test';
import {
  ApiError,
  apiRequest,
  clearSessionState,
  hasAccessToken,
  registerSessionExpiredHandler,
  setAccessToken,
} from '../src/api/client.ts';

test('apiRequest sanitizes HTML 502/503 proxy error responses instead of exposing raw HTML', async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      new Response('<html><body><h1>502 Bad Gateway</h1></body></html>', {
        status: 502,
        headers: { 'content-type': 'text/html' },
      });

    await assert.rejects(
      () => apiRequest('/analytics/overview', { requiresAuth: false }),
      (err: unknown) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 502);
        assert.equal(err.code, 'SERVER');
        assert.equal(err.message.includes('<html>'), false);
        assert.match(err.message, /Service temporarily unavailable/i);
        return true;
      },
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('apiRequest classifies 409 conflict and 429 rate-limit cleanly', async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: 'Profile already exists.' }), {
        status: 409,
        headers: { 'content-type': 'application/json' },
      });

    await assert.rejects(
      () => apiRequest('/learning-profile', { method: 'POST', requiresAuth: false }),
      (err: unknown) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 409);
        assert.equal(err.code, 'CONFLICT');
        assert.equal(err.message, 'Profile already exists.');
        return true;
      },
    );

    globalThis.fetch = async () =>
      new Response('', {
        status: 429,
        headers: { 'content-type': 'text/plain' },
      });

    await assert.rejects(
      () => apiRequest('/tutor/ask', { method: 'POST', requiresAuth: false }),
      (err: unknown) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 429);
        assert.equal(err.code, 'RATE_LIMITED');
        assert.match(err.message, /Too many requests/i);
        return true;
      },
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('apiRequest synchronizes session expiry callback when authenticated 403 clears access token', async () => {
  const originalFetch = globalThis.fetch;
  const expiredReasons: string[] = [];
  registerSessionExpiredHandler((reason) => expiredReasons.push(reason));
  setAccessToken('in-memory-jwt-sample');

  try {
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: 'User account is inactive.' }), {
        status: 403,
        headers: { 'content-type': 'application/json' },
      });

    await assert.rejects(
      () => apiRequest('/analytics/overview', { requiresAuth: true }),
      (err: unknown) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 403);
        assert.equal(err.code, 'FORBIDDEN');
        return true;
      },
    );

    assert.equal(hasAccessToken(), false);
    assert.deepEqual(expiredReasons, ['User account is inactive.']);
  } finally {
    registerSessionExpiredHandler(null);
    clearSessionState();
    globalThis.fetch = originalFetch;
  }
});

test('apiRequest deduplicates concurrent refresh retries on 401 and forwards FormData without JSON header', async () => {
  const originalFetch = globalThis.fetch;
  let refreshCalls = 0;
  let sawFormDataWithoutJson = false;
  setAccessToken('expired-jwt');

  try {
    globalThis.fetch = async (input, init) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        refreshCalls += 1;
        return new Response(
          JSON.stringify({
            access_token: 'fresh-jwt',
            token_type: 'bearer',
            user: {
              id: 'u1',
              name: 'Student',
              email: 's@example.com',
              is_active: true,
              created_at: '2026-01-01T00:00:00Z',
              updated_at: '2026-01-01T00:00:00Z',
            },
          }),
          { status: 200, headers: { 'content-type': 'application/json' } },
        );
      }

      const authHeader = (init?.headers as Record<string, string>)?.Authorization;
      if (authHeader === 'Bearer expired-jwt') {
        return new Response(JSON.stringify({ detail: 'Token expired' }), {
          status: 401,
          headers: { 'content-type': 'application/json' },
        });
      }

      if (init?.body instanceof FormData) {
        const ct = (init.headers as Record<string, string>)['Content-Type'];
        sawFormDataWithoutJson = ct === undefined;
      }

      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    };

    const form = new FormData();
    form.append('file', new Blob(['pdf'], { type: 'application/pdf' }), 'notes.pdf');

    const [a, b] = await Promise.all([
      apiRequest<{ ok: boolean }>('/analytics/overview'),
      apiRequest<{ ok: boolean }>('/documents/upload', { method: 'POST', body: form }),
    ]);

    assert.equal(a.ok, true);
    assert.equal(b.ok, true);
    assert.equal(refreshCalls, 1);
    assert.equal(sawFormDataWithoutJson, true);
  } finally {
    clearSessionState();
    globalThis.fetch = originalFetch;
  }
});

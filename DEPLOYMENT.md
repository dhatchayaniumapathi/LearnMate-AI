# LearnMate AI — Staging & Production Deployment Guide

This guide documents how to deploy **LearnMate AI** (React + Vite SPA + FastAPI backend + Neon PostgreSQL + persistent ChromaDB/upload storage) cleanly for staging and production without modifying backend auth logic.

---

## 1. Critical Hosting & Cookie Architecture Notes

1. **Same-Site Requirement for HttpOnly Refresh Cookies (`SameSite=Lax`)**:
   - `backend/app/api/v1/endpoints/auth.py` sets `refresh_token` with `httponly=True`, `samesite="lax"`, `path="/api/v1/auth"`, and `secure=(ENVIRONMENT.lower() == "production")`.
   - It also validates the `Origin` header on `/auth/refresh` and `/auth/logout` against `CORS_ORIGINS` (disallowing `*`).
   - **Implication**: Do **not** host the frontend on `*.vercel.app` and call a backend directly at `*.onrender.com` / `*.railway.app` across different registrable domains — browsers treat those as cross-site and will reject `SameSite=Lax` cookies.
   - **Supported topologies**:
     - **Option 1 (Custom Domain Subdomains)**: Frontend at `https://staging.example.com` + Backend at `https://api-staging.example.com` (same eTLD+1 `example.com`, both HTTPS).
     - **Option 2 (Same-Origin Reverse Proxy)**: Frontend at `https://staging.example.com` with `/api/v1/*` proxied/rewritten to your FastAPI host, and `VITE_API_BASE_URL="/api/v1"`.

2. **Persistent Disk Required for ChromaDB & Uploads**:
   - `CHROMA_PERSIST_DIRECTORY` (default `./chroma_data`) and `UPLOAD_DIR` (default `./uploads`) live on the backend filesystem.
   - Deploying FastAPI on an ephemeral container without a mounted persistent volume will lose uploaded documents and vector indexes on restart/redeploy while PostgreSQL retains document metadata.
   - Mount a persistent disk (e.g., `/var/data/chroma_data` and `/var/data/uploads`) on your backend host and point `CHROMA_PERSIST_DIRECTORY` and `UPLOAD_DIR` there.

3. **HTTPS Cookie Flag in Staging (`ENVIRONMENT="production"`)**:
   - Because `auth.py` checks `settings.ENVIRONMENT.lower() == "production"` to set `Secure=True` on refresh cookies, set `ENVIRONMENT="production"` and `DEBUG=False` in **both** HTTPS staging and production environments.

---

## 2. Backend Deployment (FastAPI + Alembic + Neon PostgreSQL)

### Required Environment Variables
Set these in your backend hosting platform (never commit `.env` files):

| Variable | Description |
| --- | --- |
| `ENVIRONMENT` | Set to `production` on HTTPS staging/production so cookies enforce `Secure=True`. |
| `DEBUG` | Set to `False`. |
| `DATABASE_URL` | Pooled Neon PostgreSQL async URL (`postgresql+asyncpg://...ssl=require`). |
| `DIRECT_DATABASE_URL` | Direct Neon PostgreSQL URL used by Alembic migrations. |
| `SECRET_KEY` | Strong random 48+ byte secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). |
| `CORS_ORIGINS` | Exact frontend origin(s), e.g. `https://staging.example.com` (no trailing slash, no `*`). |
| `CHROMA_PERSIST_DIRECTORY` | Persistent volume path (e.g., `/var/data/chroma_data`). |
| `UPLOAD_DIR` | Persistent volume path (e.g., `/var/data/uploads`). |
| `LLM_PROVIDER` | Active chat provider (`gemini`, `groq`, `anthropic`, or `openai`). |
| `EMBEDDING_PROVIDER` | Embedding provider (`gemini`, `openai`, or `mock`). |
| `GEMINI_API_KEY` / provider key | API key matching `LLM_PROVIDER` and `EMBEDDING_PROVIDER`. |

### Startup & Migration Commands
1. Install dependencies from `backend/`:
   ```bash
   pip install -r requirements.txt
   ```
2. Apply database schema migrations using `DIRECT_DATABASE_URL`:
   ```bash
   alembic upgrade head
   ```
3. Start FastAPI ASGI server:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
   ```
4. Verify health endpoint:
   ```bash
   curl -f https://api-staging.example.com/api/v1/health
   ```
   Confirm `"status": "ok"` and `"database_connected": true`.

---

## 3. Frontend Deployment (React + Vite SPA)

1. Set build-time environment variables (see `frontend/.env.production.example`):
   - `VITE_API_BASE_URL="https://api-staging.example.com/api/v1"` (or `"/api/v1"` behind a same-origin proxy).
   - `VITE_ENABLE_MOCK_DATA="false"`
2. Install dependencies & build static bundle from `frontend/`:
   ```bash
   npm ci
   npm run build
   ```
3. Publish `frontend/dist/` to your static host / CDN (Vercel, Netlify, Cloudflare Pages, Nginx).

---

## 4. Safe QA / Playwright Test Data Cleanup Procedure

Automated QA and Playwright runs register temporary accounts matching `pw.e2e.%@example.com` and `e2e.%@example.com`. **Never run un-scoped deletes.** Follow these steps to inspect and remove only QA test data:

1. **Preview matching test accounts first (read-only)**:
   ```sql
   SELECT id, email, name, created_at
   FROM users
   WHERE email LIKE 'pw.e2e.%@example.com'
      OR email LIKE 'e2e.%@example.com'
   ORDER BY created_at DESC;
   ```
   Verify that non-test accounts (such as `alex@university.edu` or real student emails) do **not** appear in this preview.

2. **Delete test documents cleanly through the API or remove orphaned upload/Chroma data** after identifying target user UUIDs (every foreign-key relationship on `users` cascades via `ON DELETE CASCADE` / SQLAlchemy cascade, except files under `UPLOAD_DIR` and user Chroma collections):
   - Recommended: Use `DELETE /api/v1/documents/{document_id}` for each test user's documents before deleting the user row so ChromaDB vectors and uploaded files in `UPLOAD_DIR` are purged by `document_service`, or clean matching `<user_id>` Chroma collections & `documents.file_path` files alongside:
   ```sql
   BEGIN;
   DELETE FROM users
   WHERE email LIKE 'pw.e2e.%@example.com'
      OR email LIKE 'e2e.%@example.com';
   COMMIT;
   ```

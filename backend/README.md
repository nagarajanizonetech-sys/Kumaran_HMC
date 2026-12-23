# OrthoNova / CareHub Backend (FastAPI + PostgreSQL)

Complete FastAPI + SQLAlchemy 2.x + PostgreSQL backend matching the React frontend in `../frontend`.

## Setup (Local)

1. Copy `.env.example` to `.env` and configure `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET` (minimum 32 random characters), and seed variables (`SEED_RECEPTION_*`, `SEED_DOCTOR_*`, and `SEED_ADMIN_*`).
2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   .venv/Scripts/activate  # or source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Run Alembic migrations:
   ```bash
   alembic upgrade head
   ```
4. Seed initial data:
   - Production / clean clinic setup (no sample patients):
     ```bash
     python scripts/seed_production.py
     ```
   - Local development demo data (refuses to run when `ENVIRONMENT=production`; requires `SEED_*` password env vars):
     ```bash
     python -m scripts.seed
     ```
5. Start the API server (port `8000`):
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```

## Production Seed, Auto-Seed & Data Clear Scripts

- **Automatic startup seeding (`AUTO_SEED_ON_STARTUP=true`):** On FastAPI startup (`app/main.py` lifespan -> `app/services/auto_seed.py`), the server opens a dedicated async transaction with `SELECT pg_advisory_xact_lock(...)` (automatically released on commit or rollback), verifies that `alembic_version` and all required tables exist (failing loudly with `"Database migrations not applied"` if missing rather than running migrations inside lifespan), and seeds baseline logins/catalogs if missing. `.python-version` (`3.12.7`) and `render.yaml` (`PYTHON_VERSION: "3.12.7"`) pin Render to Python 3.12. Set `AUTO_SEED_ON_STARTUP=false` to disable.
- **`scripts/seed_production.py`** (`make seed-prod`):
  - Idempotent; safe as a Render `preDeployCommand` (`alembic upgrade head && python scripts/seed_production.py`).
  - Creates only `orthopaedics`, starting counters (`UHID-1001`, `INV-3401`, `VIS-8801`, `QUE-101`, etc.), `fee_settings` (`SEED_CONSULTATION_FEE`, default `0`), `bmi_scheme` (`asia_pacific`), clinical reference trees/catalogs, starter medicines & charges (skip with `--no-starter-medicines` / `--no-starter-charges`), and **two** users (`reception` + `orthopaedics`), plus optional `admin` when `SEED_CREATE_ADMIN=true`.
  - Passwords are validated (`>= 12` chars, not equal to email, not common/weak) and never printed.
  - Flags: `--reset-passwords`, `--yes-replace`, `--allow-existing-data`, `--no-starter-medicines`, `--no-starter-charges`.
- **`scripts/clear_data.py`** (`make clear-data`):
  - Wipes all patient, visit, queue, invoice, payment, follow-up, enquiry, audit log (`TRUNCATE TABLE audit_logs RESTART IDENTITY`), refresh token, notification state, and stored document files (local disk or S3), while preserving the configured reception + doctor logins, departments, settings, and clinical catalogs.
  - Resets counters to fresh starting values (note: subsequent IDs such as `UHID-1001` will reuse earlier numbers).
  - Flags: `--yes` (required), `--dry-run`, `--force-production`, `--confirm-db-name NAME`, `--keep-email EMAIL`, `--keep-admin`, `--wipe-catalogs`.

## Deploying to Vercel (Frontend) + Render (Backend & Postgres)

### Cross-Site Cookies & Rewrites
- [`frontend/vercel.json`](../frontend/vercel.json) proxies `/api/v1/*` to the Render backend service and falls back all other routes (`/*`) to `/index.html` for SPA deep links such as `/ortho/consultation`.
- Update the Render backend hostname inside `frontend/vercel.json` to match your Render web service URL, and keep `VITE_API_BASE_URL=/api/v1` on Vercel. Because the browser sees a single origin, `HttpOnly; SameSite=Lax; Secure` refresh cookies work without third-party cookie restrictions. (If you instead point `VITE_API_BASE_URL` directly at Render without the rewrite, set `COOKIE_SAMESITE=none`, `COOKIE_SECURE=true`, and exact `CORS_ORIGINS`.)

### WebSockets (`VITE_WS_URL`)
- Vercel rewrites do not proxy WebSockets. Set `VITE_WS_URL=wss://<your-render-service>.onrender.com/api/v1/ws` in Vercel.
- The frontend authenticates WebSocket connections via a first-message JWT payload (`{"type": "auth", "token": "..."}`), and in production the backend validates the `Origin` header against `CORS_ORIGINS`.

### File Storage (S3-Compatible Recommended vs Cloudinary vs Persistent Disk)
- Render web service local disks are **ephemeral** (files are lost on restart/redeploy). In `ENVIRONMENT=production`, startup **refuses** `STORAGE_BACKEND=local` unless `ALLOW_LOCAL_STORAGE_IN_PRODUCTION=true` (with a Persistent Disk mounted at `UPLOAD_DIR`).
- Files stay private in all modes and are streamed only through the authenticated `/api/v1/documents/files/{id}` and `/view` endpoints with `Accept-Ranges: bytes` (`206 Partial Content`) and `Cache-Control: private, no-store` (Render's reverse proxy preserves `Range` and chunked/streaming responses).

1. **S3-compatible private bucket (`STORAGE_BACKEND=s3`, recommended for production):**
   - **Cloudflare R2:** Create a private bucket (no public domain/ACL), create an R2 API Token (Object Read & Write), set `S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com`, `S3_REGION=auto`, `S3_FORCE_PATH_STYLE=false`.
   - **Backblaze B2:** Create a Private bucket + App Key scoped to that bucket, set `S3_ENDPOINT_URL=https://s3.<region>.backblazeb2.com`, `S3_REGION=<region>`, `S3_FORCE_PATH_STYLE=false`.
   - **AWS S3:** Create a private bucket with Block Public Access enabled, leave `S3_ENDPOINT_URL` empty, set `S3_REGION=ap-south-1` (or your clinic region), optionally set `S3_SERVER_SIDE_ENCRYPTION=AES256`.
   - **Local MinIO (`docker compose --profile dev up minio`):** Set `S3_ENDPOINT_URL=http://127.0.0.1:9000`, `S3_REGION=us-east-1`, `S3_FORCE_PATH_STYLE=true`, create a private bucket, and configure credentials in `.env`.
2. **Cloudinary (`STORAGE_BACKEND=cloudinary`, optional):**
   - Uploaded strictly from the backend with `type="authenticated"` (no transformations, original bytes kept; PDFs & SVGs stored as `resource_type="raw"`, other images as `resource_type="image"`). Signed URLs (60 s TTL) are fetched server-side only and never sent to the browser.
   - **Verified Free-plan limits:** **10 MB** maximum per image file, **10 MB** maximum per raw file (PDF), **25 monthly credits** (1 credit = 1,000 transformations or 1 GB managed storage or 1 GB bandwidth, soft limit). Because 10 MB < 25 MB, `MAX_UPLOAD_BYTES` defaults to `10485760` (`10 MB`) when `STORAGE_BACKEND=cloudinary`, and the frontend reads the active limit from `GET /api/v1/settings/upload-limits`.
   - **Required Cloudinary Dashboard setting for PDFs:** On free accounts, PDF delivery is blocked by default — open **Cloudinary Console -> Settings -> Security** and enable **"Allow delivery of PDF and ZIP files"** before uploading/viewing PDFs.
   - **Privacy note:** Patient records leave clinic-controlled object storage for a third-party media CDN, so clinic sign-off, a DPA, and region review are required; S3-compatible storage is recommended otherwise.
3. **Render Persistent Disk (`STORAGE_BACKEND=local`):** Mount a disk at `/var/data`, set `UPLOAD_DIR=/var/data/documents` and `ALLOW_LOCAL_STORAGE_IN_PRODUCTION=true` (single instance only).

### Storage Operations Scripts
- `python scripts/storage_reconcile.py [--backend local|s3|cloudinary] [--delete-orphans --yes]`: Compares `documents` (`purged_at IS NULL`) with objects in storage and optionally cleans orphaned files.
- `python scripts/purge_deleted_documents.py --days 30 [--dry-run | --yes]`: Permanently deletes storage objects for soft-deleted documents older than N days and stamps `purged_at`.
- `python scripts/migrate_storage.py --from local --to s3 [--dry-run | --yes] [--delete-source]`: Copies objects between backends with SHA-256 + byte-length verification before updating each row's `storage_backend` and `storage_meta`.

### Render Environment Variables (Names Only)
Set these on the Render web service (secrets marked `sync: false` in [`../render.yaml`](../render.yaml); Render starts the service with `python scripts/start.py` and `healthCheckPath: /health`):
- `ENVIRONMENT` (`production`), `AUTO_MIGRATE` (`true`), `AUTO_SEED` (`true`), `AUTO_SEED_ON_STARTUP` (`true`)
- `DATABASE_URL` (Render Postgres connection string; `postgres://`, `postgresql://`, and `sslmode=require` are automatically normalized to `postgresql+asyncpg://` with `ssl=require`)
- `JWT_SECRET`
- `CORS_ORIGINS` (exact Vercel origin, e.g. `https://your-clinic.vercel.app`)
- `COOKIE_SECURE` (`true`), `COOKIE_SAMESITE` (`lax`, or `none` if not using the Vercel `/api/v1` rewrite)
- `STORAGE_BACKEND` (`s3` | `cloudinary` | `local`), `ALLOW_LOCAL_STORAGE_IN_PRODUCTION`, `MAX_UPLOAD_BYTES`
- S3 vars (when using `s3`): `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_PREFIX`, `S3_FORCE_PATH_STYLE`, `S3_SERVER_SIDE_ENCRYPTION`
- Cloudinary vars (when using `cloudinary`): `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_URL`, `CLOUDINARY_FOLDER`
- Local var (when using `local`): `UPLOAD_DIR`
- `SEED_CONSULTATION_FEE`, `SEED_MUST_CHANGE_PASSWORD`
- `SEED_RECEPTION_EMAIL`, `SEED_RECEPTION_NAME`, `SEED_RECEPTION_PASSWORD`
- `SEED_DOCTOR_EMAIL`, `SEED_DOCTOR_NAME`, `SEED_DOCTOR_PASSWORD`
- Optional admin: `SEED_CREATE_ADMIN`, `SEED_ADMIN_EMAIL`, `SEED_ADMIN_NAME`, `SEED_ADMIN_PASSWORD`
- Note: When `ENVIRONMENT=production`, FastAPI automatically disables `/docs`, `/redoc`, and `/openapi.json`; `/health` and `/health/ready` remain enabled for Render health checks.

### Vercel Environment Variables (Names Only)
- `VITE_DATA_MODE` (`api`)
- `VITE_API_BASE_URL` (`/api/v1` when using `vercel.json` rewrite)
- `VITE_WS_URL` (`wss://<your-render-service>.onrender.com/api/v1/ws`)

### Render Free Tier Caveats
- Free web services sleep after inactivity, causing a cold-start delay on the first request.
- Free managed PostgreSQL databases expire after their free period and lack automated backup retention. For a live clinic, use a paid Postgres plan with automated backups and persistent or S3-compatible document storage.

## Tests & Linting

```bash
pytest -v
ruff check app tests scripts
```

## CLI User Management

```bash
python -m scripts.create_user --email doc2@orthonova.in --name "Dr. Priya" --role orthopaedics --password "<strong-password>" --must-change-password
```

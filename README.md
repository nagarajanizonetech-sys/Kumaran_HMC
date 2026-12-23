# OrthoNova Clinic Management System

Orthopaedic outpatient clinical and reception management system with a React + TypeScript + Vite frontend and a FastAPI + SQLAlchemy (Async) + PostgreSQL backend.

---

## Repository Structure

```text
├── frontend/       # React 18 + TypeScript + Vite web application (Vercel)
├── backend/        # FastAPI + SQLAlchemy 2.x + Alembic + PostgreSQL API (Render)
├── docs/           # User-facing documentation (.docx / .pdf) and screenshots
└── render.yaml     # Render Blueprint for API service and managed PostgreSQL
```

---

## Key Portals & Capabilities

- **Reception Portal (`/reception/*`):** Dashboard, Queue Management (New/Existing patients, Area field, Vitals with auto-calculated BMI), Patient Directory, Billing & Invoices (charges, payments, voiding, refunds, receipts), Follow-ups (with WhatsApp links), Activity History, Reports, Notifications, and Fee Settings.
- **Orthopaedics Doctor Portal (`/ortho/*`):** Dashboard, Today's Consultation Queue, Clinical Workspace (Past History review + summary strip, Clinical Assessment with Guided Examination builder & rule-based Investigation suggestions, Prescription with Medicines catalog & drug allergy helper, Documents linked to requested investigations + camera/scanner capture & page editor, Follow-ups with edit/delete), Medicines Catalog, Charges Reference, Visit History, Activity History, and Reports.
- **Backend Security & Audit:** Argon2 password hashing, rotating refresh tokens (`HttpOnly` cookie + token rotation), forced initial password change, role-scoped append-only `audit_logs`, private document streaming (local disk or private S3-compatible bucket), and WebSocket live updates.

---

## Quick Local Setup

### 1. Backend (`e:/hinduhospital/backend`)

1. Copy environment template and configure database, JWT secret, and seed variables:
   ```powershell
   copy backend\.env.example backend\.env
   ```
2. Create virtual environment and install dependencies:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Start the API server (automatically waits for Postgres, acquires a Postgres advisory lock, runs `alembic upgrade head`, seeds if `AUTO_SEED=true` / production, and starts Uvicorn on port `8000` with `--reload`):
   ```powershell
   python scripts/start.py
   # or: make dev
   ```
4. Optional manual seed commands:
   - **Clean production-style install** (2 logins, catalogs & counters only, no sample patients):
     ```powershell
     python scripts/seed_production.py
     ```
   - **Local development demo data** (requires `SEED_*` password env vars; refuses in production):
     ```powershell
     python -m scripts.seed
     ```

### 2. Frontend (`e:/hinduhospital/frontend`)

1. Copy environment template:
   ```powershell
   copy frontend\.env.example frontend\.env
   ```
2. Install packages and start dev server:
   ```powershell
   cd frontend
   pnpm install
   pnpm dev
   ```

---

## Testing & Verification

- **Backend:**
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m pytest -q
  .\.venv\Scripts\ruff.exe check app scripts
  ```
- **Frontend:**
  ```powershell
  cd frontend
  node --test src/utils/bmi.test.mjs
  npm run typecheck
  npm run build
  ```

---

## Production Deployment (Vercel + Render)

See [`backend/README.md`](./backend/README.md) and [`render.yaml`](./render.yaml) for full deployment instructions, required environment variable names, `vercel.json` API/SPA rewrites, `VITE_WS_URL` WebSocket configuration, private S3-compatible document storage, and database seed/clear commands.

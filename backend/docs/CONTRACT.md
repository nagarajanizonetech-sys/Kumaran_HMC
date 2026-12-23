# OrthoNova / CareHub Backend API Contract

Extracted directly from `e:/hinduhospital/frontend/src/`:
- `services/api/contracts.ts`, `hospitalApi.ts`, `httpClient.ts`, `websocketClient.ts`, `ApiProvider.tsx`
- `services/auth/AuthContext.tsx`, `services/repositories/mode.ts`
- `types/domain.ts`, `schemas/forms.ts`, `utils/format.ts`
- `services/charges/chargesService.ts`, `services/doctors/doctorService.ts`, `services/documents/browserDocumentService.ts`
- `features/doctors/clinical/bodyRegionTemplates.ts`
- `features/reception/*`, `features/doctors/ClinicalWorkspace.tsx`, `features/doctors/DoctorReportsPage.tsx`

---

## 1. Global Conventions

- **Base URL:** `/api/v1` (port `8000`)
- **JSON Casing:** `camelCase` for all request and response JSON keys.
- **Pagination Wrapper:**
  ```json
  { "items": [], "page": 1, "pageSize": 20, "total": 0 }
  ```
- **Error Envelope:**
  ```json
  { "code": "ERROR_CODE", "message": "Human readable message", "details": {} }
  ```
  - Validation errors use `422` with `code: "VALIDATION_ERROR"` and per-field `details`.
- **Timestamps:** ISO-8601 UTC (`timestamptz` in DB). Date-only query filters (`date`, `from`, `to`) are interpreted in `Asia/Kolkata` (`IST`, `+05:30`).
- **Money:** `INR` numeric(12, 2) serialized as JSON numbers.

---

## 2. Core Data Shapes

### `Vitals`
```ts
export interface Vitals {
  bloodPressure: string;
  pulse: string;
  temperature: string;
  height: string;
  weight: string;
  oxygenSaturation: string;
  bmi?: number | null;
  bmiCategory?: string | null;
}
```
- `bmi` (`number | null`, 1 decimal place) and `bmiCategory` (`"Underweight" | "Normal" | "Overweight" | "Obese" | null`) are server-computed derived fields. Any `bmi` or `bmiCategory` sent by the client is ignored on write.
- `bmiCategory` is `null` when `bmi` is `null` or the patient's age at the visit/arrival date is under 18 or unknown.

### `PrescriptionItem`
```ts
export interface PrescriptionItem {
  id: string;
  medicineName: string;
  strength: string;
  dosage: string;
  route: string;
  frequency: string;
  duration: string;
  instructions: string;
  appliedAreas?: string[];
}
```

### `PrescriptionImage`
```ts
export interface PrescriptionImage {
  id: string;
  name: string;
  mimeType: string;
  size: number;
  uploadedAt: string;
  dataUrl?: string;
  url?: string;
}
```

### `ChargeItem`
```ts
export interface ChargeItem {
  id: string;
  description: string;
  amount: number;
  addedBy: string;
  createdAt: string;
  qty?: number;
  unitPrice?: number;
}
```

### `Payment`
```ts
export interface Payment {
  id: string;
  amount: number;
  method: 'Cash' | 'UPI' | 'GPay' | 'PhonePe' | 'Card' | 'Other';
  transactionReference?: string;
  paidAt: string;
}
```

### `BodyRegionTemplateData`
```ts
export interface BodyRegionTemplateData {
  region: string;
  side: 'Left' | 'Right' | 'Bilateral' | 'Not applicable';
  examinationFields: Record<string, string>;
  findings: string;
  treatmentAdvice: string;
  prescription: string;
  followUpInstructions: string;
}
```

### `ReportSummary` (from `contracts.ts` + backward-compatible extensions for `DoctorReportsPage`)
```ts
export interface ReportSummary {
  from: string;
  to: string;
  department?: Department;
  registrations: number;
  appointments: number;
  completedVisits: number;
  walkIns: number;
  collections: number;
  outstandingBalance: number;
  followUpCompletion: number;
  paymentMethods: Partial<Record<Payment['method'], number>>;
  daily: {
    date: string;
    registrations: number;       // extended for ReportsPage line chart
    appointments: number;
    completedVisits: number;
    collections: number;
    billings: number;            // extended for DoctorReportsPage
  }[];
  departmentActivity: Partial<Record<Department, number>>;
  // Extended fields for DoctorReportsPage (backward-compatible)
  consultationRevenue?: number;
  procedureRevenue?: number;
  totalBillings?: number;
  newVisitsCount?: number;
  followUpVisitsCount?: number;
  totalPrescriptions?: number;
  totalMedicationsCount?: number;
  clinicalCaseMix?: { name: string; count: number }[];
  hourly?: { label: string; patients: number; billings: number }[];
}
```

---

## 3. Endpoints

### Auth (`/api/v1/auth`)
- `POST /auth/login` — Body: `{ email, password }` → `{ accessToken, tokenType: "bearer", refreshToken, user: AuthUser }` (+ sets `httpOnly` refresh cookie).
- `POST /auth/refresh` — Body: `{ refreshToken? }` or cookie → `{ accessToken, refreshToken, user: AuthUser }`.
- `GET /auth/me` — Bearer → `AuthUser`.
- `POST /auth/logout` — Body: `{ refreshToken? }` / cookie → `204` (+ clears cookie).
- `POST /auth/change-password` — Body: `{ oldPassword, newPassword }` → `{ accessToken, refreshToken, user: AuthUser }`.

### Admin Users (`/api/v1/admin/users`) — Backend-only
- `GET /admin/users`, `POST /admin/users`, `PATCH /admin/users/:id`, `POST /admin/users/:id/reset-password`

### Doctors (`/api/v1/doctors`)
- `GET /doctors` → `DoctorRecord[]` (`{ id, displayName, department, email }`)

### Patients (`/api/v1/patients`)
- `GET /patients?query=&area=&department=&page=&pageSize=` → `PaginatedResponse<Patient>` (`query` matches `id`, `fullName`, `phone`, `email`, and `area` case-insensitively)
- `GET /patients/areas` → `{ area: string; count: number }[]` (sorted by count desc, then area asc)
- `POST /patients?force=false` — Body: `CreatePatientRequest` (`PatientDraft & { department }`, `area` required 2–80 chars) → `Patient` (`409 POSSIBLE_DUPLICATE` with `details.existingPatient` including `area`)
- `PATCH /patients/:id` — Body: `UpdatePatientRequest` (optional `area` 2–80 chars) → `Patient`

### Appointments (`/api/v1/appointments`) — *UI removed; backend kept for compatibility*
- `GET /appointments?department=&date=&status=&page=&pageSize=` → `PaginatedResponse<Appointment>`
- `POST /appointments` — Body: `CreateAppointmentRequest` → `Appointment` (`409 DOUBLE_BOOKING`)
- `PATCH /appointments/:id` — Body: `Partial<Appointment>` → `Appointment` (`409 INVALID_TRANSITION`, `409 DOUBLE_BOOKING`)
- Note: The Reception and Orthopaedics portals no longer expose Appointments in the UI or fetch `/appointments` on load. Endpoints and database records remain intact for backward compatibility.

### Queue (`/api/v1/queue`)
- `GET /queue?department=&status=&date=&page=&pageSize=` → `PaginatedResponse<QueueEntry>`
- `POST /queue` — Body: `CreateQueueRequest` → `QueueEntry` (atomically creates token, Draft visit, and Invoice; sets `visitId`)
- `PATCH /queue/:id` — Body: `UpdateQueueRequest` → `QueueEntry` (`409 INVALID_TRANSITION`)

### Visits & Consultations (`/api/v1/visits`)
- `GET /visits?patientId=&department=&status=&page=&pageSize=` → `PaginatedResponse<Consultation>`
- `GET /visits/:visitId/consultation` → `Consultation` (includes `version`; each `investigationOrder` includes derived `status`: `"Pending" | "Received" | "Skipped"` and `documentCount`)
- `PUT /visits/:visitId/consultation` — Body: `SaveConsultationRequest` (accepts and ignores legacy `procedures` field; assigns stable `IVO-xxxx` IDs to new `investigationOrders` and preserves existing skip state) → `Consultation` (`409 VISIT_LOCKED`, `409 CONFLICT`). When `status` becomes `Finalized`, any linked `QueueEntry` (`visit_id == visitId`) not yet `Completed` is transitioned to `Completed` atomically with `COMPLETE_QUEUE_ON_FINALIZE` audit log and `queue.updated` WebSocket broadcast. Reopening to `Draft` does not change queue status.
- `PATCH /visits/:visitId/investigation-orders/:orderId` — **Doctor (`orthopaedics`) and `admin` only** (`403` for reception). Body: `{ skipped: boolean, reason?: string }` → `Consultation` (`409 VISIT_LOCKED` on Finalized visits; bumps `version`, logs `SKIP_INVESTIGATION_ORDER` / `UNSKIP_INVESTIGATION_ORDER`, broadcasts `visit.updated`).
- `PATCH /visits/:visitId/vitals` — Body: `Vitals` → `Vitals` / `Consultation`
- `POST /visits/:visitId/charges` — **Deprecated (`410 GONE`)**. Doctor-entered visit procedures have been removed; Reception adds invoice charges via `POST /invoices/:id/charges`.

### Invoices & Payments (`/api/v1/invoices`)
- `GET /invoices?department=&status=&page=&pageSize=` → `PaginatedResponse<Invoice>`
- `PATCH /invoices/:id` — Body: `{ consultationFee }` → `Invoice`
- `POST /invoices/:id/charges` — Body: `{ description, amount, qty?, unitPrice? }` → `ChargeItem`
- `PATCH /invoices/:id/charges/:chargeId` — Body: `{ description, amount }` → `ChargeItem` (`409 CHARGE_LOCKED` if `total < paid`)
- `DELETE /invoices/:id/charges/:chargeId` — `204` (`409 CHARGE_LOCKED` if `total < paid`)
- `POST /invoices/:id/payments` — Header: `Idempotency-Key`, Body: `{ amount, method, transactionReference? }` → `Payment`
- `DELETE /invoices/:id/payments/:paymentId` — `204` (soft void)
- `POST /invoices/:id/refunds` — Body: `{ amount, reason, method? }` → Refund record

### Follow-ups (`/api/v1/follow-ups`)
- `GET /follow-ups?department=&status=&dueBefore=&page=&pageSize=` → `PaginatedResponse<FollowUp>` (excludes soft-deleted rows)
- `POST /follow-ups` — Body: `CreateFollowUpRequest` → `FollowUp`
- `PATCH /follow-ups/:id` — Body: `UpdateFollowUpRequest` (`date`, `note` max 240 chars, `status`, `reminderStatus`, `reminderAction`) → `FollowUp`
  - **Permissions:** Reception can update `status`, `date` (Reschedule), and `reminderStatus`/`reminderAction`, but editing `note` is doctor-only (`403 FORBIDDEN` for reception). Doctors are scoped to their own department (`403` across departments).
  - **Validation:** `date` cannot be before today (IST) for non-completed follow-ups (`422 VALIDATION_ERROR`). Completed follow-ups reject `date` and `status` changes (`409 INVALID_TRANSITION`) while allowing `note` updates.
  - **Events & Audit:** Writes `UPDATE_FOLLOW_UP` audit log (`before`/`after`) and broadcasts WebSocket `follow_up.updated`.
- `DELETE /follow-ups/:id` — **Soft delete** (`deleted_at`, `deleted_by`) → `204 No Content`.
  - **Permissions:** Doctor roles (`orthopaedics` within own department) and `admin` only; reception receives `403 FORBIDDEN`.
  - **Events & Audit:** Writes `DELETE_FOLLOW_UP` audit log and broadcasts WebSocket `follow_up.deleted`. Excluded from `GET /follow-ups` and `GET /reports/summary`.

### Documents (`/api/v1/documents`, `/api/v1/patients/:patientId/documents`, `/api/v1/patients/:patientId/pending-investigations`)
- `GET /patients/:patientId/documents?page=&pageSize=` → `PaginatedResponse<PatientDocument>` (excludes soft-deleted and purged rows)
- `GET /patients/:patientId/pending-investigations?page=&pageSize=` → `PaginatedResponse<PendingInvestigationOut>` (orders with `Pending` status from patient's department visits, newest first)
- `POST /documents` — `multipart/form-data`: `patientId`, `category?`, `visitId?`, `investigationOrderId?`, `name?`, `file` → `PatientDocument` (`url: "/api/v1/documents/files/{id}"`, `investigationOrderId?`, `requestedLabel?`, `unskippedOrder`). Streams via `SpooledTemporaryFile` (2 MB RAM threshold) into configured `STORAGE_BACKEND` (`local | s3 | cloudinary`) under provider-independent key `patients/<patientId>/<uuid>`; returns `503 STORAGE_UNAVAILABLE` if storage fails and cleans up storage object if DB commit fails. Allowed on Finalized visits; defaults `category` from modality when `investigationOrderId` is provided.
- `GET /documents/files/:documentId` and `GET /documents/files/:documentId/view` — Authenticated binary `StreamingResponse` from the document's recorded `storageBackend` (`200 OK` or `206 Partial Content` for `Range: bytes=...`, `Accept-Ranges: bytes`, `Cache-Control: private, no-store`; SVG forced `attachment` + `Content-Security-Policy: sandbox`). Never redirects or exposes signed/public cloud URLs.
- `PATCH /documents/:id` — Body: `{ name }` → `PatientDocument`
- `DELETE /documents/:id` — `204` (soft delete; retains storage object until `scripts/purge_deleted_documents.py` sets `purged_at`)

### Charges Catalog (`/api/v1/catalog/charges`)
- `GET /catalog/charges` → `ClinicChargeItem[]`
- `POST /catalog/charges` → `ClinicChargeItem`
- `PUT /catalog/charges/:id` → `ClinicChargeItem`
- `DELETE /catalog/charges/:id` → `204`

### Medicine Catalog (`/api/v1/catalog/medicines`)
- **Permissions:** Doctor (`orthopaedics`) and `admin` only; `reception` receives `403 FORBIDDEN`.
- `GET /catalog/medicines?query=&activeOnly=&page=&pageSize=` → `PaginatedResponse<MedicineCatalogItem>` (excludes soft-deleted rows; `pageSize` max `200`).
- `POST /catalog/medicines` → `MedicineCatalogItem` (`409 DUPLICATE_MEDICINE` on case-insensitive `(name, strength)` collision).
- `PUT /catalog/medicines/:id` → `MedicineCatalogItem` (`409 DUPLICATE_MEDICINE`).
- `DELETE /catalog/medicines/:id` → `204 No Content` (soft delete via `deleted_at`; existing `prescription_items` snapshots are unaffected).
- Writes `CREATE_MEDICINE` / `UPDATE_MEDICINE` / `DELETE_MEDICINE` audit logs and broadcasts WebSocket `medicine.updated`.

### Body Region Templates (`/api/v1/templates/body-regions`)
- `GET /templates/body-regions` → `BodyRegionDefinition[]` (read-only server defaults for examination fields)
- `PUT /templates/body-regions` — **Admin only** (`403` for doctors/reception). Body: `BodyRegionDefinition[]` → `BodyRegionDefinition[]`

### Settings (`/api/v1/settings/fees`, `/api/v1/settings/bmi-scheme`, `/api/v1/settings/upload-limits`)
- `GET /settings/fees` → `FeeConfiguration`
- `PUT /settings/fees/:department` — Body: `{ amount, currency: "INR" }` → `FeeConfiguration`
- `GET /settings/upload-limits` (authenticated: `reception`, `orthopaedics`, `admin`) → `{ maxUploadBytes: number, maxUploadMb: number, storageBackend: "local" | "s3" | "cloudinary" }`. Defaults to `25 MB` for `local`/`s3` and `10 MB` for `cloudinary` unless `MAX_UPLOAD_BYTES` is explicitly set.

### Health (`/health`, `/health/ready`)
- `GET /health` → `{ status: "ok" }`
- `GET /health/ready` → `{ status: "ready", database: "connected", storage?: { backend, status } }` (`storage` sub-check runs when `STORAGE_BACKEND != "local"` under a 2 s timeout).

### Reports (`/api/v1/reports/summary`)
- `GET /reports/summary?from=&to=&department=` → `ReportSummary` (`procedureRevenue` retained for backward compatibility and returns `0.0`; `totalBillings` continues to include existing invoice charges so historical invoices remain accurate).

### Public Enquiries (`/api/v1/public/enquiries`, `/api/v1/enquiries`)
- `POST /public/enquiries` — Body: `{ name, phone, concern?, message?, website? }` (honeypot `website`)
- `GET /enquiries`, `PATCH /enquiries/:id` (reception)

### WebSocket (`/api/v1/ws`)
- Query `?token=` or first auth message `{ type: "auth", token: "..." }` or cookie.
- Text `"ping"` → `"pong"`.
- Unauthenticated → close code `4401`.
- Broadcasts `{ event, data, timestamp }`.

### Notifications (`/api/v1/notifications`)
- `GET /notifications/state` → `{ readKeys: string[], dismissedKeys: string[] }` (scoped to logged-in user; cleans up rows older than 60 days).
- `POST /notifications/read` — Body: `{ keys: string[] }` (1–500 validated keys) → `{ readKeys, dismissedKeys }`.
- `POST /notifications/dismiss` — Body: `{ keys: string[] }` (1–500 validated keys) → `{ readKeys, dismissedKeys }`.
- `POST /notifications/clear-all` — Body: `{ keys: string[] }` (1–500 validated keys) → `{ readKeys, dismissedKeys }`.
- Notification actions are not recorded in `audit_logs`.

### Audit Logs (`/api/v1/audit-logs`)
- `GET /audit-logs?from=&to=&action=&entityType=&entityId=&patientId=&userId=&q=&page=&pageSize=` → `PaginatedResponse<AuditLogItem>` (IST date boundaries, `pageSize` default 25 max 100, newest first, role-scoped).
- `GET /audit-logs/:id` → `AuditLogDetail` (includes `beforeData`/`afterData` with sensitive keys masked and long clinical text truncated; `403 FORBIDDEN` if outside role scope).

### Guided Examination & Investigation Catalog (`/api/v1/catalog`)
- **Permissions:** Read/suggest endpoints allow `orthopaedics` and `admin`; `reception` receives `403 FORBIDDEN`. Management endpoints (`POST`/`PUT`/`DELETE` and `/review`) are `admin`-only.
- `GET /catalog/examination-tree` → `{ contentStatusNotice, hasDraftContent, complaintChips, regions, problemTypes, detailNodes }` (includes `ETag` and `Cache-Control: private, max-age=60`; honors `If-None-Match` → `304`).
- `GET /catalog/investigations?query=&modality=&activeOnly=&page=&pageSize=` → `PaginatedResponse<InvestigationCatalogItem>`.
- `POST /catalog/investigation-suggestions` — Body: `{ findings: ExamFinding[] }` → `{ suggestions: InvestigationSuggestion[], disclaimer }`. De-duplicated across findings by `(investigationId, bodyPart, side)`.
- **Visits additions (`ConsultationSchema` & `SaveConsultationRequest`):** Added `examinationFindings: ExamFinding[]` and `investigationOrders: InvestigationOrder[]` (stored as JSONB snapshots on `visits`). Saving structured findings/orders also generates legacy `examination` and `investigation` summary text when omitted.
- **Admin management endpoints (no UI):**
  - `POST/PUT/DELETE /catalog/examination-nodes`, `POST /catalog/examination-nodes/:id/review`
  - `POST/PUT/DELETE /catalog/investigations`
  - `GET/POST/PUT/DELETE /catalog/investigation-rules`, `POST /catalog/investigation-rules/:id/review`
  - Mutations write `audit_logs` and broadcast WebSocket `catalog.updated`.

### BMI Scheme Settings (`/api/v1/settings/bmi-scheme`)
- `GET /settings/bmi-scheme` (readable by `reception`, `orthopaedics`, `admin`) → `{ scheme: "asia_pacific" | "who", schemes: [{ id, label, cutoffs }], notice }`.
- `PUT /settings/bmi-scheme` (`admin` only; `403 FORBIDDEN` for doctor and reception) — Body: `{ scheme: "asia_pacific" | "who" }` → `{ scheme, schemes, notice }`. Audit logged (`UPDATE_BMI_SCHEME`).

### Patient Past History (`/api/v1/patients/:patientId/past-history`, `/api/v1/catalog/past-history`)
- **Permissions:** Doctor (`orthopaedics`, own department) and `admin` only; `reception` receives `403 FORBIDDEN`.
- `GET /patients/:patientId/past-history?recordView=false` → `{ patientId, data, version, updatedAt, updatedByName }` (returns default empty structure with `version: 1` if none exists).
- `PUT /patients/:patientId/past-history` — Body: `{ version, data }` (`409 CONFLICT` on version mismatch; appends `patient_past_history_revisions`; logs `UPDATE_PAST_HISTORY` with truncated notes; broadcasts `patient.past_history.updated`).
- `GET /patients/:patientId/past-history/revisions?page=&pageSize=` → `PaginatedResponse<PastHistoryRevisionOut>` (read-only).
- `POST /visits/:visitId/past-history/review` → `Consultation` (`409 VISIT_LOCKED` on Finalized; copies current past history to `pastHistorySnapshot`, sets `pastHistoryReviewedAt`/`pastHistoryReviewedByName`, generates legacy `medicalHistory`/`allergies`, bumps `visit.version`).
- `GET /catalog/past-history` → `{ contentStatusNotice, hasDraftContent, sections, allergySynonyms }` (`ETag` / `304`).
- **Admin management endpoints (no UI):** `POST/PUT/DELETE /catalog/past-history`, `POST /catalog/past-history/:id/review`.

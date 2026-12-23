# OrthoNova Clinic — Documentation Guide

## Deliverables
- `OrthoNova_Project_Documentation.docx` — Editable Microsoft Word user & operations guide (19 pages, A4).
- `OrthoNova_Project_Documentation.pdf` — Print-ready PDF export generated directly from the Word document.
- `screenshots/` — Live UI screenshots and flow diagrams used in the documentation.

## How the Documentation Was Generated
1. **Live Screenshots:** Captured in `VITE_DATA_MODE=api` against the running frontend (`http://localhost:3000`) and backend (`http://127.0.0.1:8000`) using Playwright (`playwright-core` with Microsoft Edge) in fresh browser contexts with demo data only.
2. **Flow Diagrams:** Generated with Python (`matplotlib`) as high-DPI PNGs (`diag_patient_journey.png`, `diag_queue_status.png`).
3. **Word & PDF Build:** Built programmatically with `python-docx` (A4 layout, styled tables, Tip/Important callout boxes, `keep_with_next` headings, header/footer page numbering, and a Word Table of Contents field), then updated and exported to PDF via Microsoft Word COM.

## Screenshot & Diagram List
- `01_login.png` — Staff login screen
- `02_reception_dashboard.png` — Reception Dashboard
- `03_reception_queue.png` — Reception Queue & patient registration
- `04_reception_patients.png` — All Patients directory & Area filter
- `05_reception_billing.png` — Payments & Invoices
- `06_reception_followups.png` — Reception Follow-ups & WhatsApp reminders
- `07_reception_reports.png` — Reception Reports
- `08_reception_settings.png` — Settings (Consultation fee & hospital profile)
- `09_reception_audit.png` — Activity History
- `10_notifications_popover.png` — Notifications popover
- `11_doctor_dashboard.png` — Doctor Dashboard
- `12_doctor_consultation_queue.png` — Today's Consultation Queue
- `13_doctor_clinical_notes.png` — Clinical Workspace (Previous Visits, Complaints chips, Guided Exam)
- `14_doctor_guided_exam_modal.png` — Guided Examination builder modal
- `15_doctor_prescription.png` — Prescription tab & Medicines picker
- `16_doctor_documents_capture.png` — Camera & Scanner capture modal
- `17_doctor_medicines.png` — Medicines catalog
- `18_doctor_charges.png` — Charges reference catalog
- `19_doctor_followups.png` — Doctor Follow-ups (with Edit/Delete)
- `20_doctor_reports.png` — Doctor Reports
- `21_doctor_history.png` — Visit History
- `diag_patient_journey.png` — End-to-End Patient Journey diagram
- `diag_queue_status.png` — Queue & Visit Status Flow diagram

## How to Update When Features Change
1. Re-capture any changed screen into `docs/screenshots/` using the same filename (demo data only, no real patient data).
2. Update the corresponding section in the `.docx` file (or re-run the generator script) and update the Version History table in Section 12.
3. In Microsoft Word, right-click the Table of Contents -> **Update Field** -> **Update entire table**, then save and export a fresh PDF (`OrthoNova_Project_Documentation.pdf`).

import type { Appointment, BmiSchemeConfig, ChargeItem, Consultation, Department, ExaminationTree, ExamFinding, FollowUp, InvestigationCatalogItem, InvestigationSuggestion, Invoice, MedicineCatalogInput, MedicineCatalogItem, NewAppointmentInput, NewFollowUpInput, PastHistoryCatalogResponse, PastHistoryData, PastHistoryRevision, Patient, PatientDocument, PatientDraft, PatientPastHistoryResponse, Payment, PendingInvestigationItem, QueueEntry } from '../../types/domain';
import type { AppointmentSearchParams, AuditLogDetail, AuditLogItem, AuditLogSearchParams, CreateAppointmentRequest, CreateFollowUpRequest, CreatePatientRequest, CreateQueueRequest, CreateVisitChargeRequest, DocumentSearchParams, FollowUpSearchParams, InvoiceSearchParams, NotificationStateResponse, PaginatedResponse, PatientAreaCount, PatientSearchParams, QueueSearchParams, RecordPaymentRequest, ReportSummary, ReportSummaryRequest, SaveConsultationRequest, UpdateFollowUpRequest, UpdatePatientRequest, UpdateQueueRequest, UploadLimitsConfig } from './contracts';
import type { HospitalRepository } from '../repositories/types';
import { requestJson } from './httpClient';
import { stripDerivedVitals } from '../../utils/bmi';

const queryString = (params: object) => {
  const search = new URLSearchParams();
  Object.entries(params as Record<string, string | number | undefined>).forEach(([key, value]) => { if (value !== undefined && value !== '') search.set(key, String(value)); });
  return search.size ? `?${search.toString()}` : '';
};

export interface ApiRepository extends HospitalRepository {
  listVisits(params?: { patientId?: string; department?: string; status?: string; page?: number; pageSize?: number }): Promise<PaginatedResponse<Consultation>>;
  renameDocument(id: string, name: string): Promise<PatientDocument>;
  addInvoiceCharge(invoiceId: string, input: CreateVisitChargeRequest): Promise<ChargeItem>;
  deleteInvoiceCharge(invoiceId: string, chargeId: string): Promise<void>;
  updateInvoiceConsultationFee(invoiceId: string, consultationFee: number): Promise<Invoice>;
  deletePayment(invoiceId: string, paymentId: string): Promise<void>;
  updateInvoiceCharge(invoiceId: string, chargeId: string, input: { description: string; amount: number; qty?: number; unitPrice?: number }): Promise<ChargeItem>;
  listMedicines(params?: { query?: string; activeOnly?: boolean; page?: number; pageSize?: number }): Promise<PaginatedResponse<MedicineCatalogItem>>;
  createMedicine(input: MedicineCatalogInput): Promise<MedicineCatalogItem>;
  updateMedicine(id: string, input: MedicineCatalogInput): Promise<MedicineCatalogItem>;
  deleteMedicine(id: string): Promise<void>;
  listPatientAreas(): Promise<PatientAreaCount[]>;
  getNotificationState(): Promise<NotificationStateResponse>;
  markNotificationsRead(keys: string[]): Promise<NotificationStateResponse>;
  dismissNotifications(keys: string[]): Promise<NotificationStateResponse>;
  clearAllNotifications(keys: string[]): Promise<NotificationStateResponse>;
  listAuditLogs(params?: AuditLogSearchParams): Promise<PaginatedResponse<AuditLogItem>>;
  getAuditLogDetail(id: number): Promise<AuditLogDetail>;
  getExaminationTree(): Promise<ExaminationTree>;
  listInvestigations(params?: { query?: string; modality?: string; activeOnly?: boolean; page?: number; pageSize?: number }): Promise<PaginatedResponse<InvestigationCatalogItem>>;
  getInvestigationSuggestions(findings: ExamFinding[]): Promise<{ suggestions: InvestigationSuggestion[]; disclaimer: string }>;
  listPendingInvestigations(patientId: string, params?: { page?: number; pageSize?: number }): Promise<PaginatedResponse<PendingInvestigationItem>>;
  updateInvestigationOrderSkip(visitId: string, orderId: string, skipped: boolean, reason?: string): Promise<Consultation>;
  getPatientPastHistory(patientId: string, recordView?: boolean): Promise<PatientPastHistoryResponse>;
  savePatientPastHistory(patientId: string, version: number, data: PastHistoryData): Promise<PatientPastHistoryResponse>;
  listPastHistoryRevisions(patientId: string, params?: { page?: number; pageSize?: number }): Promise<PaginatedResponse<PastHistoryRevision>>;
  reviewVisitPastHistory(visitId: string): Promise<Consultation>;
  getPastHistoryCatalog(): Promise<PastHistoryCatalogResponse>;
  getBmiScheme(): Promise<BmiSchemeConfig>;
  getUploadLimits(): Promise<UploadLimitsConfig>;
}

export const hospitalApi: ApiRepository = {
  listPatients(params: PatientSearchParams = {}) { return requestJson<PaginatedResponse<Patient>>(`/patients${queryString(params)}`); },
  createPatient(input: PatientDraft & { department: Department }) { const body: CreatePatientRequest = input; return requestJson<Patient>('/patients', { method: 'POST', body: JSON.stringify(body) }); },
  updatePatient(id: string, patch: UpdatePatientRequest) { return requestJson<Patient>(`/patients/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(patch) }); },
  listAppointments(params: AppointmentSearchParams = {}) { return requestJson<PaginatedResponse<Appointment>>(`/appointments${queryString(params)}`); },
  scheduleAppointment(input: NewAppointmentInput) { const body: CreateAppointmentRequest = input; return requestJson<Appointment>('/appointments', { method: 'POST', body: JSON.stringify(body) }); },
  updateAppointment(id: string, patch: Partial<Appointment>) { return requestJson<Appointment>(`/appointments/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(patch) }); },
  listQueue(params: QueueSearchParams = {}) { return requestJson<PaginatedResponse<QueueEntry>>(`/queue${queryString(params)}`); },
  createQueue(input: CreateQueueRequest) {
    const cleanBody = { ...input, ...(input.vitals ? { vitals: stripDerivedVitals(input.vitals) } : {}) };
    return requestJson<QueueEntry>('/queue', { method: 'POST', body: JSON.stringify(cleanBody) });
  },
  updateQueueEntry(id: string, patch: UpdateQueueRequest) {
    const cleanBody = { ...patch, ...(patch.vitals ? { vitals: stripDerivedVitals(patch.vitals) } : {}) };
    return requestJson<QueueEntry>(`/queue/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(cleanBody) });
  },
  listInvoices(params: InvoiceSearchParams = {}) { return requestJson<PaginatedResponse<Invoice>>(`/invoices${queryString(params)}`); },
  recordPayment(input: RecordPaymentRequest) {
    const { invoiceId, ...payment } = input;
    const idempotencyKey = `pay-${invoiceId}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    return requestJson<Payment>(`/invoices/${encodeURIComponent(invoiceId)}/payments`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify(payment),
    });
  },
  listVisits(params: { patientId?: string; department?: string; status?: string; page?: number; pageSize?: number } = {}) {
    return requestJson<PaginatedResponse<Consultation>>(`/visits${queryString(params)}`);
  },
  getConsultation(visitId: string) { return requestJson<Consultation>(`/visits/${encodeURIComponent(visitId)}/consultation`); },
  saveConsultation(input: SaveConsultationRequest) {
    const cleanBody = { ...input, ...(input.vitals ? { vitals: stripDerivedVitals(input.vitals) } : {}) };
    return requestJson<Consultation>(`/visits/${encodeURIComponent(input.visitId)}/consultation`, { method: 'PUT', body: JSON.stringify(cleanBody) });
  },
  addVisitCharge(visitId: string, input: CreateVisitChargeRequest) { return requestJson<ChargeItem>(`/visits/${encodeURIComponent(visitId)}/charges`, { method: 'POST', body: JSON.stringify(input) }); },
  addInvoiceCharge(invoiceId: string, input: CreateVisitChargeRequest) { return requestJson<ChargeItem>(`/invoices/${encodeURIComponent(invoiceId)}/charges`, { method: 'POST', body: JSON.stringify(input) }); },
  deleteInvoiceCharge(invoiceId: string, chargeId: string) { return requestJson<void>(`/invoices/${encodeURIComponent(invoiceId)}/charges/${encodeURIComponent(chargeId)}`, { method: 'DELETE' }); },
  updateInvoiceConsultationFee(invoiceId: string, consultationFee: number) {
    return requestJson<Invoice>(`/invoices/${encodeURIComponent(invoiceId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ consultationFee }),
    });
  },
  deletePayment(invoiceId: string, paymentId: string) {
    return requestJson<void>(`/invoices/${encodeURIComponent(invoiceId)}/payments/${encodeURIComponent(paymentId)}`, {
      method: 'DELETE',
    });
  },
  updateInvoiceCharge(invoiceId: string, chargeId: string, input: { description: string; amount: number; qty?: number; unitPrice?: number }) {
    return requestJson<ChargeItem>(`/invoices/${encodeURIComponent(invoiceId)}/charges/${encodeURIComponent(chargeId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ description: input.description, amount: input.amount }),
    });
  },
  listFollowUps(params: FollowUpSearchParams = {}) { return requestJson<PaginatedResponse<FollowUp>>(`/follow-ups${queryString(params)}`); },
  createFollowUp(input: NewFollowUpInput) { const body: CreateFollowUpRequest = input; return requestJson<FollowUp>('/follow-ups', { method: 'POST', body: JSON.stringify(body) }); },
  updateFollowUp(id: string, patch: UpdateFollowUpRequest) { return requestJson<FollowUp>(`/follow-ups/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(patch) }); },
  deleteFollowUp(id: string) { return requestJson<void>(`/follow-ups/${encodeURIComponent(id)}`, { method: 'DELETE' }); },
  listMedicines(params: { query?: string; activeOnly?: boolean; page?: number; pageSize?: number } = {}) {
    return requestJson<PaginatedResponse<MedicineCatalogItem>>(`/catalog/medicines${queryString(params)}`);
  },
  createMedicine(input: MedicineCatalogInput) {
    return requestJson<MedicineCatalogItem>('/catalog/medicines', { method: 'POST', body: JSON.stringify(input) });
  },
  updateMedicine(id: string, input: MedicineCatalogInput) {
    return requestJson<MedicineCatalogItem>(`/catalog/medicines/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(input) });
  },
  deleteMedicine(id: string) {
    return requestJson<void>(`/catalog/medicines/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },
  listDocuments(params: DocumentSearchParams) { return requestJson<PaginatedResponse<PatientDocument>>(`/patients/${encodeURIComponent(params.patientId)}/documents${queryString({ page: params.page, pageSize: params.pageSize })}`); },
  uploadDocument(patientId: string, category: string, file: File, visitId?: string, name?: string, investigationOrderId?: string) {
    const body = new FormData();
    body.append('patientId', patientId);
    body.append('category', category);
    if (visitId) {
      body.append('visitId', visitId);
    }
    if (investigationOrderId) {
      body.append('investigationOrderId', investigationOrderId);
    }
    if (name) {
      body.append('name', name);
    }
    body.append('file', file, file.name);
    return requestJson<PatientDocument>('/documents', { method: 'POST', body });
  },
  listPendingInvestigations(patientId: string, params: { page?: number; pageSize?: number } = {}) {
    return requestJson<PaginatedResponse<PendingInvestigationItem>>(
      `/patients/${encodeURIComponent(patientId)}/pending-investigations${queryString(params)}`
    );
  },
  updateInvestigationOrderSkip(visitId: string, orderId: string, skipped: boolean, reason?: string) {
    return requestJson<Consultation>(
      `/visits/${encodeURIComponent(visitId)}/investigation-orders/${encodeURIComponent(orderId)}`,
      { method: 'PATCH', body: JSON.stringify({ skipped, reason }) }
    );
  },
  renameDocument(id: string, name: string) {
    return requestJson<PatientDocument>(`/documents/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ name }),
    });
  },
  deleteDocument(id: string) { return requestJson<void>(`/documents/${encodeURIComponent(id)}`, { method: 'DELETE' }); },
  getReportSummary(params: ReportSummaryRequest) { return requestJson<ReportSummary>(`/reports/summary${queryString(params)}`); },
  listPatientAreas() { return requestJson<PatientAreaCount[]>('/patients/areas'); },
  getNotificationState() { return requestJson<NotificationStateResponse>('/notifications/state'); },
  markNotificationsRead(keys: string[]) {
    return requestJson<NotificationStateResponse>('/notifications/read', { method: 'POST', body: JSON.stringify({ keys }) });
  },
  dismissNotifications(keys: string[]) {
    return requestJson<NotificationStateResponse>('/notifications/dismiss', { method: 'POST', body: JSON.stringify({ keys }) });
  },
  clearAllNotifications(keys: string[]) {
    return requestJson<NotificationStateResponse>('/notifications/clear-all', { method: 'POST', body: JSON.stringify({ keys }) });
  },
  listAuditLogs(params: AuditLogSearchParams = {}) {
    return requestJson<PaginatedResponse<AuditLogItem>>(`/audit-logs${queryString(params)}`);
  },
  getAuditLogDetail(id: number) {
    return requestJson<AuditLogDetail>(`/audit-logs/${id}`);
  },
  getExaminationTree() {
    return requestJson<ExaminationTree>('/catalog/examination-tree');
  },
  listInvestigations(params: { query?: string; modality?: string; activeOnly?: boolean; page?: number; pageSize?: number } = {}) {
    return requestJson<PaginatedResponse<InvestigationCatalogItem>>(`/catalog/investigations${queryString(params)}`);
  },
  getInvestigationSuggestions(findings: ExamFinding[]) {
    return requestJson<{ suggestions: InvestigationSuggestion[]; disclaimer: string }>('/catalog/investigation-suggestions', {
      method: 'POST',
      body: JSON.stringify({ findings }),
    });
  },
  getPatientPastHistory(patientId: string, recordView = false) {
    return requestJson<PatientPastHistoryResponse>(
      `/patients/${encodeURIComponent(patientId)}/past-history${recordView ? '?recordView=true' : ''}`
    );
  },
  savePatientPastHistory(patientId: string, version: number, data: PastHistoryData) {
    return requestJson<PatientPastHistoryResponse>(
      `/patients/${encodeURIComponent(patientId)}/past-history`,
      { method: 'PUT', body: JSON.stringify({ version, data }) }
    );
  },
  listPastHistoryRevisions(patientId: string, params: { page?: number; pageSize?: number } = {}) {
    return requestJson<PaginatedResponse<PastHistoryRevision>>(
      `/patients/${encodeURIComponent(patientId)}/past-history/revisions${queryString(params)}`
    );
  },
  reviewVisitPastHistory(visitId: string) {
    return requestJson<Consultation>(
      `/visits/${encodeURIComponent(visitId)}/past-history/review`,
      { method: 'POST' }
    );
  },
  getPastHistoryCatalog() {
    return requestJson<PastHistoryCatalogResponse>('/catalog/past-history');
  },
  getBmiScheme() {
    return requestJson<BmiSchemeConfig>('/settings/bmi-scheme');
  },
  getUploadLimits() {
    return requestJson<UploadLimitsConfig>('/settings/upload-limits');
  },
};

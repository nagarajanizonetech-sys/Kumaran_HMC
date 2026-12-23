import type { Appointment, ChargeItem, Consultation, Department, FollowUp, Invoice, NewAppointmentInput, NewFollowUpInput, NewQueueInput, Patient, PatientDocument, PatientDraft, Payment, QueueEntry, VisitType, Vitals } from '../../types/domain';

export interface PaginatedResponse<T> { items: T[]; page: number; pageSize: number; total: number; }
export interface PatientSearchParams { query?: string; area?: string; department?: Department; page?: number; pageSize?: number; }
export interface PatientAreaCount { area: string; count: number; }
export interface NotificationStateResponse { readKeys: string[]; dismissedKeys: string[]; }
export interface AuditLogItem {
  id: number;
  timestamp: string;
  userId?: string | null;
  userName?: string | null;
  role?: string | null;
  action: string;
  entityType: string;
  entityId?: string | null;
  patientId?: string | null;
  patientName?: string | null;
  summary: string;
  ip?: string | null;
}
export interface AuditLogDetail extends AuditLogItem {
  beforeData?: Record<string, unknown> | null;
  afterData?: Record<string, unknown> | null;
}
export interface AuditLogSearchParams {
  from?: string;
  to?: string;
  action?: string;
  entityType?: string;
  entityId?: string;
  patientId?: string;
  userId?: string;
  q?: string;
  page?: number;
  pageSize?: number;
}
export interface AppointmentSearchParams { department?: Department; date?: string; status?: string; page?: number; pageSize?: number; }
export interface QueueSearchParams { department?: Department; status?: QueueEntry['status']; date?: string; page?: number; pageSize?: number; }
export interface InvoiceSearchParams { department?: Department; status?: string; page?: number; pageSize?: number; }
export interface FollowUpSearchParams { department?: Department; status?: FollowUp['status']; dueBefore?: string; page?: number; pageSize?: number; }
export interface DocumentSearchParams { patientId: string; page?: number; pageSize?: number; }
export interface ReportSummaryRequest { from: string; to: string; department?: Department; }
export interface ReportSummary {
  from: string; to: string; department?: Department;
  registrations: number; appointments: number; completedVisits: number; walkIns: number;
  collections: number; outstandingBalance: number; followUpCompletion: number;
  paymentMethods: Partial<Record<Payment['method'], number>>;
  daily: { date: string; appointments: number; completedVisits: number; collections: number }[];
  departmentActivity: Partial<Record<Department, number>>;
}
export interface CreatePatientRequest extends PatientDraft { department: Department; }
export interface UpdatePatientRequest extends Partial<PatientDraft> {
  departments?: Department[];
}
export interface CreateAppointmentRequest extends NewAppointmentInput {}
export interface CreateQueueRequest extends NewQueueInput {}
export interface UpdateQueueRequest {
  status?: QueueEntry['status'];
  department?: Department;
  doctor?: string;
  visitType?: VisitType;
  note?: string;
  vitals?: Vitals;
  patientPhone?: string;
  patientFullName?: string;
  patientAddress?: string;
}
export interface SaveConsultationRequest extends Omit<Partial<Consultation>, 'department' | 'id' | 'patientId'> { visitId: string; patientId: string; department: Department; }
export interface RecordPaymentRequest extends Omit<Payment, 'id' | 'paidAt'> { invoiceId: string; }
export interface CreateFollowUpRequest extends NewFollowUpInput {}
export interface UpdateFollowUpRequest {
  status?: FollowUp['status'];
  date?: string;
  note?: string;
  reminderStatus?: FollowUp['reminderStatus'];
  reminderAction?: 'queue' | 'send' | 'two-days-before' | 'on-date' | 'manual';
}
export interface CreateVisitChargeRequest { description: string; amount: number; }
export interface QueueResponse extends QueueEntry {}
export interface ApiEntities {
  patients: PaginatedResponse<Patient>; appointments: PaginatedResponse<Appointment>; queue: PaginatedResponse<QueueEntry>;
  invoices: PaginatedResponse<Invoice>; followUps: PaginatedResponse<FollowUp>; documents: PaginatedResponse<PatientDocument>;
  charges: PaginatedResponse<ChargeItem>;
}
export interface UploadLimitsConfig {
  maxUploadBytes: number;
  maxUploadMb: number;
  storageBackend: 'local' | 's3' | 'cloudinary';
}

import { createContext, useContext, useEffect, useMemo, useRef, useState, type PropsWithChildren } from 'react';
import type {
  Appointment,
  BmiScheme,
  Consultation,
  Department,
  FeeConfiguration,
  FollowUp,
  Invoice,
  Patient,
  PatientDocument,
  Payment,
  QueueEntry,
} from '../../types/domain';
import { stripDerivedVitals } from '../../utils/bmi';
import { useAuth } from '../auth/AuthContext';
import { clearChargesCache } from '../charges/chargesService';
import { clearDoctorsCache } from '../doctors/doctorService';
import { clearTemplatesCache } from '../../features/doctors/clinical/bodyRegionTemplates';
import { clearExamTreeCache } from '../../features/doctors/clinical/examCatalogService';
import { clearPastHistoryCatalogCache } from '../../features/doctors/clinical/pastHistoryService';
import { hospitalApi } from './hospitalApi';
import type { UploadLimitsConfig } from './contracts';
import { requestJson } from './httpClient';
import { wsClient, type WsStatus } from './websocketClient';

export interface ApiHospitalState {
  patients: Patient[];
  appointments: Appointment[];
  queue: QueueEntry[];
  invoices: Invoice[];
  consultations: Consultation[];
  followUps: FollowUp[];
  fees: FeeConfiguration;
  bmiScheme: BmiScheme;
  uploadLimits: UploadLimitsConfig;
}

export interface ApiContextValue {
  state: ApiHospitalState;
  repository: any;
  mode: 'api';
  refetch: () => Promise<void>;
  isLoading: boolean;
  error: string | null;
  wsStatus: WsStatus;
}

export const ApiDataContext = createContext<ApiContextValue | null>(null);

const DEFAULT_STATE: ApiHospitalState = {
  patients: [],
  appointments: [],
  queue: [],
  invoices: [],
  consultations: [],
  followUps: [],
  fees: { orthopaedics: 900, currency: 'INR' },
  bmiScheme: 'asia_pacific',
  uploadLimits: { maxUploadBytes: 25 * 1024 * 1024, maxUploadMb: 25, storageBackend: 'local' },
};

async function fetchAllPages<T>(
  fetcher: (page: number, pageSize: number) => Promise<{ items: T[]; total: number }>,
  pageSize = 200,
): Promise<{ items: T[]; total: number }> {
  const first = await fetcher(1, pageSize);
  if (first.items.length >= first.total) {
    return first;
  }
  const all = [...first.items];
  const totalPages = Math.ceil(first.total / pageSize);
  for (let p = 2; p <= totalPages; p += 1) {
    const next = await fetcher(p, pageSize);
    all.push(...next.items);
  }
  return { items: all, total: first.total };
}

export function ApiProvider({ children }: PropsWithChildren) {
  const { user } = useAuth();
  const [state, setState] = useState<ApiHospitalState>(DEFAULT_STATE);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [wsStatus, setWsStatus] = useState<WsStatus>(wsClient.getStatus());

  const fetchClinicData = async () => {
    if (!user) {
      setIsLoading(false);
      return;
    }

    try {
      setError(null);
      const isClinician = user.role === 'orthopaedics';
      const deptFilter = isClinician ? user.role : (user.department || undefined);
      const [patientsRes, queueRes, invoicesRes, followUpsRes, visitsRes, feesRes, bmiSchemeRes, uploadLimitsRes] = await Promise.all([
        fetchAllPages((page, pageSize) => hospitalApi.listPatients({ page, pageSize })),
        fetchAllPages((page, pageSize) => hospitalApi.listQueue({ page, pageSize })),
        fetchAllPages((page, pageSize) => hospitalApi.listInvoices({ page, pageSize })),
        fetchAllPages((page, pageSize) => hospitalApi.listFollowUps({ page, pageSize })),
        fetchAllPages((page, pageSize) => hospitalApi.listVisits({ page, pageSize, ...(deptFilter ? { department: deptFilter } : {}) })),
        requestJson<FeeConfiguration>('/settings/fees'),
        hospitalApi.getBmiScheme().catch(() => ({ scheme: 'asia_pacific' as BmiScheme })),
        hospitalApi.getUploadLimits().catch(() => DEFAULT_STATE.uploadLimits),
      ]);

      setState((prev) => ({
        ...prev,
        patients: patientsRes.items,
        appointments: [],
        queue: queueRes.items,
        invoices: invoicesRes.items,
        followUps: followUpsRes.items,
        consultations: visitsRes.items,
        fees: feesRes,
        bmiScheme: bmiSchemeRes.scheme,
        uploadLimits: uploadLimitsRes,
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not fetch clinic data from API.');
    } finally {
      setIsLoading(false);
    }
  };

  const fetchClinicDataRef = useRef(fetchClinicData);
  fetchClinicDataRef.current = fetchClinicData;

  useEffect(() => {
    if (user) {
      setIsLoading(true);
      fetchClinicData();
      wsClient.connect();
    } else {
      wsClient.disconnect();
      setState(DEFAULT_STATE);
      setError(null);
      setIsLoading(false);
      clearChargesCache();
      clearDoctorsCache();
      clearTemplatesCache();
      clearExamTreeCache();
      clearPastHistoryCatalogCache();
    }
  }, [user]);

  useEffect(() => {
    const unsubStatus = wsClient.onStatusChange(setWsStatus);
    let debounceTimer: any = null;

    const unsubEvents = wsClient.subscribe((_msg) => {
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        fetchClinicDataRef.current();
      }, 150);
    });

    return () => {
      unsubStatus();
      unsubEvents();
      if (debounceTimer) clearTimeout(debounceTimer);
    };
  }, []);

  const repository = useMemo(() => {
    return {
      // Patients
      listPatients: hospitalApi.listPatients,
      createPatient: async (input: any) => {
        const created = await hospitalApi.createPatient(input);
        await fetchClinicData();
        return created;
      },
      updatePatient: async (id: string, patch: any) => {
        const updated = await hospitalApi.updatePatient(id, patch);
        await fetchClinicData();
        return updated;
      },

      // Appointments
      listAppointments: hospitalApi.listAppointments,
      scheduleAppointment: async (input: any) => {
        const created = await hospitalApi.scheduleAppointment(input);
        await fetchClinicData();
        return created;
      },
      addAppointment: async (input: any) => {
        const created = await hospitalApi.scheduleAppointment(input);
        await fetchClinicData();
        return created.id;
      },
      updateAppointment: async (id: string, patch: Partial<Appointment>) => {
        const updated = await hospitalApi.updateAppointment(id, patch);
        await fetchClinicData();
        return updated;
      },

      // Queue
      listQueue: hospitalApi.listQueue,
      createQueue: async (input: any) => {
        const created = await hospitalApi.createQueue(input);
        await fetchClinicData();
        return created;
      },
      addQueueEntry: async (input: any) => {
        const entry = await hospitalApi.createQueue(input);
        await fetchClinicData();
        return entry.id;
      },
      addPatientAndQueue: async (input: any) => {
        const patient = await hospitalApi.createPatient({
          fullName: input.fullName,
          dateOfBirth: input.dateOfBirth,
          gender: input.gender,
          phone: input.phone,
          email: input.email || undefined,
          address: input.address,
          area: input.area,
          emergencyContact: input.emergencyContact || undefined,
          department: input.department,
        });
        await hospitalApi.createQueue({
          patientId: patient.id,
          department: input.department,
          doctor: input.doctor,
          visitType: input.visitType,
          vitals: input.vitals,
          note: input.note,
        });
        await fetchClinicData();
        return patient.id;
      },
      updateQueueEntry: async (id: string, patch: any) => {
        const payload = typeof patch === 'string' ? { status: patch } : patch;
        const updated = await hospitalApi.updateQueueEntry(id, payload);
        await fetchClinicData();
        return updated;
      },
      updateVitals: async (visitId: string, vitalsInput: any) => {
        const res = await requestJson<any>(`/visits/${encodeURIComponent(visitId)}/vitals`, {
          method: 'PATCH',
          body: JSON.stringify(stripDerivedVitals(vitalsInput) ?? {}),
        });
        await fetchClinicData();
        return res;
      },

      // Invoices & Billing
      listInvoices: hospitalApi.listInvoices,
      addPayment: async (invoiceId: string, paymentInput: any) => {
        const idempotencyKey = `pay-${invoiceId}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        const res = await requestJson<Payment>(`/invoices/${encodeURIComponent(invoiceId)}/payments`, {
          method: 'POST',
          headers: {
            'Idempotency-Key': idempotencyKey,
          },
          body: JSON.stringify(paymentInput),
        });
        await fetchClinicData();
        return res;
      },
      recordRefund: async (invoiceId: string, refundInput: any) => {
        const res = await requestJson<any>(`/invoices/${encodeURIComponent(invoiceId)}/refunds`, {
          method: 'POST',
          body: JSON.stringify(refundInput),
        });
        await fetchClinicData();
        return res;
      },
      recordPayment: async (invoiceIdOrInput: any, maybePayment?: any) => {
        let payment: Payment;
        if (typeof invoiceIdOrInput === 'string') {
          const idempotencyKey = `pay-${invoiceIdOrInput}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
          payment = await requestJson<Payment>(`/invoices/${encodeURIComponent(invoiceIdOrInput)}/payments`, {
            method: 'POST',
            headers: {
              'Idempotency-Key': idempotencyKey,
            },
            body: JSON.stringify(maybePayment),
          });
        } else {
          payment = await hospitalApi.recordPayment(invoiceIdOrInput);
        }
        await fetchClinicData();
        return payment;
      },

      // Consultations
      listVisits: hospitalApi.listVisits,
      getConsultation: async (visitId: string) => {
        const consult = await hospitalApi.getConsultation(visitId);
        setState((prev) => {
          const exists = prev.consultations.some((c) => c.id === consult.id);
          return {
            ...prev,
            consultations: exists
              ? prev.consultations.map((c) => (c.id === consult.id ? consult : c))
              : [consult, ...prev.consultations],
          };
        });
        return consult;
      },
      saveConsultation: async (patientIdOrInput: any, departmentOrPatch?: any, patch?: any) => {
        let payload: any;
        if (typeof patientIdOrInput === 'string') {
          const patientId = patientIdOrInput;
          const department = departmentOrPatch;
          const update = patch || {};
          const visitId = update.id;
          payload = {
            visitId,
            patientId,
            department,
            version: update.version,
            vitals: update.vitals ? stripDerivedVitals(update.vitals) : undefined,
            symptoms: update.symptoms ?? '',
            medicalHistory: update.medicalHistory ?? '',
            allergies: update.allergies ?? '',
            examination: update.examination ?? '',
            assessment: update.assessment ?? '',
            diagnosis: update.diagnosis ?? '',
            investigation: update.investigation ?? '',
            treatmentPlan: update.treatmentPlan ?? '',
            prescription: (update.prescription || []).map((p: any) => ({
              id: p.id,
              medicineName: p.medicineName || '',
              strength: p.strength || '',
              dosage: p.dosage || '',
              route: p.route || '',
              frequency: p.frequency || '',
              duration: p.duration || '',
              instructions: p.instructions || '',
            })),
            followUpDate: update.followUpDate || undefined,
            painLocation: update.painLocation || undefined,
            side: update.side || undefined,
            bodyRegionTemplate: update.bodyRegionTemplate || undefined,
            examinationFindings: update.examinationFindings,
            investigationOrders: update.investigationOrders,
            status: update.status || 'Draft',
          };
        } else {
          payload = patientIdOrInput;
        }

        const saved = await hospitalApi.saveConsultation(payload);
        setState((prev) => {
          const exists = prev.consultations.some((c) => c.id === saved.id);
          return {
            ...prev,
            consultations: exists
              ? prev.consultations.map((c) => (c.id === saved.id ? saved : c))
              : [saved, ...prev.consultations],
            patients: prev.patients.map((p) =>
              p.id === saved.patientId ? { ...p, latestVisitAt: saved.visitedAt } : p,
            ),
          };
        });
        await fetchClinicData();
        return saved;
      },

      // Charges & Procedures
      addVisitCharge: hospitalApi.addVisitCharge,
      addServiceCharge: async (
        _patientId: string,
        _department: Department,
        description: string,
        amount: number,
        _addedBy: string,
        visitId?: string,
      ) => {
        if (!visitId) throw new Error('Visit ID is required to add a clinical charge in API mode.');
        const charge = await hospitalApi.addVisitCharge(visitId, { description, amount });
        await fetchClinicData();
        return charge;
      },
      addInvoiceCharge: async (
        invoiceId: string,
        description: string,
        amount: number,
        _addedBy?: string,
        _qty?: number,
      ) => {
        const charge = await hospitalApi.addInvoiceCharge(invoiceId, { description, amount });
        await fetchClinicData();
        return charge;
      },
      removeInvoiceCharge: async (invoiceId: string, chargeId: string) => {
        await hospitalApi.deleteInvoiceCharge(invoiceId, chargeId);
        await fetchClinicData();
      },
      updateInvoiceConsultationFee: async (invoiceId: string, consultationFee: number) => {
        await hospitalApi.updateInvoiceConsultationFee(invoiceId, consultationFee);
        await fetchClinicData();
      },
      removePayment: async (invoiceId: string, paymentId: string) => {
        await hospitalApi.deletePayment(invoiceId, paymentId);
        await fetchClinicData();
      },
      updateInvoiceCharge: async (
        invoiceId: string,
        chargeId: string,
        patch: { description: string; amount: number; qty?: number; unitPrice?: number }
      ) => {
        const updated = await hospitalApi.updateInvoiceCharge(invoiceId, chargeId, patch);
        await fetchClinicData();
        return updated;
      },

      // Follow-ups
      listFollowUps: hospitalApi.listFollowUps,
      createFollowUp: async (input: any) => {
        const created = await hospitalApi.createFollowUp(input);
        await fetchClinicData();
        return created;
      },
      addFollowUp: async (input: any) => {
        const created = await hospitalApi.createFollowUp(input);
        await fetchClinicData();
        return created.id;
      },
      updateFollowUp: async (id: string, patch: any) => {
        const updated = await hospitalApi.updateFollowUp(id, patch);
        await fetchClinicData();
        return updated;
      },
      deleteFollowUp: async (id: string) => {
        await hospitalApi.deleteFollowUp(id);
        setState((prev) => ({
          ...prev,
          followUps: prev.followUps.filter((item) => item.id !== id),
        }));
        await fetchClinicData();
      },

      // Documents
      listDocuments: hospitalApi.listDocuments,
      uploadDocument: async (
        patientId: string,
        category: string,
        file: File,
        visitId?: string,
        name?: string,
        investigationOrderId?: string
      ) => {
        const doc = await hospitalApi.uploadDocument(patientId, category, file, visitId, name, investigationOrderId);
        await fetchClinicData();
        return doc;
      },
      renameDocument: async (id: string, name: string) => {
        const doc = await hospitalApi.renameDocument(id, name);
        await fetchClinicData();
        return doc;
      },
      deleteDocument: async (id: string) => {
        await hospitalApi.deleteDocument(id);
        await fetchClinicData();
      },
      removeDocument: async (_patientId: string, _department?: Department, documentId?: string, _visitId?: string) => {
        if (documentId) {
          await hospitalApi.deleteDocument(documentId);
          await fetchClinicData();
        }
      },
      addDocuments: async (
        patientId: string,
        _department: Department,
        documents: Array<any>,
        visitId?: string,
      ) => {
        const results: PatientDocument[] = [];
        for (const doc of documents) {
          if (doc.file instanceof File) {
            const uploaded = await hospitalApi.uploadDocument(patientId, doc.category || 'Clinical note', doc.file, visitId, doc.name);
            results.push(uploaded);
          } else if (doc instanceof File) {
            const uploaded = await hospitalApi.uploadDocument(patientId, 'Clinical note', doc, visitId);
            results.push(uploaded);
          }
        }
        await fetchClinicData();
        return results;
      },

      // Settings
      updateFee: async (department: Department, amount: number) => {
        const updated = await requestJson<FeeConfiguration>(`/settings/fees/${department}`, {
          method: 'PUT',
          body: JSON.stringify({ amount, currency: 'INR' }),
        });
        setState((prev) => ({ ...prev, fees: updated }));
        return updated;
      },

      // Reports
      getReportSummary: hospitalApi.getReportSummary,

      // Patient Areas, Notifications & Audit History
      listPatientAreas: hospitalApi.listPatientAreas,
      getNotificationState: hospitalApi.getNotificationState,
      markNotificationsRead: hospitalApi.markNotificationsRead,
      dismissNotifications: hospitalApi.dismissNotifications,
      clearAllNotifications: hospitalApi.clearAllNotifications,
      listAuditLogs: hospitalApi.listAuditLogs,
      getAuditLogDetail: hospitalApi.getAuditLogDetail,
    };
  }, [user]);

  const value = useMemo(
    () => ({
      state,
      repository,
      mode: 'api' as const,
      refetch: fetchClinicData,
      wsStatus,
      isLoading,
      error,
    }),
    [state, repository, isLoading, error, wsStatus],
  );

  return (
    <ApiDataContext.Provider value={value}>
      {user && error && (
        <div
          role="alert"
          style={{
            background: '#FEF2F2',
            borderBottom: '1px solid #FECACA',
            color: '#991B1B',
            padding: '10px 18px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            fontSize: '13px',
            fontWeight: 500,
          }}
        >
          <span>Backend connection error: {error}. Showing no fallback data.</span>
          <button
            type="button"
            onClick={() => fetchClinicData()}
            style={{
              background: '#991B1B',
              color: '#FFFFFF',
              border: 'none',
              borderRadius: '6px',
              padding: '5px 12px',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Retry
          </button>
        </div>
      )}
      {children}
    </ApiDataContext.Provider>
  );
}

export function useApiData() {
  const context = useContext(ApiDataContext);
  if (!context) {
    throw new Error('useApiData must be used within an ApiProvider');
  }
  return context;
}

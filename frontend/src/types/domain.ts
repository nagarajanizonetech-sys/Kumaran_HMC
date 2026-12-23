export type Department = 'orthopaedics';
export type PortalRole = 'reception' | 'orthopaedics';
export type VisitType = 'New' | 'Follow-up' | 'Walk-in';
export type Gender = 'Female' | 'Male' | 'Other' | 'Prefer not to say';
export type AppointmentStatus = 'Scheduled' | 'Checked-in' | 'In progress' | 'Completed' | 'Cancelled' | 'No-show';
export type QueueStatus = 'Waiting' | 'Consulting' | 'Completed';
export type PaymentStatus = 'Paid' | 'Partial' | 'Due';
export type FollowUpStatus = 'Upcoming' | 'Completed' | 'Overdue' | 'Rescheduled' | 'Cancelled';
export type ReminderStatus = 'Not sent' | 'Queued' | 'Sent';

export interface Patient {
  id: string;
  fullName: string;
  dateOfBirth: string;
  gender: Gender;
  phone: string;
  email?: string;
  address: string;
  area?: string | null;
  emergencyContact?: string;
  departments: Department[];
  registeredAt: string;
  latestVisitAt?: string;
}

export interface PatientDraft {
  fullName: string;
  dateOfBirth: string;
  gender: Gender;
  phone: string;
  email?: string;
  address: string;
  area?: string;
  emergencyContact?: string;
}

export interface Appointment {
  id: string;
  patientId: string;
  department: Department;
  doctor: string;
  startsAt: string;
  visitType: VisitType;
  note?: string;
  status: AppointmentStatus;
}

export interface QueueEntry {
  id: string;
  token: string;
  patientId: string;
  visitId?: string;
  department: Department;
  doctor: string;
  arrivalAt: string;
  status: QueueStatus;
  paymentStatus: PaymentStatus;
  visitType: VisitType;
  note?: string;
  vitals?: Vitals;
}

export interface ChargeItem {
  id: string;
  description: string;
  amount: number;
  addedBy: string;
  createdAt: string;
  qty?: number;
  unitPrice?: number;
}

export interface Payment {
  id: string;
  amount: number;
  method: 'Cash' | 'UPI' | 'GPay' | 'PhonePe' | 'Card' | 'Other';
  transactionReference?: string;
  paidAt: string;
}

export interface Invoice {
  id: string;
  patientId: string;
  visitId?: string;
  department: Department;
  visitLabel: string;
  date: string;
  consultationFee: number;
  charges: ChargeItem[];
  payments: Payment[];
  total?: number;
  paid?: number;
  balance?: number;
  status?: PaymentStatus;
}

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

export type BmiScheme = 'asia_pacific' | 'who';

export interface BmiSchemeOption {
  id: BmiScheme;
  label: string;
  cutoffs: Record<string, string>;
}

export interface BmiSchemeConfig {
  scheme: BmiScheme;
  schemes: BmiSchemeOption[];
  notice: string;
}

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

export interface PrescriptionImage {
  id: string;
  name: string;
  mimeType: string;
  size: number;
  uploadedAt: string;
  dataUrl?: string;
  url?: string;
}

export interface PatientDocument {
  id: string;
  patientId: string;
  visitId?: string | null;
  investigationOrderId?: string | null;
  requestedLabel?: string | null;
  unskippedOrder?: boolean;
  name: string;
  mimeType: string;
  size: number;
  category: string;
  uploadedAt: string;
  dataUrl?: string;
  url?: string;
}

export interface BodyRegionTemplateData {
  region: string;
  side: 'Left' | 'Right' | 'Bilateral' | 'Not applicable';
  examinationFields: Record<string, string>;
  findings: string;
  treatmentAdvice: string;
  prescription: string;
  followUpInstructions: string;
}

export interface ExamNode {
  id: string;
  parentId?: string | null;
  kind: 'region' | 'side' | 'location' | 'problem_type' | 'detail' | 'complaint_chip';
  code: string;
  label: string;
  sortOrder: number;
  isActive: boolean;
  appliesTo: {
    sideMode?: 'left_right' | 'midline' | 'level';
    levels?: { code: string; label: string }[];
    isLowerLimb?: boolean;
    aliases?: string[];
    [key: string]: unknown;
  };
  redFlag: boolean;
  contentStatus: 'draft' | 'reviewed';
}

export interface ExamRegionNode extends ExamNode {
  locations: ExamNode[];
}

export interface ExaminationTree {
  contentStatusNotice: string;
  hasDraftContent: boolean;
  complaintChips: ExamNode[];
  regions: ExamRegionNode[];
  problemTypes: ExamNode[];
  detailNodes: ExamNode[];
}

export interface ExamFindingDetails {
  onset?: 'sudden_injury' | 'gradual' | '';
  durationValue?: string;
  durationUnit?: 'days' | 'weeks' | 'months' | 'years';
  severity?: 'mild' | 'moderate' | 'severe' | '';
  severityScore?: number | null;
  aggravatingFactors?: string;
  nightPain?: boolean | null;
  ableToBearWeight?: boolean | null;
  ableToMoveJoint?: boolean | null;
  previousInjuryOrSurgery?: string;
  otherRegionText?: string;
  otherLocationText?: string;
  otherProblemText?: string;
}

export interface ExamFindingPathLabels {
  region?: string;
  sideOrLevel?: string;
  locations?: string[];
  problemTypes?: string[];
  summary?: string;
}

export interface ExamFinding {
  id: string;
  regionCode: string;
  side?: string | null;
  level?: string | null;
  locationCodes: string[];
  problemTypeCodes: string[];
  details: ExamFindingDetails;
  notes: string;
  freeTextOther?: string | null;
  redFlag: boolean;
  pathLabels: ExamFindingPathLabels;
}

export type InvestigationModality =
  | 'X-ray'
  | 'MRI'
  | 'CT'
  | 'Ultrasound'
  | 'DEXA'
  | 'NCV/EMG'
  | 'Blood test'
  | 'Other';

export type InvestigationPriority = 'first_line' | 'if_needed' | 'specialist';

export interface InvestigationCatalogItem {
  id: string;
  name: string;
  modality: InvestigationModality;
  defaultView: string;
  bodyPartCode?: string | null;
  isActive: boolean;
}

export interface InvestigationSuggestion {
  investigationId: string;
  name: string;
  displayName: string;
  modality: InvestigationModality;
  defaultView: string;
  bodyPart?: string | null;
  side?: string | null;
  priority: InvestigationPriority;
  reasons: string[];
  reason: string;
}

export interface InvestigationOrder {
  id: string;
  investigationId?: string | null;
  name: string;
  modality: string;
  defaultView?: string;
  bodyPart?: string | null;
  side?: string | null;
  note?: string;
  reason?: string;
  priority?: string | null;
  advisedAt?: string | null;
  advisedBy?: string | null;
  isCustom?: boolean;
  skipped?: boolean;
  skippedReason?: string | null;
  skippedBy?: string | null;
  skippedAt?: string | null;
  status?: 'Pending' | 'Received' | 'Skipped';
  documentCount?: number;
}

export interface PendingInvestigationItem {
  visitId: string;
  visitedAt: string;
  visitStatus: 'Draft' | 'Finalized';
  orderId: string;
  name: string;
  modality: string;
  defaultView: string;
  bodyPart?: string | null;
  side?: string | null;
  reason: string;
  priority?: string | null;
  advisedAt?: string | null;
}

export interface Consultation {
  /** The unique identifier of the consultation, which corresponds directly to the visit ID. */
  id: string;
  patientId: string;
  department: Department;
  visitedAt: string;
  vitals: Vitals;
  symptoms: string;
  medicalHistory: string;
  allergies: string;
  examination: string;
  assessment: string;
  diagnosis: string;
  treatmentPlan: string;
  investigation?: string;
  prescription: PrescriptionItem[];
  prescriptionImages?: PrescriptionImage[];
  documents: PatientDocument[];
  procedures: ChargeItem[];
  followUpDate?: string;
  painLocation?: string;
  side?: 'Left' | 'Right' | 'Bilateral' | 'Not applicable';
  bodyRegionTemplate?: BodyRegionTemplateData;
  examinationFindings?: ExamFinding[];
  investigationOrders?: InvestigationOrder[];
  pastHistorySnapshot?: PastHistoryData | null;
  pastHistoryReviewedAt?: string | null;
  pastHistoryReviewedByName?: string | null;
  status: 'Draft' | 'Finalized';
}

export type PastHistorySectionStatus = 'not_asked' | 'none' | 'has_entries';

export interface MedicalHistoryItem {
  code: string;
  label: string;
  otherText?: string | null;
  since?: string | null;
  underTreatment?: boolean | null;
  controlled?: 'yes' | 'no' | 'unknown' | null;
  note?: string | null;
}

export interface SurgicalHistoryItem {
  id: string;
  operationCode: string;
  operationLabel: string;
  site: string;
  side: 'Left' | 'Right' | 'Both' | 'Not applicable';
  year?: string | null;
  implantPresent: boolean;
  implantDetails?: string | null;
  complications?: string | null;
  note?: string | null;
}

export interface PreviousInjuryItem {
  id: string;
  site: string;
  side: 'Left' | 'Right' | 'Both' | 'Not applicable';
  injuryType: string;
  injuryTypeLabel: string;
  year?: string | null;
  treatment: 'cast' | 'surgery' | 'physiotherapy' | 'none' | 'other';
  healedWell: 'yes' | 'no' | 'unknown';
  note?: string | null;
}

export interface DrugGroupItem {
  code: string;
  label: string;
  otherText?: string | null;
  note?: string | null;
}

export interface CurrentMedicineEntry {
  id: string;
  name: string;
  dose?: string | null;
  since?: string | null;
  note?: string | null;
}

export interface AllergyEntry {
  id: string;
  allergyType: 'Drug' | 'Latex' | 'Adhesive / plaster' | 'Food' | 'Other';
  substance: string;
  code?: string | null;
  reaction?: string | null;
  severity?: 'mild' | 'moderate' | 'severe' | null;
  note?: string | null;
}

export interface FamilyHistoryItem {
  code: string;
  label: string;
  otherText?: string | null;
  who?: string | null;
  note?: string | null;
}

export interface PastHistoryData {
  schemaVersion: number;
  medical: { status: PastHistorySectionStatus; items: MedicalHistoryItem[]; notes: string };
  surgical: { status: PastHistorySectionStatus; items: SurgicalHistoryItem[]; notes: string };
  injuries: { status: PastHistorySectionStatus; items: PreviousInjuryItem[]; notes: string };
  drugs: {
    status: PastHistorySectionStatus;
    items: DrugGroupItem[];
    medicines: CurrentMedicineEntry[];
    notes: string;
  };
  allergies: {
    status: PastHistorySectionStatus;
    noKnownAllergies: boolean;
    items: AllergyEntry[];
    notes: string;
  };
  family: { status: PastHistorySectionStatus; items: FamilyHistoryItem[]; notes: string };
  personal: {
    status: PastHistorySectionStatus;
    occupation?: string | null;
    dominantHand?: 'Right' | 'Left' | 'Ambidextrous' | '' | null;
    smoking?: 'Never' | 'Former' | 'Current' | '' | null;
    smokingDetails?: string | null;
    alcohol?: 'None' | 'Occasional' | 'Regular' | '' | null;
    physicalActivity?: 'Sedentary' | 'Light' | 'Moderate' | 'Heavy' | 'Sports person' | '' | null;
    sportName?: string | null;
    notes: string;
  };
  menstrual: {
    status: PastHistorySectionStatus;
    menstrualStatus?: 'Regular' | 'Irregular' | 'Menopause' | 'Not applicable' | '' | null;
    ageAtMenopause?: string | null;
    gravida?: string | null;
    para?: string | null;
    abortions?: string | null;
    currentlyPregnantOrBreastfeeding: boolean;
    hormoneTherapy: boolean;
    notes: string;
  };
}

export interface PatientPastHistoryResponse {
  patientId: string;
  data: PastHistoryData;
  version: number;
  updatedAt?: string | null;
  updatedByName?: string | null;
}

export interface PastHistoryRevision {
  id: number;
  patientId: string;
  version: number;
  changedSections: string[];
  changedByName?: string | null;
  changedAt: string;
  data: PastHistoryData;
}

export interface PastHistoryCatalogItem {
  id: string;
  section: string;
  code: string;
  label: string;
  sortOrder: number;
  isActive: boolean;
  config: {
    highlight?: boolean;
    orthopaedicImplant?: boolean;
    kind?: string;
    synonyms?: string[];
    [key: string]: unknown;
  };
  contentStatus: 'draft' | 'reviewed';
}

export interface PastHistoryCatalogResponse {
  contentStatusNotice: string;
  hasDraftContent: boolean;
  sections: Record<string, PastHistoryCatalogItem[]>;
  allergySynonyms: Record<string, string[]>;
}

export interface FollowUp {
  id: string;
  patientId: string;
  department: Department;
  doctor: string;
  date: string;
  status: FollowUpStatus;
  reminderStatus: ReminderStatus;
  note?: string;
}

export interface FeeConfiguration {
  orthopaedics: number;
  currency: 'INR';
}

export interface DemoState {
  patients: Patient[];
  appointments: Appointment[];
  queue: QueueEntry[];
  invoices: Invoice[];
  consultations: Consultation[];
  followUps: FollowUp[];
  fees: FeeConfiguration;
  bmiScheme?: BmiScheme;
}

export interface NewAppointmentInput {
  patientId: string;
  department: Department;
  doctor: string;
  startsAt: string;
  visitType: VisitType;
  note?: string;
}

export interface NewQueueInput {
  patientId: string;
  department: Department;
  doctor: string;
  visitType: VisitType;
  note?: string;
  vitals?: Vitals;
}

export interface NewFollowUpInput {
  patientId: string;
  department: Department;
  doctor: string;
  date: string;
  note?: string;
}

export type MedicineForm =
  | 'Tablet'
  | 'Capsule'
  | 'Syrup'
  | 'Injection'
  | 'Ointment/Gel'
  | 'Drops'
  | 'Other';

export interface MedicineCatalogItem {
  id: string;
  name: string;
  strength: string;
  form: MedicineForm;
  defaultDosage: string;
  defaultRoute: string;
  defaultFrequency: string;
  defaultDuration: string;
  defaultInstructions: string;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface MedicineCatalogInput {
  name: string;
  strength: string;
  form: MedicineForm;
  defaultDosage: string;
  defaultRoute: string;
  defaultFrequency: string;
  defaultDuration: string;
  defaultInstructions: string;
  isActive: boolean;
}

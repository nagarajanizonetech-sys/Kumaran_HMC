import type { Consultation, DemoState } from '../types/domain';

const at = (dayOffset: number, hour: number, minute = 0) => {
  const date = new Date();
  date.setDate(date.getDate() + dayOffset);
  date.setHours(hour, minute, 0, 0);
  return date.toISOString();
};
const isoDay = (offset: number) => {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  return date.toISOString().slice(0, 10);
};

const vitals = {
  bloodPressure: '122/78 mmHg',
  pulse: '74 bpm',
  temperature: '36.8 °C',
  height: '168 cm',
  weight: '64 kg',
  oxygenSaturation: '98%',
};

// ── OrthoNova Clinic — only orthopaedics department ──────────────────────────
const DOCTOR = 'Dr. M. John';

const consultations: Consultation[] = [
  {
    id: 'VIS-8801', patientId: 'UHID-1001', department: 'orthopaedics', visitedAt: at(-18, 10), vitals,
    symptoms: 'Right knee pain when climbing stairs for 3 months.', medicalHistory: 'No prior surgery.',
    allergies: 'No known drug allergies.', examination: 'Crepitus noted at right knee; range of motion limited.',
    assessment: 'Medial compartment osteoarthritis.',
    diagnosis: 'Right knee OA Grade II', treatmentPlan: 'Physiotherapy, NSAID course. Review in 4 weeks.',
    investigation: 'X-Ray Right Knee (AP & Lateral views): Reduced medial compartment joint space, mild marginal osteophytosis. No fracture.',
    prescription: [{ id: 'RX-1', medicineName: 'Diclofenac 50mg', strength: '50mg', dosage: '1 tablet', route: 'Oral', frequency: 'Twice daily', duration: '10 days', instructions: 'Take after food.' }],
    documents: [], procedures: [], followUpDate: isoDay(9), status: 'Finalized',
    painLocation: 'Right knee medial', side: 'Right',
  },
  {
    id: 'VIS-8802', patientId: 'UHID-1002', department: 'orthopaedics', visitedAt: at(-12, 11), vitals,
    symptoms: 'Left hip pain radiating to groin; difficulty walking.', medicalHistory: 'Hypertension managed.',
    allergies: 'No known allergies.', examination: 'Trendelenburg positive; ROM limited.',
    assessment: 'Avascular necrosis left hip — Stage II.',
    diagnosis: 'AVN left hip', treatmentPlan: 'Conservative management; core hip strengthening. Surgery may be indicated if progresses.',
    investigation: 'MRI Left Hip: Grade II Avascular Necrosis (AVN) of left femoral head with subchondral sclerosis.',
    prescription: [], documents: [], procedures: [],
    painLocation: 'Left hip', side: 'Left', status: 'Finalized',
  },
  {
    id: 'VIS-8803', patientId: 'UHID-1003', department: 'orthopaedics', visitedAt: at(-6, 9), vitals: { ...vitals, bloodPressure: '118/76 mmHg', pulse: '72 bpm' },
    symptoms: 'Right shoulder pain after fall during sports.', medicalHistory: 'Competitive badminton player.',
    allergies: 'None reported.', examination: 'Painful arc 60°–120°; impingement sign positive.', assessment: '', diagnosis: '', treatmentPlan: '',
    prescription: [], documents: [], procedures: [], painLocation: 'Right shoulder', side: 'Right', status: 'Draft',
  },
  {
    id: 'VIS-8804', patientId: 'UHID-1004', department: 'orthopaedics', visitedAt: at(-3, 14), vitals,
    symptoms: 'Lower back pain with radiation to right leg.', medicalHistory: 'Sedentary desk job.', allergies: 'Not recorded.',
    examination: '', assessment: '', diagnosis: '', treatmentPlan: '', prescription: [], documents: [], procedures: [],
    painLocation: 'Lumbar spine', side: 'Right', status: 'Draft',
  },
];

export const createSeedState = (): DemoState => ({
  fees: { orthopaedics: 900, currency: 'INR' },
  patients: [
    // UHID = permanent unique health ID (auto-increment, never changes per patient)
    { id: 'UHID-1001', fullName: 'Aarav Mehta',    dateOfBirth: '1993-06-14', gender: 'Male',   phone: '+91 98765 41021', email: 'aarav.mehta@example.test',   address: '12 Lakeview Road, Trichy',     area: 'Thillai Nagar', emergencyContact: '+91 98765 41022', departments: ['orthopaedics'], registeredAt: at(-42, 9),  latestVisitAt: at(-18, 10) },
    { id: 'UHID-1002', fullName: 'Mira Shah',       dateOfBirth: '1987-11-03', gender: 'Female', phone: '+91 98220 34108', email: 'mira.shah@example.test',       address: '8 Cedar Avenue, Trichy',       area: 'Anna Nagar',    departments: ['orthopaedics'], registeredAt: at(-36, 11), latestVisitAt: at(-12, 11) },
    { id: 'UHID-1003', fullName: 'Ishaan Rao',      dateOfBirth: '2000-02-20', gender: 'Male',   phone: '+91 97655 11870', address: '44 Park Street, Trichy',       area: 'Woraiyur',      departments: ['orthopaedics'], registeredAt: at(-23, 12), latestVisitAt: at(-6, 9)  },
    { id: 'UHID-1004', fullName: 'Ananya Iyer',     dateOfBirth: '1979-09-08', gender: 'Female', phone: '+91 98901 77214', email: 'ananya.iyer@example.test',      address: '29 Willow Lane, Trichy',       area: 'Srirangam',     departments: ['orthopaedics'], registeredAt: at(-14, 15), latestVisitAt: at(-3, 14) },
    { id: 'UHID-1005', fullName: 'Kabir Nair',      dateOfBirth: '1996-03-25', gender: 'Male',   phone: '+91 99701 62542', email: 'kabir.nair@example.test',       address: '5 Riverside Walk, Trichy',    area: 'KK Nagar',      departments: ['orthopaedics'], registeredAt: at(-9,  10), latestVisitAt: at(-2, 16) },
    { id: 'UHID-1006', fullName: 'Leena Kapoor',    dateOfBirth: '1968-12-17', gender: 'Female', phone: '+91 98190 56231', address: '19 Garden View, Trichy',      area: 'Cantonment',    departments: ['orthopaedics'], registeredAt: at(-7,  13), latestVisitAt: at(-1, 10) },
    { id: 'UHID-1007', fullName: 'Devika Menon',    dateOfBirth: '1990-08-30', gender: 'Female', phone: '+91 99870 22615', email: 'devika.menon@example.test',     address: '63 Hillcrest, Trichy',         area: 'Thillai Nagar', departments: ['orthopaedics'], registeredAt: at(-4,  11) },
    { id: 'UHID-1008', fullName: 'Rohan Desai',     dateOfBirth: '1984-01-12', gender: 'Male',   phone: '+91 98600 39941', address: '7 Orchard Road, Trichy',      area: 'Anna Nagar',    departments: ['orthopaedics'], registeredAt: at(-2,  9)  },
  ],
  appointments: [
    // Token (O-XXX) = daily queue token; changes every visit. UHID is the fixed patient identity.
    { id: 'APT-7201', patientId: 'UHID-1001', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 9, 30),  visitType: 'Follow-up', note: 'Knee pain follow-up',          status: 'Checked-in' },
    { id: 'APT-7202', patientId: 'UHID-1002', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 10),     visitType: 'Follow-up', note: 'Hip pain review',               status: 'Scheduled'  },
    { id: 'APT-7203', patientId: 'UHID-1003', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 10, 30), visitType: 'New',       note: '',                              status: 'Scheduled'  },
    { id: 'APT-7204', patientId: 'UHID-1004', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 11),     visitType: 'Follow-up', note: 'Back pain + leg radiation',     status: 'In progress'},
    { id: 'APT-7205', patientId: 'UHID-1005', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 12),     visitType: 'Walk-in',   note: 'Acute ankle sprain',           status: 'Scheduled'  },
    { id: 'APT-7206', patientId: 'UHID-1006', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 12, 30), visitType: 'New',       note: '',                              status: 'Scheduled'  },
    { id: 'APT-7207', patientId: 'UHID-1007', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 14),     visitType: 'New',       note: '',                              status: 'Scheduled'  },
    { id: 'APT-7208', patientId: 'UHID-1008', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(0, 15),     visitType: 'Follow-up', note: 'Review wrist fracture',        status: 'Scheduled'  },
    { id: 'APT-7209', patientId: 'UHID-1001', department: 'orthopaedics', doctor: DOCTOR, startsAt: at(2, 10),     visitType: 'Follow-up', note: 'Future follow-up',              status: 'Scheduled'  },
  ],
  queue: [
    // token = O-XXX (Ortho daily token — resets each day, assigned at reception)
    { id: 'Q-5101', visitId: 'VIS-8801', vitals, token: 'O-001', patientId: 'UHID-1001', department: 'orthopaedics', doctor: DOCTOR, arrivalAt: at(0, 9, 12), status: 'Waiting',    paymentStatus: 'Due', visitType: 'Follow-up', note: 'Knee pain follow-up' },
    { id: 'Q-5102', visitId: 'VIS-8804', vitals, token: 'O-002', patientId: 'UHID-1004', department: 'orthopaedics', doctor: DOCTOR, arrivalAt: at(0, 9, 25), status: 'Consulting', paymentStatus: 'Due', visitType: 'Follow-up', note: 'Back pain + leg radiation' },
    { id: 'Q-5103',                       vitals, token: 'O-003', patientId: 'UHID-1005', department: 'orthopaedics', doctor: DOCTOR, arrivalAt: at(0, 9, 41), status: 'Waiting',    paymentStatus: 'Due', visitType: 'Walk-in',   note: 'Acute ankle sprain' },
  ],
  invoices: [
    { id: 'INV-3401', patientId: 'UHID-1001', visitId: 'VIS-8801', department: 'orthopaedics', visitLabel: 'Orthopaedics follow-up · APT-7201', date: at(0, 9, 30), consultationFee: 900, charges: [], payments: [] },
    { id: 'INV-3402', patientId: 'UHID-1002', visitId: 'VIS-8802', department: 'orthopaedics', visitLabel: 'Orthopaedics follow-up · APT-7202', date: at(0, 10),    consultationFee: 900, charges: [{ id: 'CH-10', description: 'X-ray assessment', amount: 350, addedBy: DOCTOR, createdAt: at(0, 8) }], payments: [{ id: 'PAY-11', amount: 500, method: 'UPI', transactionReference: 'DEMO-UPI-4418', paidAt: at(0, 8, 10) }] },
    { id: 'INV-3403', patientId: 'UHID-1004', visitId: 'VIS-8804', department: 'orthopaedics', visitLabel: 'Orthopaedics consultation · APT-7204', date: at(0, 11),  consultationFee: 900, charges: [], payments: [] },
  ],
  consultations,
  followUps: [
    { id: 'FU-2101', patientId: 'UHID-1001', department: 'orthopaedics', doctor: DOCTOR, date: isoDay(9),   status: 'Upcoming', reminderStatus: 'Not sent', note: 'Knee pain review' },
    { id: 'FU-2102', patientId: 'UHID-1002', department: 'orthopaedics', doctor: DOCTOR, date: isoDay(0),   status: 'Upcoming', reminderStatus: 'Queued',   note: 'Hip pain review' },
    { id: 'FU-2103', patientId: 'UHID-1005', department: 'orthopaedics', doctor: DOCTOR, date: isoDay(-2),  status: 'Overdue',  reminderStatus: 'Not sent', note: 'Follow-up pending' },
    { id: 'FU-2104', patientId: 'UHID-1006', department: 'orthopaedics', doctor: DOCTOR, date: isoDay(14),  status: 'Upcoming', reminderStatus: 'Not sent', note: 'Review shoulder symptoms' },
  ],
});

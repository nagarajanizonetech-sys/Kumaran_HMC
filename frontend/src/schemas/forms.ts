import { z } from 'zod';

export const patientSchema = z.object({
  fullName: z.string().trim().min(2, 'Enter the patient’s full name.').max(60, 'Name must be under 60 characters.'),
  dateOfBirth: z.string().min(1, 'Choose a date of birth.'),
  gender: z.enum(['Female', 'Male', 'Other']),
  phone: z.string().trim()
    .length(10, 'Mobile number must be exactly 10 digits.')
    .regex(/^\d{10}$/, 'Mobile number must contain numbers only.'),
  email: z.union([z.string().email('Enter a valid email address.').max(80), z.literal('')]).optional(),
  address: z.string().trim().min(4, 'Enter the patient’s address.').max(150, 'Address must be under 150 characters.'),
  area: z
    .string()
    .transform((v) => v.trim().replace(/\s+/g, ' '))
    .pipe(z.string().min(2, 'Enter the patient’s area (at least 2 characters).').max(80, 'Area must be under 80 characters.')),
  emergencyContact: z.union([
    z.string().trim().regex(/^\d{10}$/, 'Emergency contact must be a 10-digit mobile number.'),
    z.literal('')
  ]).optional(),
});

export const paymentSchema = z.object({
  amount: z.coerce.number().positive('Enter a payment amount greater than zero.'),
  method: z.enum(['Cash', 'UPI', 'GPay', 'PhonePe', 'Card', 'Other']),
  transactionReference: z.string().max(80).optional(),
});

export const prescriptionSchema = z.object({
  medicineName: z.string().trim().min(1, 'Enter the medicine name.'),
  strength: z.string().trim().min(1, 'Enter the strength/dosage (e.g. 1%, 500mg).'),
  dosage: z.string().trim().min(1, 'Enter or select the dosage form (e.g. Cream, Tablet).'),
  route: z.string().trim().min(1, 'Enter or select the route (e.g. Topical, Oral).'),
  frequency: z.string().trim().min(1, 'Enter or select the frequency (e.g. Twice daily).'),
  duration: z.string().trim().min(1, 'Enter or select the duration (e.g. 7 days).'),
  instructions: z.string().max(240).optional(),
});

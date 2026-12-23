import { differenceInYears, format, isValid, parseISO } from 'date-fns';
import type { Department } from '../types/domain';
import { fetchAuthenticatedResponse } from '../services/api/httpClient';

export const money = (amount: number) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(amount);
export const dateLabel = (value: string | Date, pattern = 'd MMM yyyy') => {
  const date = typeof value === 'string' ? parseISO(value) : value;
  return isValid(date) ? format(date, pattern) : '—';
};
export const timeLabel = (value: string | Date) => dateLabel(value, 'h:mm a');
export const dateTimeLabel = (value: string | Date) => dateLabel(value, 'd MMM, h:mm a');
export const getAge = (birthDate: string) => {
  const date = parseISO(birthDate);
  return isValid(date) ? differenceInYears(new Date(), date) : undefined;
};
export const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('');
export const departmentLabel = (_department: Department) => 'Orthopaedics';
export const shortDepartment = (_department: Department) => 'Orthopaedics';
export const localDateTimeInput = (value = new Date()) => {
  const shifted = new Date(value.getTime() - value.getTimezoneOffset() * 60_000);
  return shifted.toISOString().slice(0, 16);
};
export const patientInvoiceTotals = (invoice: {
  consultationFee?: number;
  charges?: { amount: number }[];
  payments?: { amount: number }[];
  total?: number;
  paid?: number;
  balance?: number;
  status?: string;
}) => {
  if (invoice.total !== undefined && invoice.paid !== undefined && invoice.balance !== undefined && invoice.status !== undefined) {
    return {
      total: invoice.total,
      paid: invoice.paid,
      balance: invoice.balance,
      status: invoice.status as 'Paid' | 'Partial' | 'Due',
    };
  }
  const fee = invoice.consultationFee ?? 0;
  const total = fee + (invoice.charges || []).reduce((sum, item) => sum + item.amount, 0);
  const paid = (invoice.payments || []).reduce((sum, payment) => sum + payment.amount, 0);
  return {
    total,
    paid,
    balance: Math.max(0, total - paid),
    status: paid >= total ? ('Paid' as const) : paid > 0 ? ('Partial' as const) : ('Due' as const),
  };
};

/**
 * Compares an ISO date string or Date with a YYYY-MM-DD string
 */
export const isSameISODate = (isoString?: string | null, targetYMD?: string | null): boolean => {
  if (!isoString || !targetYMD) return false;
  try {
    const date = typeof isoString === 'string' ? parseISO(isoString) : isoString;
    if (!isValid(date)) return false;
    const ymd = format(date, 'yyyy-MM-dd');
    return ymd === targetYMD;
  } catch {
    return false;
  }
};

/**
 * Checks whether an ISO date string matches a search query like "oct 11", "11 oct", "october 11", "2026-10-11", "11/10"
 */
export const matchesDateSearch = (isoString?: string | null, query?: string | null): boolean => {
  if (!isoString || !query) return false;
  const q = query.trim().toLowerCase();
  if (!q) return false;
  try {
    const date = typeof isoString === 'string' ? parseISO(isoString) : isoString;
    if (!isValid(date)) return false;

    const variations = [
      format(date, 'yyyy-MM-dd'),
      format(date, 'd MMM yyyy').toLowerCase(),
      format(date, 'd MMMM yyyy').toLowerCase(),
      format(date, 'd MMM').toLowerCase(),
      format(date, 'MMM d').toLowerCase(),
      format(date, 'd MMMM').toLowerCase(),
      format(date, 'MMMM d').toLowerCase(),
      format(date, 'dd/MM/yyyy'),
      format(date, 'dd-MM-yyyy'),
      format(date, 'd/M/yyyy'),
      format(date, 'd-M-yyyy'),
      format(date, 'MMMM').toLowerCase(),
      format(date, 'MMM').toLowerCase(),
    ];

    return variations.some((v) => v.includes(q) || q.includes(v));
  } catch {
    return false;
  }
};

export const resolveDocumentUrl = (doc?: { url?: string; dataUrl?: string } | null): string => {
  if (!doc) return '';
  if (doc.url) {
    if (doc.url.startsWith('http://') || doc.url.startsWith('https://')) return doc.url;
    const rawBase = (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL)
      ? String(import.meta.env.VITE_API_BASE_URL).trim()
      : '';
    const envBase = rawBase ? rawBase.replace(/\/api\/v1\/?$/, '').replace(/\/+$/, '') : '';
    return `${envBase}${doc.url.startsWith('/') ? '' : '/'}${doc.url}`;
  }
  return doc.dataUrl || '';
};

/**
 * Returns an inline-safe URL for document preview.
 * Prefers local dataUrl if present (avoids network requests).
 * Appends /view to backend file endpoints so browser download managers (like IDM)
 * do not intercept inline PDF embedding.
 */
export const resolveInlineDocumentUrl = (doc?: { url?: string; dataUrl?: string } | null): string => {
  if (!doc) return '';
  if (doc.dataUrl) return doc.dataUrl;
  const url = resolveDocumentUrl(doc);
  if (url && url.includes('/api/v1/documents/files/') && !url.includes('/view')) {
    const [base, query] = url.split('?');
    return `${base}/view${query ? `?${query}` : ''}`;
  }
  return url;
};

/**
 * Global cache of generated PDF Blob URLs to prevent premature garbage collection
 * or revocation while the user is actively viewing, zooming, or reloading the PDF document.
 */
const pdfBlobCache = new Map<string, string>();
const imageBlobCache = new Map<string, string>();

export function clearDocumentBlobCaches(): void {
  for (const url of pdfBlobCache.values()) {
    if (url.startsWith('blob:')) {
      try { URL.revokeObjectURL(url); } catch {}
    }
  }
  pdfBlobCache.clear();
  for (const url of imageBlobCache.values()) {
    if (url.startsWith('blob:')) {
      try { URL.revokeObjectURL(url); } catch {}
    }
  }
  imageBlobCache.clear();
}

export const fetchImageBlobUrl = async (doc?: { url?: string; dataUrl?: string; name?: string; mimeType?: string } | null): Promise<string> => {
  if (!doc) return '';
  if (doc.dataUrl) return doc.dataUrl;
  const rawUrl = resolveInlineDocumentUrl(doc);
  if (!rawUrl) return '';
  if (rawUrl.startsWith('blob:') || rawUrl.startsWith('data:')) return rawUrl;

  const cacheKey = rawUrl;
  if (imageBlobCache.has(cacheKey)) {
    const cached = imageBlobCache.get(cacheKey);
    if (cached) return cached;
  }

  const res = await fetchAuthenticatedResponse(rawUrl, {
    headers: { Accept: 'image/*, application/octet-stream, */*' },
  });
  const blob = await res.blob();
  const blobUrl = URL.createObjectURL(blob);
  if (imageBlobCache.size >= 50) {
    const oldestKey = imageBlobCache.keys().next().value;
    if (oldestKey) {
      const oldUrl = imageBlobCache.get(oldestKey);
      imageBlobCache.delete(oldestKey);
      if (oldUrl && oldUrl.startsWith('blob:')) {
        try { URL.revokeObjectURL(oldUrl); } catch {}
      }
    }
  }
  imageBlobCache.set(cacheKey, blobUrl);
  return blobUrl;
};

/**
 * Resolves a reliable local Blob URL for inline PDF previewing.
 * Converts base64 data URLs or fetches remote document bytes into a local Blob URL
 * (blob:http://localhost:3000/...), which ensures same-origin rendering in Chrome,
 * eliminates CORS issues, and prevents IDM or other download managers from hijacking the PDF preview.
 */
export const fetchPdfBlobUrl = async (doc?: { url?: string; dataUrl?: string; name?: string } | null): Promise<string> => {
  if (!doc) return '';

  const cacheKey = (doc.dataUrl || doc.url || doc.name || '').trim();
  if (cacheKey && pdfBlobCache.has(cacheKey)) {
    const cached = pdfBlobCache.get(cacheKey);
    if (cached) return cached;
  }

  const cacheAndReturn = (blobUrl: string): string => {
    if (cacheKey && blobUrl) {
      if (pdfBlobCache.size > 50) {
        const oldestKey = pdfBlobCache.keys().next().value;
        if (oldestKey) {
          const oldUrl = pdfBlobCache.get(oldestKey);
          pdfBlobCache.delete(oldestKey);
          if (oldUrl && oldUrl.startsWith('blob:')) {
            try { URL.revokeObjectURL(oldUrl); } catch {}
          }
        }
      }
      pdfBlobCache.set(cacheKey, blobUrl);
    }
    return blobUrl;
  };

  // 1. Priority: Local dataUrl (already in memory from upload)
  if (doc.dataUrl) {
    if (doc.dataUrl.startsWith('blob:')) return cacheAndReturn(doc.dataUrl);
    if (doc.dataUrl.startsWith('data:')) {
      try {
        const res = await fetch(doc.dataUrl);
        const blob = await res.blob();
        const pdfBlob = new Blob([blob], { type: 'application/pdf' });
        return cacheAndReturn(URL.createObjectURL(pdfBlob));
      } catch {
        return doc.dataUrl;
      }
    }
    return doc.dataUrl;
  }

  const rawUrl = resolveDocumentUrl(doc);
  if (!rawUrl) return '';
  if (rawUrl.startsWith('blob:')) return cacheAndReturn(rawUrl);
  if (rawUrl.startsWith('data:')) {
    try {
      const res = await fetch(rawUrl);
      const blob = await res.blob();
      return cacheAndReturn(URL.createObjectURL(new Blob([blob], { type: 'application/pdf' })));
    } catch {
      return rawUrl;
    }
  }

  // 2. Fetch remote document bytes into a local Blob URL using refresh-aware auth
  const urlsToTry: string[] = [];
  if (rawUrl.includes('/api/v1/documents/files/')) {
    const [base, query] = rawUrl.split('?');
    if (!base.endsWith('/view')) {
      urlsToTry.push(`${base}/view${query ? `?${query}` : ''}`);
    }
  }
  urlsToTry.push(rawUrl);

  for (const url of urlsToTry) {
    try {
      const res = await fetchAuthenticatedResponse(url, {
        headers: { Accept: 'application/pdf, application/octet-stream, */*' },
      });
      const cType = res.headers.get('content-type') || '';
      if (cType.includes('application/json') || cType.includes('text/html')) {
        continue;
      }
      const buffer = await res.arrayBuffer();
      if (buffer.byteLength > 0) {
        const pdfBlob = new Blob([buffer], { type: 'application/pdf' });
        return cacheAndReturn(URL.createObjectURL(pdfBlob));
      }
    } catch {
      // Continue to next candidate URL
    }
  }

  // Fallback to inline document URL (with full RFC 7233 range support on backend)
  return resolveInlineDocumentUrl(doc);
};

export const downloadFile = async (url: string, filename: string): Promise<void> => {
  if (!url) return;
  const safeFilename = filename || 'download';

  // 1. Direct download for data or blob URLs
  if (url.startsWith('data:') || url.startsWith('blob:')) {
    const a = document.createElement('a');
    a.href = url;
    a.download = safeFilename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }

  // 2. Fetch with Bearer auth & refresh support, then trigger <a download>
  const res = await fetchAuthenticatedResponse(url, {
    headers: { 'X-Requested-With': 'XMLHttpRequest' },
  });
  const blob = await res.blob();
  const blobUrl = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = blobUrl;
  a.download = safeFilename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => window.URL.revokeObjectURL(blobUrl), 2000);
};


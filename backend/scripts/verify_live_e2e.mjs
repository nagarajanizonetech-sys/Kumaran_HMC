import { chromium } from '../../frontend/node_modules/playwright-core/index.mjs';
import fs from 'fs';

const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const executablePath = fs.existsSync(EDGE) ? EDGE : CHROME;

const browser = await chromium.launch({ executablePath, headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const apiErrors = [];
page.on('response', (r) => {
  if (r.url().includes('/api/') && r.status() >= 500) {
    apiErrors.push(`${r.status()} ${r.url()}`);
  }
});

// 1. Public enquiry on /
await page.goto('http://localhost:3000/', { waitUntil: 'networkidle' });
await page.fill('#contact-name', 'E2E Visitor');
await page.fill('#contact-phone', '9876543210');
await page.click('button:has-text("Request Appointment")');
await page.waitForSelector('text=Appointment Request Received', { timeout: 5000 });
console.log('[PASS] Public enquiry submitted to backend');

// 2. Reception login -> dashboard -> all reception routes
await page.goto('http://localhost:3000/login', { waitUntil: 'networkidle' });
await page.fill('input[type="text"], input[type="email"]', 'reception@orthonova.in');
await page.fill('input[type="password"]', 'reception123');
await page.click('button[type="submit"]');
await page.waitForURL('**/reception/dashboard', { timeout: 8000 });
console.log('[PASS] Reception logged in -> /reception/dashboard');

for (const p of [
  '/reception/queue',
  '/reception/appointments',
  '/reception/patients',
  '/reception/billing',
  '/reception/follow-ups',
  '/reception/reports',
  '/reception/settings',
]) {
  await page.goto(`http://localhost:3000${p}`, { waitUntil: 'networkidle' });
  console.log('[PASS] Loaded', p);
}

// 3. Logout & Doctor login -> all ortho routes
await page.click('button:has-text("Sign out"), button:has-text("Logout"), button[aria-label*="Log"]');
await page.waitForURL('**/login', { timeout: 8000 });
await page.click('button:has-text("Doctor")');
await page.fill('input[type="text"], input[type="email"]', 'doctor@orthonova.in');
await page.fill('input[type="password"]', 'doctor123');
await page.click('button[type="submit"]');
await page.waitForURL('**/ortho/dashboard', { timeout: 8000 });
console.log('[PASS] Doctor logged in -> /ortho/dashboard');

for (const p of [
  '/ortho/appointments',
  '/ortho/patients',
  '/ortho/consultation',
  '/ortho/templates',
  '/ortho/charges',
  '/ortho/reports',
]) {
  await page.goto(`http://localhost:3000${p}`, { waitUntil: 'networkidle' });
  console.log('[PASS] Loaded', p);
}

if (apiErrors.length) {
  console.error('API 5xx errors:', apiErrors);
  process.exit(1);
}

await browser.close();
console.log('ALL E2E FLOWS PASSED');

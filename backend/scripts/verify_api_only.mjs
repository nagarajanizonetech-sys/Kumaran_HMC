import { chromium } from '../../frontend/node_modules/playwright-core/index.mjs';
import fs from 'fs';

const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const executablePath = fs.existsSync(EDGE) ? EDGE : CHROME;

const phase = process.argv[2]; // 'empty-and-create' | 'after-stop'
const browser = await chromium.launch({ executablePath, headless: true });

try {
  if (phase === 'empty-and-create') {
    // 1. Fresh context (empty storage), log in as reception
    const ctx1 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx1.newPage();

    await page.goto('http://localhost:3000/login', { waitUntil: 'networkidle' });
    await page.fill('input[type="text"], input[type="email"]', 'reception@orthonova.in');
    await page.fill('input[type="password"]', 'reception123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/reception/dashboard', { timeout: 8000 });

    // Confirm empty transactional tables
    for (const [route, emptyText] of [
      ['/reception/patients', 'No patients found'],
      ['/reception/queue', 'No queue entries match'],
      ['/reception/appointments', 'No appointments on this date'],
      ['/reception/billing', 'No invoices match'],
      ['/reception/follow-ups', 'No follow-ups'],
    ]) {
      await page.goto(`http://localhost:3000${route}`, { waitUntil: 'networkidle' });
      const rows = await page.locator('table.data-table tbody tr').count();
      if (rows !== 0) {
        throw new Error(`Expected 0 rows on ${route}, got ${rows}`);
      }
      console.log(`[PASS] ${route} is empty (0 rows)`);
    }

    // Confirm charges catalog & body-region templates show reseeded server defaults
    await page.click('button[aria-label="Log out"]');
    await page.waitForURL('**/login', { timeout: 8000 });
    await page.click('button:has-text("Doctor")');
    await page.fill('input[type="text"], input[type="email"]', 'doctor@orthonova.in');
    await page.fill('input[type="password"]', 'doctor123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/ortho/dashboard', { timeout: 8000 });

    await page.goto('http://localhost:3000/ortho/charges', { waitUntil: 'networkidle' });
    const chargeRows = await page.locator('table.data-table tbody tr').count();
    if (chargeRows === 0) throw new Error('Expected seeded charges on /ortho/charges');
    console.log(`[PASS] /ortho/charges loaded server defaults (${chargeRows} visible rows)`);

    await page.goto('http://localhost:3000/ortho/templates', { waitUntil: 'networkidle' });
    await page.waitForSelector('text=Knee', { timeout: 5000 });
    console.log('[PASS] /ortho/templates loaded server defaults (Knee visible)');

    // Log back in as reception and create patient + queue entry
    await page.click('button[aria-label="Log out"]');
    await page.waitForURL('**/login', { timeout: 8000 });
    await page.fill('input[type="text"], input[type="email"]', 'reception@orthonova.in');
    await page.fill('input[type="password"]', 'reception123');
    await page.click('button[type="submit"]');
    await page.waitForURL('**/reception/dashboard', { timeout: 8000 });

    await page.goto('http://localhost:3000/reception/queue', { waitUntil: 'networkidle' });
    await page.click('button.queue-action:has-text("New patient")');
    await page.fill('input#fullName', 'Priya Nair');
    await page.fill('input#dateOfBirth', '1992-07-19');
    await page.fill('input#phone', '9876501234');
    await page.fill('input#address', '14 Cantonment, Trichy');
    await page.click('button:has-text("Add to queue")');
    await page.waitForSelector('text=Priya Nair', { timeout: 8000 });
    console.log('[PASS] Created patient Priya Nair and added to queue');

    // Reload and confirm persistence
    await page.reload({ waitUntil: 'networkidle' });
    await page.waitForSelector('text=Priya Nair', { timeout: 8000 });
    console.log('[PASS] Data persists after page reload');
    await ctx1.close();

    // Brand new fresh context (empty storage) -> confirm data still comes from backend
    const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page2 = await ctx2.newPage();
    await page2.goto('http://localhost:3000/login', { waitUntil: 'networkidle' });
    await page2.fill('input[type="text"], input[type="email"]', 'reception@orthonova.in');
    await page2.fill('input[type="password"]', 'reception123');
    await page2.click('button[type="submit"]');
    await page2.waitForURL('**/reception/dashboard', { timeout: 8000 });
    await page2.goto('http://localhost:3000/reception/queue', { waitUntil: 'networkidle' });
    await page2.waitForSelector('text=Priya Nair', { timeout: 8000 });
    console.log('[PASS] Fresh empty-storage context still loads Priya Nair from backend');
    await ctx2.close();
  } else if (phase === 'after-stop') {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    await page.route('**/api/v1/**', (route) => route.abort('connectionrefused'));
    await page.goto('http://localhost:3000/login', { waitUntil: 'networkidle' });
    await page.fill('input[type="text"], input[type="email"]', 'reception@orthonova.in');
    await page.fill('input[type="password"]', 'reception123');
    await page.click('button[type="submit"]');
    await page.waitForSelector('.on-login-error, [role="alert"]', { timeout: 10000 });
    const url = page.url();
    if (!url.includes('/login')) {
      throw new Error(`Expected to stay on /login when backend is down, got ${url}`);
    }
    const errText = await page.locator('.on-login-error').textContent();
    console.log('[PASS] Backend down -> login failed cleanly on /login with error:', errText?.trim());
    await ctx.close();
  }
} finally {
  await browser.close();
}

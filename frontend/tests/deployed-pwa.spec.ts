import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const ntfyUrl = process.env.SIGNALDESK_E2E_NTFY_URL?.replace(/\/+$/, '') || '';
const accessKey = process.env.SIGNALDESK_ACCESS_KEY || process.env.AMI_E2E_PASSWORD;
const proxy = process.env.SIGNALDESK_E2E_PROXY;
test.use({
  trace: 'off',
  viewport: { width: 390, height: 844 },
  ...(proxy ? { proxy: { server: proxy } } : {}),
});

test('The private PWA manifest loads with the session while native pages and anonymous protection stay intact', async ({ page, request, context }) => {
  test.skip(!process.env.SIGNALDESK_E2E_BASE_URL || !ntfyUrl || !accessKey,
    'Set SIGNALDESK_E2E_BASE_URL, SIGNALDESK_E2E_NTFY_URL, and SIGNALDESK_ACCESS_KEY explicitly');
  const output = process.env.AMI_KEY_EVIDENCE;
  test.skip(!output, 'Set an evidence directory explicitly');
  test.setTimeout(60_000);
  const origin = ntfyUrl;
  expect((await request.get(origin + '/manifest.webmanifest', { maxRedirects: 0 })).status()).toBe(302);
  expect((await request.get(origin + '/signaldesk', { maxRedirects: 0 })).status()).toBe(302);
  await page.goto(origin + '/_key');
  await expect(page.locator('input')).toHaveCount(1);
  await page.getByLabel('Access key').fill(accessKey!);
  await page.getByRole('button', { name: 'Open notification center' }).click();
  await page.waitForURL('**/signaldesk');
  await expect(page.getByText('signaldesk', { exact: true }).first()).toBeVisible();
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('crossorigin', 'use-credentials');
  const session = await context.newCDPSession(page);
  const manifest = await session.send('Page.getAppManifest');
  expect(manifest.url).toBe(origin + '/manifest.webmanifest');
  expect(manifest.errors.filter(item => item.critical)).toEqual([]);
  expect(manifest.data).toBeTruthy();
  const content = JSON.parse(manifest.data!);
  expect(content.name).toBeTruthy();
  expect(content.start_url).toBeTruthy();
  expect(content.icons.length).toBeGreaterThan(0);
  fs.writeFileSync(path.join(output!, 'pwa-manifest.json'), JSON.stringify({
    url: manifest.url, errors: manifest.errors, name: content.name,
    start_url: content.start_url, display: content.display, icons: content.icons.length,
    phone_installation: 'unverified',
  }, null, 2));
  await page.screenshot({ path: path.join(output!, 'ntfy-private-pwa.png'), fullPage: true });
});

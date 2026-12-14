import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const baseUrl = process.env.SIGNALDESK_E2E_BASE_URL?.replace(/\/+$/, '') || '';
const ntfyUrl = process.env.SIGNALDESK_E2E_NTFY_URL?.replace(/\/+$/, '') || '';
const accessKey = process.env.SIGNALDESK_ACCESS_KEY || process.env.AMI_E2E_PASSWORD;
const proxy = process.env.SIGNALDESK_E2E_PROXY;
test.use({
  trace: 'off',
  viewport: { width: 390, height: 844 },
  ...(proxy ? { proxy: { server: proxy } } : {}),
});

test('Key-only sign-in and private notification reads', async ({ page, request }) => {
  test.skip(!baseUrl || !ntfyUrl || !accessKey, 'Set SIGNALDESK_E2E_BASE_URL, SIGNALDESK_E2E_NTFY_URL, and SIGNALDESK_ACCESS_KEY explicitly');
  test.setTimeout(100_000);
  const output = process.env.AMI_KEY_EVIDENCE;
  test.skip(!output, 'Set an evidence directory explicitly');
  fs.mkdirSync(output!, { recursive: true });
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  expect((await request.get(baseUrl + '/api/events')).status()).toBe(401);
  expect((await request.get(ntfyUrl + '/signaldesk/json?poll=1', { maxRedirects: 0 })).status()).toBe(302);
  expect((await request.post(baseUrl + '/api/auth/login', { data: { username: 'owner', password: 'fixture-wrong' } })).status()).toBe(404);

  await page.goto(baseUrl + '/login');
  await expect(page.locator('input')).toHaveCount(1);
  await page.screenshot({ path: path.join(output!, 'ami-key-entry.png'), fullPage: true });
  await page.getByLabel('Access key').fill('fixture-wrong');
  await page.getByRole('button', { name: 'Open workspace' }).click();
  await expect(page.locator('.login-error')).toContainText('Incorrect key');
  await page.getByLabel('Access key').fill(accessKey!);
  await page.getByRole('button', { name: 'Open workspace' }).click();
  await page.waitForURL('**/radar');
  expect((await page.request.get(baseUrl + '/api/events')).status()).toBe(200);
  const cookie = (await page.context().cookies(baseUrl)).find(c => c.name === 'signaldesk_session');
  expect(cookie?.secure).toBe(true);
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe('Lax');
  await page.screenshot({ path: path.join(output!, 'ami-after-key.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await page.goto(ntfyUrl + '/');
  await page.waitForURL('**/_key');
  await expect(page.locator('input')).toHaveCount(1);
  await page.screenshot({ path: path.join(output!, 'ntfy-key-entry.png'), fullPage: true });
  await page.getByLabel('Access key').fill('fixture-wrong');
  await page.getByRole('button', { name: 'Open notification center' }).click();
  await expect(page.getByRole('alert')).toContainText('Incorrect key');
  await page.getByLabel('Access key').fill(accessKey!);
  await page.getByRole('button', { name: 'Open notification center' }).click();
  await page.waitForURL('**/signaldesk');
  await expect(page.getByText('signaldesk', { exact: true }).first()).toBeVisible();
  const response = await page.request.get(ntfyUrl + '/signaldesk/json?poll=1&since=all');
  expect(response.status()).toBe(200);
  expect((await page.request.get(ntfyUrl + '/v1/account/token')).status()).toBe(404);
  const messages = (await response.text()).trim().split('\n').filter(Boolean).map(line => JSON.parse(line));
  const sample = messages.find(m => m.event === 'message');
  expect(sample).toBeTruthy();
  expect(sample.actions?.every((action: { action: string }) => action.action === 'view')).toBe(true);
  expect((await page.request.fetch(ntfyUrl + '/signaldesk', { method: 'OPTIONS' })).status()).toBe(403);
  await page.screenshot({ path: path.join(output!, 'ntfy-after-key.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

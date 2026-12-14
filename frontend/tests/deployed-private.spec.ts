import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const baseUrl = process.env.SIGNALDESK_E2E_BASE_URL?.replace(/\/+$/, '') || '';
const ntfyUrl = process.env.SIGNALDESK_E2E_NTFY_URL?.replace(/\/+$/, '') || '';
const accessKey = process.env.SIGNALDESK_ACCESS_KEY || process.env.AMI_E2E_PASSWORD;
const proxy = process.env.SIGNALDESK_E2E_PROXY;
test.use({
  trace: 'off',
  ...(proxy ? { proxy: { server: proxy } } : {}),
});

// Runs only with an explicitly supplied, completed external acceptance state. It never intercepts APIs or
// writes the password to source, screenshots, traces, or reports.
test('Private workspace: public mobile sign-in, real progress, and asset download', async ({ page }) => {
  test.skip(!baseUrl || !ntfyUrl || !accessKey, 'Set SIGNALDESK_E2E_BASE_URL, SIGNALDESK_E2E_NTFY_URL, and SIGNALDESK_ACCESS_KEY explicitly');
  const statePath = process.env.AMI_DEPLOY_STATE;
  test.skip(!statePath, 'Set a completed external acceptance state explicitly');
  const state = JSON.parse(fs.readFileSync(statePath!, 'utf8')) as {
    complete?: boolean; event_id: string; project_id: string; bundle_id: string;
  };
  test.skip(!state.complete, 'Runs only with an explicitly supplied, completed remote state');
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  const evidence = process.env.AMI_KEY_EVIDENCE || path.dirname(statePath!);
  const output = path.join(evidence, 'browser');
  fs.mkdirSync(output, { recursive: true });
  const before = await page.request.get(baseUrl + '/api/events');
  expect(before.status()).toBe(401);
  await page.goto(baseUrl + `/events/${state.event_id}`);
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible();
  await expect(page.locator('form input')).toHaveCount(1);
  await page.getByLabel('Access key', { exact: true }).fill(accessKey!);
  await page.getByRole('button', { name: 'Open workspace' }).click();
  await expect(page).toHaveURL(new RegExp(`/events/${state.event_id}$`));
  await expect(page.getByRole('button', { name: /^Claimed by .+$/ })).toBeDisabled();
  await page.screenshot({ path: path.join(output, 'deployed-event-mobile.png'), fullPage: true });
  await page.goto(baseUrl + `/factory/${state.project_id}?event=${state.event_id}`);
  await expect(page.getByRole('heading', { name: 'Content studio' })).toBeVisible();
  const link = page.getByRole('link', { name: 'Download asset bundle' });
  await expect(link).toHaveAttribute('href', `/api/artifacts/${state.bundle_id}/download`);
  const downloading = page.waitForEvent('download');
  await link.click();
  const download = await downloading;
  const folder = path.join(evidence, 'browser-download');
  fs.mkdirSync(folder, { recursive: true });
  const target = path.join(folder, 'signaldesk_bundle.zip');
  await download.saveAs(target);
  expect(fs.statSync(target).size).toBeGreaterThan(1000);
  expect(fs.readFileSync(target).subarray(0, 2).toString()).toBe('PK');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: path.join(output, 'deployed-factory-mobile.png'), fullPage: true });
  await page.getByRole('link', { name: 'Notifications', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Team notifications' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open notification center' })).toHaveAttribute('href', ntfyUrl + '/signaldesk');
  await expect(page.getByText('iPhone / iPad', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: path.join(output, 'deployed-notifications-mobile.png'), fullPage: true });
  expect(errors).toEqual([]);
});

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

test('Key-only Web Push: native request compatibility, cross-site rejection, and device capability', async ({ page, request, context }) => {
  test.skip(!process.env.SIGNALDESK_E2E_BASE_URL || !ntfyUrl || !accessKey,
    'Set SIGNALDESK_E2E_BASE_URL, SIGNALDESK_E2E_NTFY_URL, and SIGNALDESK_ACCESS_KEY explicitly');
  const output = process.env.AMI_KEY_EVIDENCE;
  test.skip(!output, 'Set an evidence directory explicitly');
  test.setTimeout(100_000);
  fs.mkdirSync(output!, { recursive: true });
  const origin = ntfyUrl;
  const url = origin + '/v1/webpush';
  expect((await request.post(url, { data: {}, maxRedirects: 0 })).status()).toBe(302);
  await page.goto(origin + '/_key');
  await page.getByLabel('Access key').fill(accessKey!);
  await page.getByRole('button', { name: 'Open notification center' }).click();
  await page.waitForURL('**/signaldesk');

  // Let the browser produce Origin / Sec-Fetch-Site naturally and keep ntfy's native text/plain request behavior.
  const native = await page.evaluate(async () => {
    const response = await fetch('/v1/webpush', { method: 'POST', body: JSON.stringify({}) });
    return response.status;
  });
  expect(native).toBe(400); // Passed the proxy and was rejected by ntfy's real JSON field validation; no subscription was created.
  const json = await page.evaluate(async () => (await fetch('/v1/webpush', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
  })).status);
  expect(json).toBe(400);
  const headers = { Origin: origin, 'Sec-Fetch-Site': 'same-origin', 'Content-Type': 'application/json' };
  for (const extra of [{ Origin: 'https://example.org' }, { 'Sec-Fetch-Site': 'cross-site' },
    { 'Content-Type': 'application/x-www-form-urlencoded' }]) {
    expect((await page.request.post(url, { headers: { ...headers, ...extra }, data: '{}' })).status()).toBe(403);
  }
  expect((await page.request.post(url, { data: {} })).status()).toBe(403);
  expect((await page.request.put(url, { headers, data: '{}' })).status()).toBe(403);
  expect((await page.request.post(origin + '/signaldesk', { headers, data: '{}' })).status()).toBe(403);
  expect((await page.request.get(origin + '/v1/account/token')).status()).toBe(404);
  const denied = await page.request.post(url, { headers, data: {
    endpoint: 'https://fcm.googleapis.com/fcm/send/fixture-never-registered',
    auth: 'test-auth', p256dh: 'test-key', topics: ['not-the-team-topic'],
  } });
  expect(denied.status()).toBe(403); // The read-only ACL rejects other topics; no fictitious subscription is stored.
  const ssrf = await page.request.post(url, { headers, data: {
    endpoint: 'https://127.0.0.1/push', auth: 'test-auth', p256dh: 'test-key', topics: ['signaldesk'],
  } });
  expect(ssrf.status()).toBe(400);

  const configResponse = await page.request.get(origin + '/config.js');
  expect(configResponse.status()).toBe(200);
  const configText = await configResponse.text();
  expect(configText).toMatch(/web_push_public_key[^\n]*[A-Za-z0-9_-]{80}/);
  expect(configText).toMatch(/enable_web_push["']?\s*:\s*true/);
  expect(configText).not.toMatch(/web-push-private-key|web_push_private_key|tk_[A-Za-z0-9]{20}/);
  const capability = await page.evaluate(async () => {
    const registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
    await navigator.serviceWorker.ready;
    if (Notification.permission !== 'granted') {
      return { service_worker: 'registered', notification_permission: Notification.permission,
        browser_subscription: 'unverified', error: 'The device has not granted notification permission; no bypass was attempted', phone_delivery: 'unverified' };
    }
    const config = (window as unknown as { config: { web_push_public_key: string } }).config;
    const key = config.web_push_public_key;
    const bytes = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const subscription = await Promise.race([
        registration.pushManager.subscribe({ applicationServerKey: bytes, userVisibleOnly: true }),
        new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error('Automated browser subscription timed out; delivery to a real phone is unverified')), 20_000); }),
      ]);
      const data = subscription.toJSON();
      const response = await fetch('/v1/webpush', { method: 'POST', body: JSON.stringify({
        endpoint: data.endpoint, auth: data.keys?.auth, p256dh: data.keys?.p256dh, topics: ['signaldesk'],
      }) });
      const deleted = await fetch('/v1/webpush', { method: 'DELETE', body: JSON.stringify({ endpoint: data.endpoint }) });
      await subscription.unsubscribe();
      return { service_worker: 'registered', notification_permission: Notification.permission,
        subscription_http: response.status, unsubscribe_http: deleted.status, phone_delivery: 'unverified' };
    } catch (error) {
      return { service_worker: 'registered', notification_permission: Notification.permission,
        browser_subscription: 'unverified', error: error instanceof Error ? error.message.slice(0, 160) : 'Unknown browser error',
        phone_delivery: 'unverified' };
    } finally {
      if (timer) clearTimeout(timer);
    }
  });
  fs.writeFileSync(path.join(output!, 'webpush-capability.json'), JSON.stringify(capability, null, 2));
  expect(capability.service_worker).toBe('registered');
  if ('subscription_http' in capability) {
    expect(capability.subscription_http).toBe(200);
    expect(capability.unsubscribe_http).toBe(200);
  }
  await page.goto(origin + '/settings');
  await expect(page.getByRole('heading', { name: 'Notifications', exact: true })).toBeVisible();
  if (capability.notification_permission === 'granted') {
    await expect(page.getByText('Background notifications', { exact: true })).toBeVisible();
  } else {
    // Native ntfy shows the background toggle only after the device grants notification permission;
    // missing permission is never reported as a successful subscription.
    await expect(page.getByText('Background notifications', { exact: true })).toHaveCount(0);
  }
  await page.screenshot({ path: path.join(output!, 'ntfy-background-settings.png'), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await context.clearCookies();
  expect((await page.request.post(url, { headers, data: '{}', maxRedirects: 0 })).status()).toBe(302);
});
